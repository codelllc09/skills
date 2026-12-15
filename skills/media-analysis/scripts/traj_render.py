#!/usr/bin/env python3
"""Segment a 2D trajectory (by pauses/gaps or explicit time ranges) and render one card per segment."""
import argparse
import csv
import glob
import json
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


def require():
    try:
        import numpy as np
    except Exception as exc:
        fail(f"error: traj_render needs numpy ({exc})")
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception as exc:
        fail(f"error: traj_render needs matplotlib ({exc}); run with the venv python that has them")
    return np, plt


def read_track(path):
    np, _ = require()
    if path.lower().endswith(".npy"):
        arr = np.load(path, allow_pickle=False)
        if arr.ndim != 2 or arr.shape[1] < 3:
            fail("error: .npy track must be Nx3 (t,x,y) or NxK with frame,time,x,y,...")
        if arr.shape[1] >= 4:
            t, x, y = arr[:, 1], arr[:, 2], arr[:, 3]
        else:
            t, x, y = arr[:, 0], arr[:, 1], arr[:, 2]
    else:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            rows = [r for r in csv.reader(fh) if r and any(c.strip() for c in r)]
        if len(rows) < 2:
            fail("error: track CSV is empty")
        try:
            float(rows[0][0])
            header = None
        except ValueError:
            header = [c.strip().lower() for c in rows[0]]
            rows = rows[1:]
        if header and "point" in header:
            fail("error: track CSV is a multi-point LK table (has a 'point' column); filter one point first")
        if header and all(k in header for k in ("time", "x", "y")):
            ti, xi, yi = header.index("time"), header.index("x"), header.index("y")
        elif len(rows[0]) >= 4:
            ti, xi, yi = 1, 2, 3
        else:
            ti, xi, yi = 0, 1, 2
        t, x, y = [], [], []
        for r in rows:
            if len(r) <= max(ti, xi, yi):
                continue
            try:
                tt, xx, yy = float(r[ti]), float(r[xi]), float(r[yi])
            except ValueError:
                continue
            t.append(tt)
            x.append(xx)
            y.append(yy)
        t, x, y = np.array(t), np.array(x), np.array(y)
    ok = np.isfinite(t) & np.isfinite(x) & np.isfinite(y)
    t, x, y = t[ok], x[ok], y[ok]
    if len(t) < 2:
        fail("error: need at least 2 finite (t,x,y) points")
    order = np.argsort(t, kind="stable")
    return t[order], x[order], y[order]


def parse_segments(spec):
    out = []
    for chunk in spec.split(","):
        if not chunk.strip():
            continue
        a, sep, b = chunk.partition("-")
        try:
            a, b = float(a), float(b)
        except ValueError:
            raise SystemExit("error: --segments must be comma-separated a-b ranges in seconds")
        if not sep or b <= a:
            raise SystemExit("error: --segments ranges need a<b")
        out.append((a, b))
    if not out:
        raise SystemExit("error: --segments is empty")
    return out


def auto_segments(t, x, y, max_gap, min_speed, pause_min, min_seg):
    np, _ = require()
    n = len(t)
    dt = np.diff(t)
    dist = np.hypot(np.diff(x), np.diff(y))
    speed = np.where(dt > 0, dist / np.maximum(dt, 1e-9), 0.0)
    if len(dt) and float(np.median(dt)) > max_gap:
        sys.stderr.write(
            f"warning: median sample interval {float(np.median(dt)):.3f}s exceeds --max-gap {max_gap:.3f}s; "
            "auto segmentation will collapse to one segment (raise --max-gap or use --segments)\n"
        )
    bounds = {0, n}
    # 1) time gaps -> clean break
    for i in np.where(dt > max_gap)[0]:
        bounds.add(int(i) + 1)
    # 2) low-speed runs longer than pause_min -> break at the run center
    low = speed < min_speed
    i = 0
    while i < len(low):
        if not low[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(low) and low[j + 1]:
            j += 1
        dur = float(t[j + 1] - t[i])
        if dur >= pause_min:
            bounds.add(int((i + j + 1) // 2) + 1)
        i = j + 1
    idx = sorted(bounds)
    segs = []
    dropped = 0
    for a, b in zip(idx[:-1], idx[1:]):
        if b - a < 2:
            continue
        dur = float(t[b - 1] - t[a])
        if dur < min_seg and len(idx) > 2:
            dropped += 1
            continue
        segs.append((a, b))
    if dropped:
        sys.stderr.write(f"warning: dropped {dropped} short segment(s) (< --min-seg or <2 points)\n")
    if not segs:
        segs = [(0, n)]
    return segs


def find_cjk_font():
    patterns = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK*.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK*.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-*.ttc",
        "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
        os.path.expanduser("~/.local/share/fonts/*CJK*"),
        "C:/Windows/Fonts/msyh.ttc",
    ]
    for pat in patterns:
        hits = sorted(glob.glob(pat))
        if hits:
            return hits[0]
    return None


def main():
    ap = argparse.ArgumentParser(description="Segment a 2D trajectory and draw one card per segment.")
    ap.add_argument("track", help="track .npy/.csv from track.py (frame,time,x,y,... or t,x,y)")
    ap.add_argument("--out", required=True, help="output PNG path")
    ap.add_argument("--segments", help="explicit time ranges: a-b,c-d (seconds) instead of auto segmentation")
    ap.add_argument("--max-gap", type=float, default=0.35, help="time gap that starts a new segment (s, default 0.35)")
    ap.add_argument("--min-speed", type=float, default=12.0, help="speed below this counts as pause (px/s, default 12)")
    ap.add_argument("--pause-min", type=float, default=0.25, help="pause duration that starts a new segment (s, default 0.25)")
    ap.add_argument("--min-seg", type=float, default=0.12, help="drop segments shorter than this (s, default 0.12)")
    ap.add_argument("--cols", type=int, default=5, help="columns of cards (default 5)")
    ap.add_argument("--max-cards", type=int, default=48, help="refuse more segments than this (default 48)")
    ap.add_argument("--title", help="figure title")
    ap.add_argument("--json", help="write per-segment stats JSON here")
    ap.add_argument("--no-invert-y", action="store_true", help="keep image y downward (default: invert so up=-y)")
    ap.add_argument("--font", help="font file for non-ASCII title text")
    args = ap.parse_args()

    for name in ("max_gap", "min_speed", "pause_min", "min_seg"):
        v = getattr(args, name)
        if not math.isfinite(v) or v < 0:
            ap.error(f"--{name.replace('_', '-')} must be a non-negative finite number")
    if args.cols < 1:
        ap.error("--cols must be >= 1")
    if args.max_cards < 1:
        ap.error("--max-cards must be >= 1")
    if args.font and not os.path.exists(args.font):
        fail(f"error: --font file not found: {args.font}")

    np, plt = require()
    t, x, y = read_track(args.track)
    n = len(t)

    if args.segments:
        segs = []
        for a, b in parse_segments(args.segments):
            m = np.where((t >= a) & (t <= b))[0]
            if len(m) < 2:
                fail(f"error: segment {a:g}-{b:g}s has fewer than 2 points")
            segs.append((int(m[0]), int(m[-1]) + 1))
    else:
        segs = auto_segments(t, x, y, args.max_gap, args.min_speed, args.pause_min, args.min_seg)
    if len(segs) > args.max_cards:
        fail(f"error: {len(segs)} segments exceed --max-cards {args.max_cards}")
    if not segs:
        fail("error: no segments")

    stats = []
    for i, (a, b) in enumerate(segs, 1):
        xs, ys, ts = x[a:b], y[a:b], t[a:b]
        dist = float(np.hypot(np.diff(xs), np.diff(ys)).sum())
        stats.append({
            "index": i, "start": round(float(ts[0]), 3), "end": round(float(ts[-1]), 3),
            "duration": round(float(ts[-1] - ts[0]), 3), "points": int(b - a),
            "path_len": round(dist, 2),
            "net_disp": round(float(np.hypot(xs[-1] - xs[0], ys[-1] - ys[0])), 2),
            "bbox": [round(float(xs.min()), 1), round(float(ys.min()), 1),
                     round(float(xs.max()), 1), round(float(ys.max()), 1)],
        })

    cols = min(args.cols, len(segs))
    rows = math.ceil(len(segs) / cols)
    fig, axs = plt.subplots(rows, cols, figsize=(cols * 2.9, rows * 2.9 + 0.8),
                            layout="constrained", squeeze=False)
    for k in range(rows * cols):
        ax = axs[k // cols][k % cols]
        if k >= len(segs):
            ax.axis("off")
            continue
        a, b = segs[k]
        xs, ys = x[a:b], y[a:b]
        ax.set_facecolor("#f6f7fb")
        ax.plot(xs, ys, color="#1f3c88", linewidth=1.1, solid_capstyle="round")
        ax.plot(xs[0], ys[0], "o", color="#2b7fff", markersize=4)
        ax.plot(xs[-1], ys[-1], "o", color="#ff8a1f", markersize=4)
        st = stats[k]
        ax.set_title(f"{k + 1:02d}  {st['start']:.2f}-{st['end']:.2f}s", fontsize=8.5, pad=3)
        for sp in ax.spines.values():
            sp.set_visible(False)
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_aspect("equal", adjustable="datalim")
        ax.margins(0.08)
        if not args.no_invert_y:
            ax.invert_yaxis()

    title = args.title or f"{os.path.basename(args.track)} - {len(segs)} segments (start=blue, end=orange)"
    title_kw = {}
    if any(ord(c) > 0x2E7F for c in title):
        font = args.font or find_cjk_font()
        if font and os.path.exists(font):
            from matplotlib.font_manager import FontProperties
            title_kw["fontproperties"] = FontProperties(fname=font, size=15)
        else:
            sys.stderr.write("warning: no CJK font found; title glyphs may be missing (pass --font)\n")
    fig.suptitle(title, **title_kw)
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    fig.savefig(out, dpi=130)
    plt.close(fig)

    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)) or ".", exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(stats, fh, ensure_ascii=False, indent=1)

    for st in stats:
        print(f"{st['index']:02d} {st['start']:.2f}-{st['end']:.2f}s pts={st['points']} "
              f"path={st['path_len']:.1f} net={st['net_disp']:.1f}")
    print(f"segments={len(segs)} out={out}" + (f" json={os.path.abspath(args.json)}" if args.json else ""))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        sys.stderr.write(f"error: {exc}\n")
        sys.exit(1)
