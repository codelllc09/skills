#!/usr/bin/env python3
"""Extract frames at given times (or a uniform fps) and tile them into one PNG."""
import argparse
import json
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


def video_info(path, crop):
    r = run([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
        "stream=width,height,duration,avg_frame_rate:stream_tags=rotate:"
        "stream_side_data=rotation:format=duration", "-of", "json", path,
    ])
    info = json.loads(r.stdout)
    if not info.get("streams"):
        raise SystemExit("error: no video stream")
    video = info["streams"][0]
    if crop:
        rotation = float(video.get("tags", {}).get("rotate", 0))
        for sd in video.get("side_data_list", []):
            rotation = float(sd.get("rotation", rotation))
        w, h = video["width"], video["height"]
        if rotation % 90:
            raise SystemExit("error: cannot verify crop for non-right-angle rotation")
        if rotation % 180:
            w, h = h, w
        x, y, cw, ch = crop
        if x + cw > w or y + ch > h:
            raise SystemExit(f"error: crop exceeds displayed frame {w}x{h}")
    return video, info.get("format", {})


def duration_of(video, fmt):
    for stream in (video, fmt):
        try:
            duration = float(stream["duration"])
            if math.isfinite(duration) and duration > 0:
                return duration
        except (KeyError, ValueError):
            pass
    raise SystemExit("error: cannot read duration with ffprobe")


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
        description="Extract frames at --times or uniform --fps and tile into one PNG."
    )
    ap.add_argument("input", help="video file")
    ap.add_argument("--out", required=True, help="output PNG path")
    ap.add_argument("--times", help="comma-separated seconds, e.g. 1.5,3,4.5")
    ap.add_argument("--fps", type=float, help="uniform sampling rate (frames per second)")
    ap.add_argument("--cols", type=int, default=4, help="columns in the sheet (default 4)")
    ap.add_argument("--width", type=int, default=480, help="per-frame scaled width (default 480)")
    ap.add_argument("--crop", type=parse_crop, help="crop before scaling: x,y,w,h in source pixels")
    ap.add_argument("--max-frames", type=int, default=48, help="refuse more frames than this (default 48)")
    args = ap.parse_args()

    if (args.times is None) == (args.fps is None):
        ap.error("give exactly one of --times or --fps")
    if args.cols < 1:
        ap.error("--cols must be >= 1")
    if args.width < 2:
        ap.error("--width must be >= 2")
    if args.max_frames < 1:
        ap.error("--max-frames must be >= 1")

    if args.times is not None:
        try:
            times = [float(t) for t in args.times.split(",") if t.strip() != ""]
        except ValueError:
            ap.error("--times must be comma-separated numbers")
        if any(not math.isfinite(t) or t < 0 for t in times):
            ap.error("--times values must be non-negative finite numbers")
    else:
        if not math.isfinite(args.fps) or args.fps <= 0:
            ap.error("--fps must be a positive finite number")
        duration = duration_of(*video_info(args.input, args.crop))
        count = max(1, int(duration * args.fps))
        if count > args.max_frames:
            ap.error(
                f"--fps yields {count} frames (> --max-frames {args.max_frames}); "
                "lower --fps or use --times"
            )
        times = [i / args.fps for i in range(count)]

    if not times:
        ap.error("no frames selected")
    if len(times) > args.max_frames:
        ap.error(f"{len(times)} frames exceed --max-frames {args.max_frames}")

    vf = []
    if args.crop:
        if args.times is not None:
            video_info(args.input, args.crop)
        x, y, w, h = args.crop
        vf.append(f"crop={w}:{h}:{x}:{y}:exact=1")
    vf.append(f"scale={args.width}:-2")
    vf = ",".join(vf)

    out = os.path.abspath(args.out)
    outdir = os.path.dirname(out) or "."
    try:
        os.makedirs(outdir, exist_ok=True)
        tmp = tempfile.mkdtemp(prefix=".frame_sheet-", dir=outdir)
    except OSError as exc:
        sys.stderr.write(f"error: cannot create temp dir in {outdir}: {exc}\n")
        raise SystemExit(1)
    try:
        for i, t in enumerate(times, 1):
            frame = os.path.join(tmp, f"frame_{i:03d}.png")
            run([
                "ffmpeg", "-loglevel", "error", "-y", "-threads", "1",
                "-filter_threads", "1", "-ss", f"{t:.3f}", "-i", args.input,
                "-map", "0:v:0", "-frames:v", "1", "-vf", vf, "-threads:v", "1", frame,
            ])
            if not os.path.exists(frame):
                raise SystemExit(f"error: no frame at {t:g}s (past end of media?)")
        rows = math.ceil(len(times) / args.cols)
        run([
            "ffmpeg", "-loglevel", "error", "-y", "-threads", "1",
            "-filter_threads", "1", "-framerate", "1", "-i",
            os.path.join(tmp, "frame_%03d.png"),
            "-vf", f"tile={args.cols}x{rows}:padding=8:margin=8",
            "-frames:v", "1", "-update", "1", out,
        ])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"frames={len(times)} cols={args.cols} rows={rows} width={args.width} out={out}")


if __name__ == "__main__":
    main()
