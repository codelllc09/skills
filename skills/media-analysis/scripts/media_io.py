"""Shared stream selection, playback clock and bounded frame decoding."""

import errno
from fractions import Fraction
import hashlib
import json
import math
import os
import re
from pathlib import Path
import subprocess
import tempfile

GLOBAL_SKILL_DIRS = ((".agents", "skills"), (".pi", "agent", "skills"))


def is_global_install(root=None):
    root = Path(root or Path(__file__).resolve().parents[1]).resolve()
    try:
        home = Path.home()
    except RuntimeError:
        return False
    return any(root.parent == home.joinpath(*parts).resolve() for parts in GLOBAL_SKILL_DIRS)


def model_root(root=None):
    root = Path(root or Path(__file__).resolve().parents[1]).resolve()
    override = os.environ.get("MEDIA_ANALYSIS_MODELS")
    if override:
        return Path(override).expanduser().resolve()
    if is_global_install(root):
        return root / ".models"
    cache = os.environ.get("XDG_CACHE_HOME")
    base = None
    if cache:
        candidate = Path(cache).expanduser()
        if candidate.is_absolute():
            base = candidate
    if base is None:
        try:
            base = Path.home() / ".cache"
        except RuntimeError:
            return root / ".models"
    return base / "media-analysis" / "models"


def publish_new(staged, path):
    """Publish a completed file without replacing an existing destination."""
    try:
        os.link(staged, path)
    except OSError as exc:
        if exc.errno not in (errno.ENOSYS, errno.ENOTSUP, errno.EPERM, errno.EXDEV):
            raise
        # Some removable and network filesystems cannot create hard links.
        path.touch(mode=0o600, exist_ok=False)
        try:
            os.replace(staged, path)
        except BaseException:
            path.unlink(missing_ok=True)
            raise


def save_json(path, data, *, exclusive=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
    try:
        with tmp as f:
            json.dump(data, f, indent=1, ensure_ascii=False, allow_nan=False)
            f.write("\n")
        if exclusive:
            publish_new(tmp.name, path)
        else:
            os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def protect(inputs, outputs):
    def identity(path):
        p = Path(path).resolve()
        try:
            stat = p.stat()
        except FileNotFoundError:
            return p
        # Distinct names can be hard links to the same input or output.
        return (stat.st_dev, stat.st_ino) if stat.st_ino else p

    reserved = {identity(p) for p in inputs if p}
    for path in outputs:
        if path:
            key = identity(path)
            if key in reserved:
                raise ValueError("output would overwrite input or another output")
            reserved.add(key)


def channel_arg(value):
    if value in ("mix", "all"):
        return value
    if not value.isdecimal():
        raise ValueError("channel must be mix, all, or a zero-based integer")
    return int(value)


def number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def stream_start(stream):
    # Decimal start_time is truncated to microsecond precision by ffprobe.
    if stream.get("start_pts") is not None and stream.get("time_base"):
        return float(int(stream["start_pts"]) * Fraction(stream["time_base"]))
    return number(stream.get("start_time"))


def display_transform(stream):
    for item in stream.get("side_data_list", []):
        if "displaymatrix" not in item:
            continue
        # ffprobe reports a rotation derived from the first basis vector.
        # A reflected second vector means flip source Y before that rotation.
        rows = [line.split(":", 1)[1].split() for line in item["displaymatrix"].splitlines() if ":" in line]
        (a, b, u), (c, d, v), (_, _, w) = [[int(n) for n in row] for row in rows]
        if u or v or w <= 0 or a * c + b * d or not (a * d - b * c):
            return None, False
        return math.degrees(math.atan2(-b, a)) % 360, a * d < b * c
    rotation = next((d["rotation"] for d in stream.get("side_data_list", []) if "rotation" in d),
                    stream.get("tags", {}).get("rotate", 0))
    return float(rotation) % 360, False


class Source:
    def __init__(self, path):
        self.path = Path(path).resolve(strict=True)
        if not self.path.is_file():
            raise ValueError("expected a local file")
        stat = self.path.stat()
        self.id = fingerprint([str(self.path), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns])
        r = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-show_format",
                "-show_streams",
                "-of",
                "json",
                str(self.path),
            ],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=60,
        )
        if r.returncode:
            raise ValueError(r.stderr.decode(errors="replace")[-500:] or "cannot probe media")
        info = json.loads(r.stdout)
        fmt = info.get("format", {})
        self.streams = info.get("streams", [])
        origin = number(fmt.get("start_time"))
        starts = [stream_start(s) for s in self.streams]
        candidates = [v for v in starts if v is not None and (origin is None or abs(v - origin) <= 0.00000051)]
        self.origin = min(candidates, default=origin or 0.0)
        self.format = fmt.get("format_name")
        self.raw_duration = self.duration = number(fmt.get("duration"))
        # FFmpeg Matroska muxing includes an initial positive PTS in Segment.Duration.
        # MPEG-TS and MP4 may already report elapsed time.
        if self.format == "matroska,webm" and self.duration and 0 < self.origin < self.duration:
            self.duration = round(self.duration - self.origin, 9)
        for s, start in zip(self.streams, starts):
            s["offset_s"] = round(start - self.origin, 9) if start is not None else None
            duration = number(s.get("duration"))
            if duration is not None and duration > 0:
                s["end_s"] = round((s["offset_s"] or 0) + duration, 9)
            elif self.format == "matroska,webm":
                tag = s.get("tags", {}).get("DURATION", "")
                try:
                    h, m, sec = tag.split(":")
                    end = int(h) * 3600 + int(m) * 60 + float(sec) - self.origin
                    if math.isfinite(end) and end > (s["offset_s"] or 0):
                        s["end_s"] = round(end, 9)
                except ValueError:
                    pass
            if s["codec_type"] == "video":
                s["rotation"], s["mirror_y_before_rotation"] = display_transform(s)

    def select(self, kind, index=None, optional=False):
        options = [
            s
            for s in self.streams
            if s["codec_type"] == kind
            and (index is None or s["index"] == index)
            and not (kind == "video" and s.get("disposition", {}).get("attached_pic"))
        ]
        if options:
            return max(options, key=lambda s: s.get("disposition", {}).get("default", 0))
        if not optional or index is not None:
            raise ValueError(f"no {kind} stream" + (f" with index {index}" if index is not None else ""))
        return None

    def summary(self):
        keys = (
            "index",
            "codec_type",
            "codec_name",
            "width",
            "height",
            "rotation",
            "mirror_y_before_rotation",
            "avg_frame_rate",
            "sample_rate",
            "channels",
            "channel_layout",
            "time_base",
            "start_time",
            "offset_s",
            "duration",
            "end_s",
        )
        rows = []
        for s in self.streams:
            row = {k: s[k] for k in keys if k in s}
            row.update({k: bool(s.get("disposition", {}).get(k)) for k in ("default", "attached_pic")})
            row["language"] = s.get("tags", {}).get("language")
            rows.append(row)
        return dict(
            source_id=self.id,
            format=self.format,
            origin_s=self.origin,
            duration_s=self.duration,
            format_duration_s=self.raw_duration,
            streams=rows,
        )


def window(start, end):
    if (
        not math.isfinite(start)
        or start < 0
        or (end is not None and (not math.isfinite(end) or end <= start))
    ):
        raise ValueError("require finite 0 <= start < end")


class Video:
    """Decode in presentation order. Seek only where original frame numbers are unnecessary."""

    def __init__(self, path, index=None, crop=None):
        self.source = path if isinstance(path, Source) else Source(path)
        self.stream = s = self.source.select("video", index)
        self.end = s.get("end_s", self.source.duration)
        if s["rotation"] is None or s["rotation"] % 90:
            raise ValueError("unsupported non-right-angle rotation")
        self.turns = int(s["rotation"] / 90)
        self.width, self.height = s["width"], s["height"]
        if self.turns % 2:
            self.width, self.height = self.height, self.width
        self.display_size = (self.width, self.height)
        self.crop = crop or (0, 0, self.width, self.height)
        x, y, w, h = self.crop
        if min(x, y) < 0 or min(w, h) <= 0 or x + w > self.width or y + h > self.height:
            raise ValueError(f"crop exceeds displayed frame {self.width}x{self.height}")
        self.width, self.height = w, h

    def frames(self, start=0, end=None, limit=None, seek=True, step=0, targets=None, preview=None):
        import av
        import numpy as np

        start = round(start, 9)
        end = None if end is None else round(end, 9)
        window(start, end)
        x, y, w, h = self.crop
        full = self.crop == (0, 0, *self.display_size)
        if preview and full:
            from av.video.reformatter import Interpolation, VideoReformatter
            converter = VideoReformatter()
            raw_size = preview[::-1] if self.turns % 2 else preview
        with av.open(str(self.source.path), options={"protocol_whitelist": "file"}) as container:
            stream = container.streams[self.stream["index"]]
            stream.codec_context.thread_count = 1
            jumped = seek and start > 2
            if jumped:
                try:
                    container.seek(
                        math.floor((self.source.origin + start - 1) / stream.time_base), stream=stream
                    )
                except av.error.FFmpegError:
                    # Reopen instead of trying to seek again on a non-seekable format.
                    yield from self.frames(start, end, limit, False, step, targets, preview)
                    return
            prev = -math.inf
            due = start
            count = 0
            for i, frame in enumerate(container.decode(stream)):
                if frame.pts is None:
                    raise ValueError(f"missing PTS at decoded frame {i}")
                t = round(float(frame.pts * frame.time_base) - self.source.origin, 9)
                if end is not None and t >= end:
                    break
                # Some H.264 streams need parameters from the opening packets even
                # at a later keyframe. Retry before emitting any suspect evidence.
                if frame.is_corrupt:
                    if jumped and count == 0:
                        yield from self.frames(start, end, limit, False, step, targets, preview)
                        return
                    if t >= start:
                        raise ValueError(f"corrupt video frame at {t}s")
                if t < prev:
                    raise ValueError("non-monotone presentation times")
                repeated = t == prev
                prev = t
                if repeated or t < start or t + 1e-9 < due:
                    continue
                if targets is not None and (not targets or t < targets[0]):
                    continue
                if (frame.width, frame.height) != (self.stream["width"], self.stream["height"]):
                    raise ValueError("display dimensions changed during decoding")
                if preview and full:
                    frame = converter.reformat(frame, width=raw_size[0], height=raw_size[1],
                                               format="bgr24", interpolation=Interpolation.AREA, threads=1)
                image = frame.to_ndarray(format="bgr24")
                if self.stream["mirror_y_before_rotation"]:
                    image = np.flipud(image)
                if self.turns:
                    image = np.rot90(image, self.turns)
                roi = image
                if not full:
                    # Scaling the whole image before cropping would mix in excluded pixels.
                    roi = image[y : y + h, x : x + w]
                    if preview:
                        import cv2 as cv
                        roi = cv.resize(roi, preview, interpolation=cv.INTER_AREA)
                yield i, t, np.ascontiguousarray(roi)
                count += 1
                if (limit and count >= limit) or (targets is not None and not targets):
                    break
                if step:
                    due = start + (math.floor((t - start) / step + 1e-8) + 1) * step


class Audio:
    """Contiguous rendering of a selected stream on the playback clock."""

    def __init__(self, path, index=None, start=0, end=None):
        window(start, end)
        self.source = path if isinstance(path, Source) else Source(path)
        self.stream = s = self.source.select("audio", index)
        self.rate = int(s["sample_rate"])
        self.channels = int(s["channels"])
        self.gaps = []
        self.start = max(start, s["offset_s"] or 0)
        self.end = end
        if end is not None and self.start >= end:
            raise ValueError("audio starts after requested interval")

    def command(self, rate, channel="mix", wav=None):
        if not 1 <= rate <= 384000:
            raise ValueError("sample rate must be in 1..384000")
        filters = []
        if channel not in ("mix", "all"):
            if not isinstance(channel, int) or not 0 <= channel < self.channels:
                raise ValueError(f"channel {channel} out of range, source has {self.channels} channels")
            filters.append(f"pan=mono|c0=c{channel}")
        args = [
            "ffmpeg",
            "-v",
            "info",
            "-hide_banner",
            "-nostats",
            "-nostdin",
            "-threads",
            "1",
            "-filter_threads",
            "1",
            "-protocol_whitelist",
            "file",
            "-copyts",
            "-start_at_zero",
        ]
        if self.start > 2:
            args += ["-ss", f"{self.start - 1:.9f}"]
        args += ["-i", str(self.source.path), "-vn", "-map", f"0:{self.stream['index']}"]
        trim = f"atrim=start={self.start:.9f}"
        if self.end is not None:
            trim += f":end={self.end:.9f}"
        # Keep internal timestamp gaps as silence, then reset only the extracted file.
        # Allow millisecond timestamp quantization but repair dropped packets
        # well below the resampler's default 100 ms correction threshold.
        filters += [
            trim, f"asetpts=PTS-{self.start:.9f}/TB", "asettb=1/sr", "ashowinfo",
            f"aresample={rate}:async=1:min_hard_comp=0.002:first_pts=0",
        ]
        if self.end is not None:
            filters.append(f"atrim=end_sample={round((self.end-self.start)*rate)}")
        args += ["-af", ",".join(filters), "-ar", str(rate)]
        if channel != "all":
            args += ["-ac", "1"]
        if wav:
            return args + ["-y", "-c:a", "pcm_s16le", "-f", "wav", str(wav)]
        return args + ["-c:a", "pcm_f32le", "-f", "f32le", "-"]

    def read_gaps(self, log):
        """Inspect decoder timestamps before padding. Do not treat synthetic silence as evidence."""
        log.seek(0)
        self.gaps = []
        previous = 0.0
        pattern = re.compile(rb"\[Parsed_ashowinfo_\d+ [^]]+\]\s+n:\s*\d+\s+pts:\s*(-?\d+).*?rate:(\d+)\s+nb_samples:(\d+)")
        for line in log:
            match = pattern.search(line)
            if not match:
                continue
            pts, rate, length = map(int, match.groups())
            start = pts / rate
            if start - previous > 0.002:
                self.gaps.append([round(self.start + previous, 9), round(self.start + start, 9)])
            previous = max(previous, (pts + length) / rate)

    def valid_centers(self, centers, radius):
        import numpy as np

        valid = np.ones(len(centers), dtype=bool)
        for a, b in self.gaps:
            i, j = np.searchsorted(centers, [a - radius, b + radius])
            valid[i:j] = False
        return valid

    def decode(self, rate, channel, wav=None):
        with tempfile.TemporaryFile() as log:
            result = subprocess.run(self.command(rate, channel, wav), stdout=subprocess.PIPE,
                                    stderr=log, stdin=subprocess.DEVNULL)
            if result.returncode:
                log.seek(max(0, log.tell() - 500))
                raise ValueError("ffmpeg: " + log.read().decode(errors="replace"))
            self.read_gaps(log)
        return result.stdout

    def samples(self, rate, channel="mix", *, allow_empty=False):
        import numpy as np

        raw = self.decode(rate, channel)
        if not raw and not allow_empty:
            raise ValueError("no audio samples in interval")
        result = np.frombuffer(raw, dtype="<f4")
        if not np.isfinite(result).all():
            raise ValueError("invalid audio samples")
        return result.reshape(-1, self.channels) if channel == "all" else result


def sample_frames(video, times, end):
    """Yield the first frame at/after each sorted request, coalescing equal PTS."""
    from collections import deque

    todo = deque(round(t, 9) for t in times)
    while todo:
        # Stream nearby requests together, seek over sparse gaps.
        start = todo[0]
        with_frames = video.frames(start, end, targets=todo)
        try:
            for _, t, image in with_frames:
                requested = todo[0]
                while todo and todo[0] <= t:
                    todo.popleft()
                yield requested, t, image
                if not todo or todo[0] - t > 5:
                    break
            else:
                return
        finally:
            with_frames.close()


def resize(image, width):
    import cv2 as cv

    h, w = image.shape[:2]
    height = max(1, round(h * width / w))
    if width * height > 16_000_000:
        raise ValueError("thumbnail too large")
    return cv.resize(image, (width, height), interpolation=cv.INTER_AREA if width < w else cv.INTER_LINEAR)


def write_png(path, image):
    import cv2 as cv

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, data = cv.imencode(".png", image)
    if not ok:
        raise ValueError("cannot encode PNG")
    path.write_bytes(data.tobytes())


def sheet(items, cols, width):
    import numpy as np
    import cv2 as cv

    pad = 8
    rows = math.ceil(len(items) / cols)
    w = width + pad
    h = max(im.shape[0] for _, im in items) + 32 + pad
    if (cols * w + pad) * (rows * h + pad) > 32_000_000:
        raise ValueError("sheet exceeds 32 megapixels, reduce width or page size")
    canvas = np.full((rows * h + pad, cols * w + pad, 3), 28, np.uint8)
    for i, (label, im) in enumerate(items):
        x, y = pad + (i % cols) * w, pad + (i // cols) * h
        scale = min(0.7, (width - 2) / max(1, cv.getTextSize(label, 0, 1, 1)[0][0]))
        cv.putText(canvas, label, (x, y + 23), 0, scale, (245, 245, 245), 1, cv.LINE_AA)
        canvas[y + 32 : y + 32 + im.shape[0], x : x + im.shape[1]] = im
    return canvas
