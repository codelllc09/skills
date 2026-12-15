#!/usr/bin/env python3
"""Inspect a time window of a video: timestamped frame sheet + optional audio WAV."""
import argparse
import math
import os
import shutil
import subprocess
import sys
import tempfile

if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


def run(cmd):
    try:
        r = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
            stdin=subprocess.DEVNULL,
        )
    except OSError as exc:
        sys.stderr.write(f"error: cannot run {cmd[0]}: {exc}\n")
        raise SystemExit(1)
    if r.returncode != 0:
        sys.stderr.write("command failed: " + " ".join(cmd) + "\n")
        sys.stderr.write((r.stderr or "")[-800:] + "\n")
        raise SystemExit(1)
    return r


def probe_value(args):
    r = run(["ffprobe", "-v", "error", *args, "-of", "default=nw=1:nk=1"])
    return (r.stdout or "").strip()


def parse_fps(text):
    if not text:
        return None
    if "/" in text:
        a, b = text.split("/", 1)
        try:
            return float(a) / float(b) if float(b) else None
        except ValueError:
            return None
    try:
        return float(text) or None
    except ValueError:
        return None


def parse_crop(value):
    parts = value.split(",")
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("crop must be x,y,w,h")
    try:
        x, y, w, h = (int(p) for p in parts)
    except ValueError:
        raise argparse.ArgumentTypeError("crop must be four integers x,y,w,h")
    if x < 0 or y < 0 or w <= 0 or h <= 0:
        raise argparse.ArgumentTypeError("crop needs x,y >= 0 and w,h > 0")
    return x, y, w, h


def main():
    ap = argparse.ArgumentParser(
        description="Inspect a time window: timestamped frame sheet PNG and clipped audio WAV."
    )
    ap.add_argument("input", help="video file")
    ap.add_argument("--start", type=float, required=True, help="window start in seconds")
    ap.add_argument("--end", type=float, required=True, help="window end in seconds")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--frames", type=int, help="number of sample frames across the window (default 9)")
    g.add_argument("--fps", type=float, help="uniform sampling rate inside the window")
    ap.add_argument("--crop", type=parse_crop, help="crop before scaling: x,y,w,h in source pixels")
    ap.add_argument("--width", type=int, default=480, help="per-frame scaled width (default 480)")
    ap.add_argument("--cols", type=int, default=3, help="columns in the sheet (default 3)")
    ap.add_argument("--max-frames", type=int, default=48, help="refuse more frames than this (default 48)")
    ap.add_argument("--out", required=True, help="output PNG path")
    ap.add_argument("--audio-out", help="clipped WAV path (default: <out>.wav)")
    ap.add_argument("--no-audio", action="store_true", help="do not extract the window audio")
    ap.add_argument("--audio-rate", type=int, default=16000, help="WAV sample rate (default 16000)")
    args = ap.parse_args()

    if not math.isfinite(args.start) or not math.isfinite(args.end):
        ap.error("--start and --end must be finite numbers")
    if args.start < 0:
        ap.error("--start must be >= 0")
    if args.end <= args.start:
        ap.error("--end must be greater than --start")
    if args.cols < 1:
        ap.error("--cols must be >= 1")
    if args.width < 2:
        ap.error("--width must be >= 2")
    if args.max_frames < 1:
        ap.error("--max-frames must be >= 1")
    if args.frames is not None and args.frames < 1:
        ap.error("--frames must be >= 1")

    try:
        dur = float(probe_value(["-show_entries", "format=duration", args.input]))
    except ValueError:
        raise SystemExit("error: cannot read duration with ffprobe")
    if not math.isfinite(dur) or dur <= 0:
        raise SystemExit("error: cannot read duration with ffprobe")
    fps = parse_fps(probe_value(["-select_streams", "v:0", "-show_entries", "stream=r_frame_rate", args.input]))
    end = min(args.end, dur)
    if end <= args.start:
        raise SystemExit(f"error: window starts at/after end of media ({dur:.3f}s)")
    half = 0.5 / fps if fps else 0.001

    if args.fps is not None:
        if not math.isfinite(args.fps) or args.fps <= 0:
            ap.error("--fps must be a positive finite number")
        count = max(1, int(round((end - args.start) * args.fps)))
        if count > args.max_frames:
            ap.error(f"--fps yields {count} frames (> --max-frames {args.max_frames}); lower --fps or use --frames")
        times = [args.start + (i + 0.5) / args.fps for i in range(count)]
    else:
        count = args.frames if args.frames is not None else 9
        if count > args.max_frames:
            ap.error(f"{count} frames exceed --max-frames {args.max_frames}")
        if count == 1:
            times = [(args.start + end) / 2]
        else:
            times = [args.start + (end - args.start) * i / (count - 1) for i in range(count)]
    times = [min(max(t, 0.0), dur - half) for t in times]

    try:
        import cv2
        import numpy as np
    except Exception as exc:
        sys.stderr.write(
            f"error: clip_view needs OpenCV and NumPy ({exc}); run with the venv python that has them\n"
        )
        raise SystemExit(1)

    vf = []
    if args.crop:
        x, y, w, h = args.crop
        vf.append(f"crop={w}:{h}:{x}:{y}")
    vf.append(f"scale={args.width}:-2")
    vf = ",".join(vf)

    out = os.path.abspath(args.out)
    outdir = os.path.dirname(out) or "."
    try:
        os.makedirs(outdir, exist_ok=True)
        tmp = tempfile.mkdtemp(prefix=".clip_view-", dir=outdir)
    except OSError as exc:
        sys.stderr.write(f"error: cannot create temp dir in {outdir}: {exc}\n")
        raise SystemExit(1)
    try:
        frames = []
        for i, t in enumerate(times, 1):
            frame_path = os.path.join(tmp, f"frame_{i:03d}.png")
            run([
                "ffmpeg", "-loglevel", "error", "-y", "-threads", "1",
                "-filter_threads", "1", "-ss", f"{t:.4f}", "-i", args.input,
                "-frames:v", "1", "-vf", vf, frame_path,
            ])
            if not os.path.exists(frame_path):
                raise SystemExit(f"error: no frame at {t:g}s (past end of media?)")
            im = cv2.imread(frame_path)
            if im is None:
                raise SystemExit(f"error: cannot read extracted frame at {t:g}s")
            label = f"t={t:.2f}s"
            scale = max(0.45, min(1.0, im.shape[1] / 900.0))
            cv2.putText(im, label, (8, 26), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 3, cv2.LINE_AA)
            cv2.putText(im, label, (8, 26), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 1, cv2.LINE_AA)
            frames.append(im)
        rows = math.ceil(len(frames) / args.cols)
        cell_w = max(f.shape[1] for f in frames)
        cell_h = max(f.shape[0] for f in frames)
        pad = 8
        canvas = np.full(
            (rows * cell_h + (rows + 1) * pad, args.cols * cell_w + (args.cols + 1) * pad, 3),
            28, dtype=np.uint8,
        )
        for idx, im in enumerate(frames):
            r, c = divmod(idx, args.cols)
            y0 = pad + r * (cell_h + pad)
            x0 = pad + c * (cell_w + pad)
            canvas[y0:y0 + im.shape[0], x0:x0 + im.shape[1]] = im
        if not cv2.imwrite(out, canvas):
            raise SystemExit(f"error: cannot write {out}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    audio_out = "none"
    if not args.no_audio:
        has_audio = bool(probe_value(["-select_streams", "a", "-show_entries", "stream=index", args.input]))
        if has_audio:
            audio_out = os.path.abspath(args.audio_out or (os.path.splitext(out)[0] + ".wav"))
            run([
                "ffmpeg", "-loglevel", "error", "-y", "-threads", "1",
                "-ss", f"{args.start:.4f}", "-t", f"{end - args.start:.4f}",
                "-i", args.input, "-vn", "-ac", "1", "-ar", str(args.audio_rate),
                "-c:a", "pcm_s16le", audio_out,
            ])

    print(
        f"frames={len(times)} cols={args.cols} rows={rows} range={args.start:.2f}-{end:.2f}s "
        f"out={out} audio={audio_out}"
    )


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        sys.stderr.write(f"error: {exc}\n")
        raise SystemExit(1)
