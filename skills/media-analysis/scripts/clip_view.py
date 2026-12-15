#!/usr/bin/env python3
"""Sample unique presentation times, optionally one page at a time."""

import argparse
import json
import math
from pathlib import Path

from frame_sheet import parse_crop
from media_io import (
    Audio,
    Source,
    Video,
    channel_arg,
    fingerprint,
    protect,
    resize,
    sample_frames,
    save_json,
    sheet,
    window,
    write_png,
)


def requests(args, end):
    duration = end - args.start
    if args.times is not None:
        times = sorted(set(float(t) for t in args.times.split(",")))
        if not all(args.start <= t < end for t in times):
            raise ValueError("--times must be within [start,end)")
        return times
    if args.fps is not None:
        if not 0 < args.fps <= 10000:
            raise ValueError("require 0 < fps <= 10000")
        count = max(1, math.ceil(duration * args.fps - 1e-9))
    else:
        count = args.frames if args.frames is not None else 9
    if not 1 <= count <= 1_000_000:
        raise ValueError("require 1..1000000 requests")
    if not args.page_size and count > args.max_frames:
        raise ValueError("exceeds --max-frames, use --page-size")
    if args.fps:
        return [args.start + i / args.fps for i in range(count)]
    if count == 1:
        return [args.start + duration / 2]
    return [args.start + duration * i / (count - 1) for i in range(count - 1)] + [end]


def samples(video, times, start, end, midpoint=False):
    tail = times[-1] == end
    previous = None
    for target, t, image in sample_frames(video, times[:-1] if tail else times, end):
        previous = t
        yield target, t, image
    # The last endpoint denotes the last *actual* frame strictly before end.
    if tail or (midpoint and previous is None):
        span = 1
        while True:
            left = max(start, end - span)
            last = None
            for _, t, image in video.frames(left, end):
                last = t, image
            if last:
                if previous is None or last[0] > previous:
                    yield times[-1], *last
                break
            if left <= start or (previous is not None and left <= previous):
                break
            span *= 2


def extract_audio(args, source, start, end, wav):
    if args.no_audio:
        return None
    stream = source.select("audio", args.audio_stream, optional=True)
    if not stream or (stream["offset_s"] or 0) >= end:
        return None
    audio = Audio(source, stream["index"], start, end)
    wav.parent.mkdir(parents=True, exist_ok=True)
    audio.decode(args.audio_rate, args.channel, wav)
    # Includes WAVE_FORMAT_EXTENSIBLE (e.g. surround sound) on Python 3.11.
    duration = Source(wav).duration
    if not duration:
        wav.unlink()
        return None
    return dict(
        path=str(wav),
        stream=stream["index"],
        channel=args.channel,
        start_s=audio.start,
        duration_s=duration,
        gaps_s=audio.gaps,
        rate=args.audio_rate,
    )


def view(args):
    import cv2 as cv

    cv.setNumThreads(1)
    source = Source(args.input)
    video = Video(source, args.video_stream, args.crop)
    args.start = round(args.start, 9)
    end = round(min(args.end, video.end or args.end), 9)
    window(args.start, end)
    if args.no_audio and (args.audio_out or args.audio_stream is not None or args.channel != "mix"):
        raise ValueError("conflicting --no-audio options")
    if not (1 <= args.cols <= 128 and 2 <= args.width <= 8192 and 1 <= args.max_frames <= 10000):
        raise ValueError("invalid columns, width or frame limit")
    if args.page_size is not None and not 1 <= args.page_size <= args.max_frames:
        raise ValueError("--page-size must be within 1..max-frames")
    times = [round(t, 9) for t in requests(args, end)]
    if len(times) > args.max_frames and not args.page_size:
        raise ValueError("exceeds --max-frames")
    key = fingerprint(
        [
            3,
            source.id,
            {k: v for k, v in vars(args).items() if k not in ("input", "resume", "out", "audio_out")},
        ]
    )
    start = args.start
    inputs = [source.path, args.resume]
    if args.resume:
        prev = json.loads(Path(args.resume).read_text(encoding="utf-8"))
        if key != prev.get("key") or prev.get("next_s") is None:
            raise ValueError("resume mismatch or no more pages")
        inputs.append((prev.get("audio") or {}).get("path"))
        inputs.extend(row.get("path") for row in prev["frames"])
        start = prev["next_s"]
        target = prev["next_request_s"]
        times = [t for t in times if t >= target]
        if not times or times[0] != target or not args.start < start < end:
            raise ValueError("invalid cursor")
    out = Path(args.out).resolve()
    manifest = out.with_suffix(".json")
    wav = Path(args.audio_out).resolve() if args.audio_out else out.with_suffix(".wav")
    outputs = [manifest, out, None if args.no_audio else wav]
    protect(inputs, outputs)
    items, rows = [], []
    next_s = next_request = None
    for target, t, image in samples(video, times, start, end, args.frames == 1):
        if args.resume and not rows and t != start:
            raise ValueError("resume cursor no longer matches video PTS")
        if len(rows) >= (args.page_size or args.max_frames):
            next_s, next_request = t, target
            break
        if (len(rows) + 1) * args.width * max(1, round(video.height * args.width / video.width)) > 32000000:
            raise ValueError("reduce width or page size")
        items.append((f"{t:.6f}s", resize(image, args.width)))
        row = dict(request_s=target, pts_s=t)
        if args.save_frames:
            path = out.parent / (out.stem + ".frames") / f"{len(rows):04}.png"
            protect(inputs, [*outputs, path])
            write_png(path, image)
            row["path"] = str(path)
        rows.append(row)
    if not rows:
        raise ValueError("no frame in window at or after requested times")
    canvas = sheet(items, args.cols, args.width)
    audio = extract_audio(args, source, start, next_s or end, wav)
    write_png(out, canvas)
    save_json(
        manifest,
        dict(
            key=key,
            source_id=source.id,
            video_stream=video.stream["index"],
            crop=video.crop,
            start_s=start,
            end_s=next_s or end,
            next_s=next_s,
            next_request_s=next_request,
            frames=rows,
            audio=audio,
        ),
    )
    print("pts_s=" + ",".join(f"{row['pts_s']:.6f}" for row in rows))
    print(
        f"frames={len(rows)} cols={args.cols} out={out} audio={audio['path'] if audio else 'none'} "
        f"manifest={manifest} next_s={next_s}"
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input")
    ap.add_argument("--start", type=float, required=True)
    ap.add_argument("--end", type=float, required=True)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--frames", type=int, help="sample across the window, default 9")
    g.add_argument("--fps", type=float)
    g.add_argument("--times", help="comma-separated playback seconds")
    ap.add_argument("--video-stream", type=int)
    ap.add_argument("--crop", type=parse_crop)
    ap.add_argument("--width", type=int, default=480)
    ap.add_argument("--cols", type=int, default=3)
    ap.add_argument("--max-frames", type=int, default=48)
    ap.add_argument("--page-size", type=int)
    ap.add_argument("--resume", help="preceding page JSON, keep options and change --out")
    ap.add_argument(
        "--save-frames", action="store_true", help="also save unlabelled PNGs at native resolution"
    )
    ap.add_argument("--out", required=True)
    ap.add_argument("--audio-out")
    ap.add_argument("--audio-stream", type=int)
    ap.add_argument("--channel", type=channel_arg, default="mix")
    ap.add_argument("--no-audio", action="store_true")
    ap.add_argument("--audio-rate", type=int, default=16000)
    args = ap.parse_args()
    try:
        window(args.start, args.end)
        view(args)
    except Exception as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    main()
