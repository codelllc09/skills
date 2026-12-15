#!/usr/bin/env python3
"""Segment a 2D trajectory (by pauses/gaps or explicit time ranges) and render one card per segment."""
import argparse
import csv
import glob
import json
import math
import os
import sys

from audio_signal import audio_coverage, band_envelope, parse_band, parse_channel
from motion_trace import within_gap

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
    frames = None
    if path.lower().endswith(".npy"):
        arr = np.load(path, allow_pickle=False)
        if arr.ndim != 2 or arr.shape[1] < 3:
            fail("error: .npy track must be Nx3 (t,x,y) or NxK with frame,time,x,y,...")
        if arr.shape[1] >= 4:
            frames = arr[:, 0]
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
            fail("error: track CSV is a multi-point LK table (has a 'point' column); use motion_trace.py --point or --axis first")
        if header and all(k in header for k in ("time", "x", "y")):
            ti, xi, yi = header.index("time"), header.index("x"), header.index("y")
        elif len(rows[0]) >= 4:
            ti, xi, yi = 1, 2, 3
        else:
            ti, xi, yi = 0, 1, 2
        flags = [header.index(k) for k in ("ok", "vis") if header and k in header]
        fi = header.index("frame") if header and "frame" in header else None
        data = []
        for i, r in enumerate(rows):
            try:
                valid = all(float(r[j]) > 0.5 for j in flags)
                data.append((float(r[ti]), float(r[xi]) if valid else np.nan,
                             float(r[yi]) if valid else np.nan, float(r[fi]) if fi is not None else i))
            except (ValueError, IndexError):
                fail(f"error: invalid track row {i+1}")
        t, x, y, frames = np.array(data).T
    if frames is None:
        frames = np.arange(len(t))
    if not np.all(np.isfinite(t)) or np.any(np.diff(t) <= 0):
        fail("error: timestamps must be finite and strictly increasing")
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 2:
        fail("error: need at least 2 finite (t,x,y) points")
    adjacent = (np.diff(np.flatnonzero(ok)) == 1) & (np.diff(frames[ok]) == 1)
    return t[ok], x[ok], y[ok], adjacent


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
        if not sep or not math.isfinite(a) or not math.isfinite(b) or b <= a:
            raise SystemExit("error: --segments ranges need a<b")
        out.append((a, b))
    if not out:
        raise SystemExit("error: --segments is empty")
    return out


def auto_segments(t, x, y, linked, max_gap, min_speed, pause_min, min_seg):
    np, _ = require()
    n = len(t)
    dt = np.diff(t)
    dist = np.hypot(np.diff(x), np.diff(y))
    speed = np.where(dt > 0, dist / np.maximum(dt, 1e-9), 0.0)
    if len(dt) and not within_gap(float(np.median(dt)), max_gap):
        sys.stderr.write(
            f"warning: median sample interval {float(np.median(dt)):.3f}s exceeds --max-gap {max_gap:.3f}s; "
            "check the sampling interval before raising --max-gap\n"
        )
    bounds = {0, n}
    # 1) time gaps -> clean break
    for i in np.where(~within_gap(dt, max_gap))[0]:
        bounds.add(int(i) + 1)
    # 2) low-speed runs longer than pause_min -> break at the run center
    low = linked & (speed < min_speed)
    i = 0
    while i < len(low):
        if not low[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(low) and low[j + 1]:
            j += 1
        dur = float(t[j + 1] - t[i])
        if dur + 1e-9 >= pause_min:
            bounds.add(int((i + j + 1) // 2) + 1)
        i = j + 1
    idx = sorted(bounds)
    segs = []
    dropped = 0
    for a, b in zip(idx[:-1], idx[1:]):
        if b - a < 2:
            continue
        dur = float(t[b - 1] - t[a])
        if dur + 1e-9 < min_seg and len(idx) > 2:
            dropped += 1
            continue
        segs.append((a, b))
    if dropped:
        sys.stderr.write(f"warning: dropped {dropped} short segment(s) (< --min-seg or <2 points)\n")
    if not segs:
        fail("error: no continuous segment remains; check --max-gap or lower --min-seg")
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
    ap.add_argument("--audio", help="optional media for highlighting edges with band power above a threshold")
    ap.add_argument("--audio-stream", type=int, help="global audio stream index")
    ap.add_argument("--channel", type=parse_channel, help="mix (default) or zero-based audio channel")
    ap.add_argument("--band", type=parse_band, help="LO-HI Hz, as in audio_signal.py")
    ap.add_argument("--min-db", type=float, help="band power threshold in dB, calibrated on labelled audio")
    ap.add_argument("--lag", type=float, help="sample audio at each edge midpoint + lag (seconds)")
    ap.add_argument("--rate", type=int, default=16000, help="audio decode rate (default 16000)")
    ap.add_argument("--nperseg", type=int, default=512, help="STFT samples per window (default 512)")
    args = ap.parse_args()
    if args.audio:
        if args.band is None or args.min_db is None or args.lag is None:
            ap.error("--audio requires --band, --min-db and --lag (use 0 for synchronous)")
        if not math.isfinite(args.min_db) or not math.isfinite(args.lag):
            ap.error("--min-db and --lag must be finite")
        if args.channel is None:
            args.channel = "mix"
    elif any(v is not None for v in (args.band, args.min_db, args.lag, args.channel, args.audio_stream)):
        ap.error("audio parameters require --audio")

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

    from media_io import protect
    protect([args.track, args.audio, args.font], [args.out, args.json])
    np, plt = require()
    t, x, y, adjacent = read_track(args.track)
    linked = adjacent & within_gap(np.diff(t), args.max_gap)
    selected = linked.copy()
    if args.audio:
        from media_io import Source
        source = Source(args.audio)
        stream = source.select("audio", args.audio_stream)["index"]
        ta, db = band_envelope(source, args.rate, args.nperseg, args.band, args.channel, stream)
        mid = (t[1:] + t[:-1]) / 2 + args.lag
        power = np.interp(mid, ta, db)
        power[~audio_coverage(mid, ta)] = np.nan
        selected &= power >= args.min_db

    if args.segments:
        segs = []
        for a, b in parse_segments(args.segments):
            m = np.where((t >= a) & (t <= b))[0]
            if len(m) < 2:
                fail(f"error: segment {a:g}-{b:g}s has fewer than 2 points")
            segs.append((int(m[0]), int(m[-1]) + 1))
    else:
        segs = auto_segments(t, x, y, linked, args.max_gap, args.min_speed, args.pause_min, args.min_seg)
    if len(segs) > args.max_cards:
        fail(f"error: {len(segs)} segments exceed --max-cards {args.max_cards}")
    if not segs:
        fail("error: no segments")

    stats = []
    for i, (a, b) in enumerate(segs, 1):
        xs, ys, ts = x[a:b], y[a:b], t[a:b]
        lengths = np.hypot(np.diff(xs), np.diff(ys))
        valid = linked[a:b-1]
        keep = selected[a:b-1]
        dist = float(lengths[valid].sum())
        stats.append({
            "index": i, "start": round(float(ts[0]), 3), "end": round(float(ts[-1]), 3),
            "duration": round(float(ts[-1] - ts[0]), 3), "points": int(b - a),
            "path_len": round(dist, 2), "edges": int(valid.sum()),
            "breaks": int((~valid).sum()),
            "net_disp": round(float(np.hypot(xs[-1] - xs[0], ys[-1] - ys[0])), 2),
            "bbox": [round(float(xs.min()), 1), round(float(ys.min()), 1),
                     round(float(xs.max()), 1), round(float(ys.max()), 1)],
        })

        if args.audio:
            stats[-1]["audio"] = {
                "band_hz": list(args.band), "lag_s": args.lag, "min_db": args.min_db, "channel": args.channel, "audio_stream": stream,
                "rate": args.rate, "nperseg": args.nperseg,
                "supported_edges": int(keep.sum()),
                "unknown_edges": int((valid & ~np.isfinite(power[a:b-1])).sum()),
                "supported_path_len": round(float(lengths[keep].sum()), 2),
                "edge_db": [round(float(p), 4) if ok and np.isfinite(p) else None
                            for ok, p in zip(valid, power[a:b-1])],
            }
    if args.audio and not any(st["edges"] > st["audio"]["unknown_edges"] for st in stats):
        fail("error: audio does not overlap any valid motion intervals; check --lag and time origins")
    from matplotlib.collections import LineCollection
    cols = min(args.cols, len(segs))
    rows = math.ceil(len(segs) / cols)
    fig, axs = plt.subplots(rows, cols, figsize=(max(cols * 2.9, 4.5), rows * 2.9 + 0.8),
                            layout="constrained", squeeze=False)
    for k in range(rows * cols):
        ax = axs[k // cols][k % cols]
        if k >= len(segs):
            ax.axis("off")
            continue
        a, b = segs[k]
        xs, ys = x[a:b], y[a:b]
        ax.set_facecolor("#f6f7fb")
        xy = np.column_stack((xs, ys))
        lines = np.stack((xy[:-1], xy[1:]), axis=1)
        valid = linked[a:b-1]
        keep = selected[a:b-1]
        if args.audio:
            ax.add_collection(LineCollection(lines[valid & ~keep], colors="#afb7c6", linewidths=0.9))
        ax.add_collection(LineCollection(lines[keep], colors="#1f3c88", linewidths=1.3))
        ax.scatter(xs, ys, color="#9299a9", s=1, zorder=1)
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

    title = args.title or f"{os.path.basename(args.track)}  |  start: blue, end: orange"
    if args.audio:
        title += "\nDark line: at or above audio threshold"
    title_kw = {}
    if any(ord(c) > 0x2E7F for c in title):
        font = args.font or find_cjk_font()
        if font and os.path.exists(font):
            from matplotlib.font_manager import FontProperties
            title_kw["fontproperties"] = FontProperties(fname=font, size=15)
        else:
            sys.stderr.write("warning: no CJK font found; title glyphs may be missing (pass --font)\n")
    fig.suptitle(title, fontsize=9 if cols <= 2 else 13, **title_kw)
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    fig.savefig(out, dpi=130, bbox_inches="tight")
    plt.close(fig)

    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)) or ".", exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(stats, fh, ensure_ascii=False, indent=1)

    for st in stats:
        print(f"{st['index']:02d} {st['start']:.2f}-{st['end']:.2f}s pts={st['points']} "
              f"path={st['path_len']:.1f} net={st['net_disp']:.1f}")
    if args.audio:
        total = sum(st["edges"] for st in stats)
        supported = sum(st["audio"]["supported_edges"] for st in stats)
        unknown = sum(st["audio"]["unknown_edges"] for st in stats)
        print(f"visual_edges={total} audio_supported={supported} below={total-supported-unknown} unknown={unknown}")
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
