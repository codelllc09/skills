#!/usr/bin/env python3
"""Optional deep point tracking with CoTracker3 (Meta, CC BY-NC 4.0 weights via torch.hub).

Tracks arbitrary points through a short clip without any template; handles deformation
and occlusion better than template/LK on textured scenes. Needs torch (CPU is fine for
short clips) and internet on the first run to download the ~100 MB checkpoint.
"""
import argparse
import csv
import math
import os
import sys

if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


def fail(msg, code=1):
    sys.stderr.write(msg.rstrip() + "\n")
    raise SystemExit(code)


def parse_rect(value):
    parts = value.split(",")
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("rect must be x,y,w,h")
    try:
        x, y, w, h = (int(p) for p in parts)
    except ValueError:
        raise argparse.ArgumentTypeError("rect must be four integers x,y,w,h")
    if x < 0 or y < 0 or w <= 0 or h <= 0:
        raise argparse.ArgumentTypeError("rect needs x,y >= 0 and w,h > 0")
    return x, y, w, h


def parse_points(value):
    pts = []
    for chunk in value.split(";"):
        if not chunk.strip():
            continue
        parts = chunk.split(",")
        if len(parts) != 2:
            raise argparse.ArgumentTypeError("points must be x,y;x,y;...")
        try:
            pts.append((float(parts[0]), float(parts[1])))
        except ValueError:
            raise argparse.ArgumentTypeError("points must be x,y;x,y;...")
    if not pts:
        raise argparse.ArgumentTypeError("points is empty")
    return pts


def parse_grid(value):
    parts = value.split(",")
    if len(parts) != 5:
        raise argparse.ArgumentTypeError("grid must be x0,y0,x1,y1,step")
    try:
        x0, y0, x1, y1, step = (float(p) for p in parts)
    except ValueError:
        raise argparse.ArgumentTypeError("grid must be x0,y0,x1,y1,step")
    if step <= 0 or x1 < x0 or y1 < y0:
        raise argparse.ArgumentTypeError("grid needs x1>=x0, y1>=y0, step>0")
    xs, ys = [], []
    x = x0
    while x <= x1 + 1e-9 and len(xs) <= 100:
        xs.append(x)
        x += step
    y = y0
    while y <= y1 + 1e-9 and len(ys) <= 100:
        ys.append(y)
        y += step
    pts = [(x, y) for y in ys for x in xs]
    if len(pts) > 200:
        raise argparse.ArgumentTypeError("grid has too many points (>200)")
    return pts


def cmd(args):
    try:
        import cv2
        import numpy as np
    except Exception as exc:
        fail(f"error: cotracker_track needs OpenCV and NumPy ({exc})")
    try:
        import torch
    except Exception as exc:
        fail(f"error: cotracker_track needs torch ({exc}); install CPU torch or use track.py lk/flow")
    cv2.setNumThreads(1)
    torch.set_num_threads(max(1, args.threads))

    pts0 = args.points if args.points else args.grid
    cap = cv2.VideoCapture(args.input)
    if not cap.isOpened():
        fail(f"error: cannot open video {args.input}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if args.roi is None:
        rx, ry, rw, rh = 0, 0, W, H
    else:
        rx, ry, rw, rh = args.roi
        if rx + rw > W or ry + rh > H:
            fail(f"error: --roi {rx},{ry},{rw},{rh} exceeds frame {W}x{H}")
    for x, y in pts0:
        if not (rx <= x < rx + rw and ry <= y < ry + rh):
            fail(f"error: point {x:g},{y:g} is outside --roi {rx},{ry},{rw},{rh}")
    if not math.isfinite(args.start) or args.start < 0:
        fail("error: --start must be a non-negative finite number")
    if args.frames < 1:
        fail("error: --frames must be >= 1")

    f0 = int(round(args.start * fps)) if fps > 0 else 0
    if fps > 0:
        cap.set(cv2.CAP_PROP_POS_FRAMES, f0)
    elif args.start > 0:
        fail("error: --start needs a known frame rate")
    frames = []
    times = []
    idx = 0
    while len(frames) < args.frames:
        ok, fr = cap.read()
        if not ok:
            break
        frames.append(cv2.cvtColor(fr[ry:ry + rh, rx:rx + rw], cv2.COLOR_BGR2RGB))
        times.append((f0 + idx) / fps if fps > 0 else float(idx))
        idx += 1
    cap.release()
    if not frames:
        fail("error: no frames read")
    if len(frames) < 2:
        fail("error: need at least 2 frames to track")

    try:
        cotracker = torch.hub.load("facebookresearch/co-tracker", "cotracker3_offline",
                                    trust_repo=True, skip_validation=True)
    except Exception as exc:
        fail(f"error: cannot load CoTracker3 via torch.hub ({exc}); check internet / torch install")
    video = torch.tensor(np.stack(frames)).permute(0, 3, 1, 2)[None].float()
    queries = torch.tensor([[[0.0, float(x - rx), float(y - ry)] for x, y in pts0]], dtype=torch.float32)
    import time
    t0 = time.time()
    with torch.no_grad():
        tracks, vis = cotracker(video, queries=queries)
    elapsed = time.time() - t0
    tr = tracks[0].cpu().numpy()  # (T, N, 2)
    vv = vis[0].cpu().numpy().astype(float)  # (T, N)
    K = len(pts0)
    N = len(frames)
    tr[:, :, 0] += rx
    tr[:, :, 1] += ry

    out = np.zeros((N, K, 5), dtype=np.float32)
    for t in range(N):
        out[t, :, 0] = f0 + t
        out[t, :, 1] = times[t]
        out[t, :, 2:4] = tr[t]
        out[t, :, 4] = vv[t]
    prefix = args.out
    os.makedirs(os.path.dirname(os.path.abspath(prefix + ".npy")) or ".", exist_ok=True)
    np.save(prefix + ".npy", out)
    csv_path = prefix + ".csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["frame", "time", "point", "x", "y", "vis"])
        for t in range(N):
            for k in range(K):
                w.writerow([f0 + t, f"{times[t]:.6g}", k, f"{tr[t, k, 0]:.6g}", f"{tr[t, k, 1]:.6g}", f"{vv[t, k]:.3g}"])

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception as exc:
        fail(f"error: matplotlib missing ({exc}); cannot draw {prefix}.png")
    fig, axs = plt.subplots(2, 1, figsize=(12, 5), sharex=True, layout="constrained")
    for k in range(K):
        axs[0].plot(times, tr[:, k, 0], linewidth=0.9, label=f"p{k}")
        axs[1].plot(times, tr[:, k, 1], linewidth=0.9, label=f"p{k}")
    axs[0].set_ylabel("x (px)")
    axs[1].set_ylabel("y (px)")
    axs[1].set_xlabel("time (s)")
    axs[1].invert_yaxis()
    for ax in axs:
        ax.grid(alpha=0.3)
    if K <= 10:
        axs[0].legend(fontsize=8)
    axs[0].set_title(f"CoTracker3 offline: {os.path.basename(args.input)} ({N} frames, {K} points)")
    png_path = prefix + ".png"
    fig.savefig(os.path.abspath(png_path), dpi=110)
    plt.close(fig)
    print(f"frames={N} points={K} seconds={elapsed:.1f} vis_mean={float(vv.mean()):.2f} "
          f"model=cotracker3_offline npy={prefix}.npy csv={csv_path} png={png_path}")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Optional CoTracker3 deep point tracking (needs torch; ~100MB weights).")
    ap.add_argument("input", help="video file")
    ap.add_argument("--points", type=parse_points, help="x,y;x,y;... in source pixels (at the first processed frame)")
    ap.add_argument("--grid", type=parse_grid, help="x0,y0,x1,y1,step in source pixels")
    ap.add_argument("--roi", type=parse_rect, help="crop x,y,w,h (default whole frame)")
    ap.add_argument("--start", type=float, default=0.0, help="start time in seconds (default 0)")
    ap.add_argument("--frames", type=int, default=60, help="number of frames from --start (default 60)")
    ap.add_argument("--threads", type=int, default=4, help="torch CPU threads (default 4)")
    ap.add_argument("--out", required=True, help="output prefix -> .npy .csv .png")
    args = ap.parse_args()
    if (args.points is None) == (args.grid is None):
        ap.error("give exactly one of --points or --grid")
    if args.threads < 1:
        ap.error("--threads must be >= 1")
    return cmd(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        sys.stderr.write(f"error: {exc}\n")
        sys.exit(1)
