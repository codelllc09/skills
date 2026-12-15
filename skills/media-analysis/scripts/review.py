#!/usr/bin/env python3
"""Bounded frame survey with a synchronized visual and acoustic timeline."""

import argparse
from bisect import bisect_right
import json
import math
from pathlib import Path

from audio_signal import activity, parse_channel, spectrogram_extent, stft_env
from frame_sheet import parse_crop
from listen import observed_cues, subtitles
from media_io import Audio, Source, Video, fingerprint, protect, sample_frames, save_json, window
from media_probe import file_sha256


def audio_track(src, args, end):
    if args.no_audio:
        return None, None
    stream = src.select("audio", args.audio_stream, optional=True)
    if not stream or (stream["offset_s"] or 0) >= end:
        return None, None
    audio = Audio(src, stream["index"], args.start, end)
    rate, length = 16000, 512
    x = audio.samples(rate, args.channel, allow_empty=True)
    if not len(x):
        return None, None
    import numpy as np
    from audio_features import flux_validity, reduce_spectra, transients

    freq, t, power, _ = stft_env(x, rate, length, (0, rate / 2))
    centers = t + audio.start
    values = reduce_spectra([np.sqrt(power.T)], [freq < min(rate, audio.rate) / 2])
    valid = audio.valid_centers(centers, length / (2 * rate))
    peaks = transients(values, 0.008, length, rate, 0.08, -65, flux_validity(valid))
    onsets = [
        dict(time_s=float(centers[i]), flux=float(values[i, 0]))
        for i in np.flatnonzero(peaks)
        if centers[i] < end
    ]
    report = dict(
        stream=stream["index"],
        channel=args.channel,
        start_s=audio.start,
        hop_s=0.008,
        gaps_s=audio.gaps,
        end_s=audio.start + len(x) / rate,
        onsets=onsets,
        activity=activity(x, rate, audio),
    )
    extent = spectrogram_extent(centers, freq, rate, length)
    return report, (x, rate, power, extent)


def annotations(args, src, stream, end, audio):
    rows = []
    for path in args.annotations:
        attributes = {}
        if path.suffix.lower() in (".vtt", ".srt"):
            kind, cues = "subtitles", subtitles(path)
            attributes["origin"] = "sidecar"
        else:
            doc = json.loads(path.read_text(encoding="utf-8"))
            kind, cues = doc["kind"], doc["cues"]
            attributes = {k: doc[k] for k in ("origin", "language", "engine", "timestamp_basis", "subtitle_stream")
                          if k in doc}
            if kind not in ("events", "speech", "subtitles"):
                raise ValueError("unknown annotation kind")
            if kind == "subtitles" and doc.get("origin") == "embedded" and doc.get("source_id") != src.id:
                raise ValueError("embedded subtitle source mismatch")
            if kind != "subtitles":
                if (
                    not stream
                    or doc.get("source_id") != src.id
                    or doc.get("audio_stream") != stream["index"]
                ):
                    raise ValueError("annotation source or audio stream mismatch")
                if doc["channel"] not in (args.channel, "all"):
                    raise ValueError("annotation channel mismatch")
                gaps = doc.get("gaps_s", []) + (audio["gaps_s"] if audio else [])
                cues = observed_cues(cues, gaps)
        for row in cues:
            window(row["start_s"], row["end_s"])
            if "channel" in row and args.channel != "mix" and row["channel"] != args.channel:
                continue
            if row["start_s"] < end and row["end_s"] > args.start:
                record = dict(row, kind=kind, **attributes)
                if row.get("language"):
                    record["language"] = row["language"]
                if row["start_s"] < args.start or row["end_s"] > end:
                    record["partial"] = True
                rows.append(record)
    return sorted(rows, key=lambda r: r["start_s"])


def change_row(a, previous, b, current):
    import cv2 as cv
    import numpy as np

    delta = cv.absdiff(previous, current)
    change = float(delta.mean() / 255)
    fraction = float(np.mean(delta > 28))
    kind = None
    if change > .20 and fraction > .60:
        kind = "cut"
    elif fraction >= .012 or change >= .035:
        kind = "motion"
    return dict(from_s=a, time_s=b, change=change, fraction=fraction, kind=kind)


def score(frames):
    times = sorted(frames)
    return [change_row(a, frames[a], b, frames[b]) for a, b in zip(times, times[1:])]


def strongest(rows, spacing, limit, reserved=()):
    selected = list(reserved)
    for row in sorted(rows, key=lambda r: r["change"], reverse=True):
        if len(selected) >= limit:
            break
        if row["kind"] and all(abs(row["time_s"] - t) >= spacing for t in selected):
            selected.append(row["time_s"])
    return selected


def survey(video, args, end, audio):
    frames = {}
    factor = min(1, 128 / max(video.width, video.height))
    size = tuple(max(1, round(n * factor)) for n in (video.width, video.height))

    # Decode once. Retain only the previous miniature and the sparse grid.
    previous = None
    rows = []
    due = args.start
    step = 1 / args.fps if args.sparse else 0
    for _, t, image in video.frames(args.start, end, step=step, preview=size):
        if previous is not None and not args.sparse:
            rows.append(change_row(last_t, previous, t, image))
        if args.sparse or t + 1e-9 >= due:
            frames[t] = image
            due = args.start + (math.floor((t - args.start) * args.fps + 1e-8) + 1) / args.fps
        last_t, previous = t, image
    if not frames:
        raise ValueError("no video frames in requested window")
    initial = sorted(frames)
    radius = 1 / args.fps
    coarse = score(frames)
    centers = strongest(rows + coarse, radius, 6)
    if audio:
        centers += [r["time_s"] for r in sorted(audio["onsets"], key=lambda r: -r["flux"])[:4]]
    regions = []
    for t in sorted(centers):
        a, b = max(args.start, t - radius), min(end, t + radius)
        if regions and regions[-1][1] >= a:
            regions[-1][1] = max(regions[-1][1], b)
        else:
            regions.append([a, b])
    if args.sparse:
        for a, b in regions:
            for _, t, image in video.frames(a, b, step=1 / args.detail_fps, preview=size):
                frames[t] = image
        rows = score(frames)
    last_t = rows[-1]["time_s"] if rows else initial[0]
    count = len(rows) + 1
    max_gap = max((r["time_s"] - r["from_s"] for r in rows), default=None)
    cuts = [r for r in rows if r["kind"] == "cut"]
    brief = [[a["time_s"], b["time_s"]] for a, b in zip(cuts, cuts[1:])
             if b["time_s"] - a["time_s"] <= .15 + 1e-9]
    # Fine sampling can split a gradual change into sub-threshold differences.
    # Keep its original interval, without assigning it a finer timestamp.
    candidates = [r["time_s"] for r in rows if r["kind"]]
    for row in coarse:
        i = bisect_right(candidates, row["from_s"])
        if row["kind"] and (i == len(candidates) or candidates[i] > row["time_s"]):
            rows.append(dict(row, scale="coarse"))
    rows.sort(key=lambda r: r["time_s"])
    # A stronger exit cut would otherwise hide the brief frame itself.
    chosen = [initial[0]]
    if brief and args.max_frames > 1:
        chosen.append(brief[0][0])
    if len(chosen) < args.max_frames and last_t not in chosen and any(r["kind"] for r in rows):
        chosen.append(last_t)
    spacing = max(0.08, (end - args.start) / (2 * args.max_frames))
    chosen = strongest(rows, spacing, args.max_frames, chosen)
    return dict(
        coarse_pts_s=initial,
        detail_windows_s=regions,
        motion=rows,
        scan="sparse" if args.sparse else "every_frame",
        sampled_count=count,
        last_pts_s=last_t,
        max_interval_s=max_gap,
        brief_changes_s=brief,
        representative_pts_s=sorted(chosen),
    )


def associate(rows, motion, key, tolerance=0.5):
    changes = [r for r in motion if r["kind"]]
    for row in rows:
        t = row[key]
        nearest = min(changes, key=lambda r: abs(t - r["time_s"]), default=None)
        match = None
        if not row.get("overlap_gap") and nearest and abs(t - nearest["time_s"]) <= tolerance:
            match = dict(
                time_s=nearest["time_s"],
                previous_s=nearest["from_s"],
                event_minus_visual_s=round(t - nearest["time_s"], 9),
            )
        row["nearest_visual"] = match


def plot(path, video, data, samples):
    import cv2 as cv
    import matplotlib
    import numpy as np

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    times = data["representative_pts_s"]
    tracks = 1 + (2 if samples else 0) + bool(data["cues"])
    fig = plt.figure(figsize=(13, 2.2 + 1.4 * tracks), layout="constrained")
    grid = fig.add_gridspec(1 + tracks, len(times), height_ratios=[1.5] + [1] * tracks)
    start, end = data["start_s"], data["end_s"]
    axes = [fig.add_subplot(grid[i + 1, :]) for i in range(tracks)]
    for i, (_, t, image) in enumerate(sample_frames(video, times, end)):
        ax = fig.add_subplot(grid[0, i])
        factor = min(1, 500 / max(image.shape[:2]))
        size = tuple(max(1, round(n * factor)) for n in image.shape[1::-1])
        ax.imshow(cv.resize(image, size, interpolation=cv.INTER_AREA)[:, :, ::-1])
        ax.set_title(f"{i + 1}   {t:.3f}s", fontsize=9)
        ax.set_axis_off()
        axes[0].axvline(t, color="#1f7966", lw=0.9, alpha=0.55)
        axes[0].text(t, 0.92, str(i + 1), transform=axes[0].get_xaxis_transform(), va="top")
    rows = data["motion"]
    axes[0].plot([r["time_s"] for r in rows], [r["change"] for r in rows], color="#1f7966")
    axes[0].set_ylabel("Frame change")
    axes[0].set_ylim(bottom=0, top=max(0.03, 1.25 * max((r["change"] for r in rows), default=0)))
    if samples:
        x, rate, power, extent = samples
        audio = data["audio"]
        hop = max(1, math.ceil(len(x) / 3000))
        starts = np.arange(0, len(x), hop)
        t = audio["start_s"] + starts / rate
        axes[1].fill_between(
            t, np.minimum.reduceat(x, starts), np.maximum.reduceat(x, starts), step="post", color="#356ea1"
        )
        axes[1].set_ylabel("PCM")
        axes[2].imshow(
            10 * np.log10(power + 1e-12),
            extent=extent,
            aspect="auto",
            origin="lower",
            vmin=-90,
            vmax=-20,
            cmap="magma",
            interpolation="nearest",
        )
        axes[2].set_ylabel("Hz")
        for a, b in audio["gaps_s"]:
            for ax in axes[1:3]:
                ax.axvspan(a, b, color="0.6", alpha=0.8)
        for row in audio["onsets"]:
            axes[1].axvline(row["time_s"], color="#ce5730", lw=0.9)
    if data["cues"]:
        ax = axes[-1]
        for i, r in enumerate(data["cues"]):
            lane = ("subtitles", "speech", "events").index(r["kind"])
            a, b = max(start, r["start_s"]), min(end, r["end_s"])
            ax.hlines(lane, a, b, lw=5, alpha=0.55, color="#426885")
            if len(data["cues"]) <= 24:
                ax.text(a, lane + 0.12, str(i + 1), fontsize=8)
        ax.set_yticks(range(3), ["Subtitle", "Speech", "Sound"])
        ax.set_ylim(-0.5, 2.6)
    for ax in axes:
        ax.set_xlim(start, end)
        ax.grid(alpha=0.14)
    axes[-1].set_xlabel("Playback time (s)")
    fig.savefig(path, dpi=115)
    plt.close(fig)


def checks(data, audio, end):
    """Surface follow-up evidence without inferring the user's question or event count."""
    flags = []
    if data["scan"] == "sparse":
        flags.append("sparse_sampling")
    if data["sampled_count"] < 2:
        flags.append("insufficient_frames_for_motion")
    if data["brief_changes_s"]:
        flags.append("inspect_brief_changes")
    if data["max_interval_s"] and data["max_interval_s"] > .25 and data["scan"] == "every_frame":
        flags.append("large_pts_intervals")
    if audio:
        if audio["gaps_s"]:
            flags.append("audio_gaps")
        if audio["activity"]["active_at_start"] or audio["activity"]["active_at_end"]:
            flags.append("audio_active_at_boundary")
        if audio["end_s"] < end - .01:
            flags.append("partial_audio")
    return flags


def review(args):
    window(args.start, args.end)
    if not (
        0.5 <= args.fps <= args.detail_fps <= 30
        and args.fps <= 8
        and 1 <= args.max_frames <= 10
        and 0.1 <= args.page_seconds <= 60
    ):
        raise ValueError(
            "check fps (0.5..8), detail-fps (fps..30), max-frames (1..10), page-seconds (0.1..60)"
        )
    if args.no_audio and (args.audio_stream is not None or args.channel != "mix" or args.annotations):
        raise ValueError("--no-audio excludes audio and annotations")
    src = Source(args.input)
    video = Video(src, args.video_stream, args.crop)
    stop = min(args.end or math.inf, video.end or math.inf)
    args.start = round(args.start, 9)
    stop = round(stop, 9)
    end = min(stop, round(args.start + args.page_seconds, 9))
    window(args.start, end)
    dest, png = Path(args.out + ".json"), Path(args.out + ".png")
    protect([src.path, *args.annotations], [dest, png])
    opts = {k: v for k, v in vars(args).items() if k not in ("input", "annotations", "out", "reuse")}
    key = fingerprint([8, src.id, opts, [(p.suffix, file_sha256(p)) for p in args.annotations]])
    if args.reuse and dest.is_file() and png.is_file():
        try:
            cache = json.loads(dest.read_text(encoding="utf-8"))
            if cache.get("key") == key and cache.get("png_sha256") == file_sha256(png):
                print(f"reused={dest} next_s={cache['next_s']}")
                return
        except (ValueError, AttributeError, KeyError):
            pass
    stream = None if args.no_audio else src.select("audio", args.audio_stream, optional=True)
    audio, samples = audio_track(src, args, end)
    cues = annotations(args, src, stream, end, audio)
    data = survey(video, args, end, audio)
    associate(cues, data["motion"], "start_s")
    if audio:
        associate(audio["onsets"], data["motion"], "time_s")
    data.update(
        source_id=src.id,
        key=key,
        start_s=args.start,
        end_s=end,
        next_s=end if end < stop else None,
        video_stream=video.stream["index"],
        crop=video.crop,
        audio=audio,
        cues=cues,
        fps=args.fps,
        detail_fps=args.detail_fps if args.sparse else None,
        checks=checks(data, audio, end),
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    plot(png, video, data, samples)
    data["png_sha256"] = file_sha256(png)
    save_json(dest, data)
    print(f"sampled={data['sampled_count']} report={dest} next_s={data['next_s']} checks={data['checks']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input")
    ap.add_argument("--start", type=float, default=0)
    ap.add_argument("--end", type=float)
    ap.add_argument("--page-seconds", type=float, default=60)
    ap.add_argument("--sparse", action="store_true", help="skip between overview samples, can miss short events")
    ap.add_argument("--fps", type=float, default=2, help="overview grid rate")
    ap.add_argument("--detail-fps", type=float, default=12, help="resampling rate with --sparse")
    ap.add_argument("--max-frames", type=int, default=6)
    ap.add_argument("--crop", type=parse_crop)
    ap.add_argument("--video-stream", type=int)
    ap.add_argument("--no-audio", action="store_true")
    ap.add_argument("--audio-stream", type=int)
    ap.add_argument("--channel", type=parse_channel, default="mix")
    ap.add_argument(
        "--annotations",
        type=Path,
        action="append",
        default=[],
        help="repeat for SRT, VTT or listen.py JSON",
    )
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--out", required=True, help="output prefix")
    args = ap.parse_args()
    try:
        import cv2 as cv
        cv.setNumThreads(1)
        review(args)
    except Exception as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    main()
