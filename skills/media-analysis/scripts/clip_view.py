#!/usr/bin/env python3
"""Inspect a time window of a video: timestamped frame sheet + optional audio WAV."""
import argparse
import math
import os
import re
import shutil
import sys
import tempfile

from frame_sheet import duration_of, parse_crop, run, video_info

if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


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

    video, fmt = video_info(args.input, args.crop)
    dur = duration_of(video, fmt)
    fps = parse_fps(video.get("avg_frame_rate"))
    end = min(args.end, dur)
    if end <= args.start:
        raise SystemExit(f"error: window starts at/after end of media ({dur:.3f}s)")
    period = 1 / fps if fps and fps > 0 else 0.04

    if args.fps is not None:
        if not math.isfinite(args.fps) or args.fps <= 0:
            ap.error("--fps must be a positive finite number")
        count = max(1, int(round((end - args.start) * args.fps)))
        if count > args.max_frames:
            ap.error(f"--fps yields {count} frames (> --max-frames {args.max_frames}); lower --fps or use --frames")
        times = [args.start + (i + 0.5) * (end - args.start) / count for i in range(count)]
    else:
        count = args.frames if args.frames is not None else 9
        if count > args.max_frames:
            ap.error(f"{count} frames exceed --max-frames {args.max_frames}")
        if count == 1:
            times = [(args.start + end) / 2]
        else:
            times = [args.start + (end - args.start) * i / (count - 1) for i in range(count)]
    times = [min(t, max(args.start, dur - period)) for t in times]

    try:
        import cv2
        import numpy as np
    except Exception as exc:
        sys.stderr.write(
            f"error: clip_view needs OpenCV and NumPy ({exc}); run with the venv python that has them\n"
        )
        raise SystemExit(1)

    cv2.setNumThreads(1)
    vf = []
    if args.crop:
        x, y, w, h = args.crop
        vf.append(f"crop={w}:{h}:{x}:{y}:exact=1")
    vf.append(f"scale={args.width}:-2,showinfo")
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
        timestamps = []
        for i, t in enumerate(times, 1):
            frame_path = os.path.join(tmp, f"frame_{i:03d}.png")
            # Seek to the first frame at/after the request. Near EOF it may not exist.
            # Retain the actual PTS (relative to file start) instead of labelling a guess.
            for back in (0, 1, 2, 4):
                seek = max(args.start, t - back * period)
                result = run([
                    "ffmpeg", "-hide_banner", "-loglevel", "info", "-y", "-threads", "1",
                    "-filter_threads", "1", "-ss", f"{seek:.6f}", "-copyts", "-start_at_zero",
                    "-i", args.input, "-map", "0:v:0", "-frames:v", "1", "-vf", vf,
                    "-threads:v", "1", "-update", "1", frame_path,
                ])
                match = re.search(r"showinfo.*?\bpts_time:\s*([0-9.eE+-]+)", result.stderr)
                if match and os.path.isfile(frame_path):
                    actual = float(match.group(1))
                    if args.start - 1e-5 <= actual <= end + 1e-5:
                        timestamps.append(actual)
                        break
                if seek == args.start:
                    break
            if len(timestamps) != i:
                raise SystemExit(f"error: no frame near {t:g}s inside requested window")
            im = cv2.imread(frame_path)
            if im is None:
                raise SystemExit(f"error: cannot read extracted frame at {t:g}s")
            label = f"t={actual:.3f}s"
            im = cv2.copyMakeBorder(im, 34, 0, 0, 0, cv2.BORDER_CONSTANT, value=(28, 28, 28))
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
                "-i", args.input, "-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(args.audio_rate),
                "-c:a", "pcm_s16le", audio_out,
            ])

    print("pts_s=" + ",".join(f"{t:.6f}" for t in timestamps))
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
