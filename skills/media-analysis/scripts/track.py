#!/usr/bin/env python3
"""Track motion using adaptive tracking, template matching, phase, LK or DIS."""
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


def _cv():
    try:
        import cv2
        import numpy as np
    except Exception as exc:
        fail(f"error: track.py needs OpenCV and NumPy ({exc}); run with the venv python that has them")
    cv2.setNumThreads(1)
    return cv2, np


def _ints(value, n, what, positive_last=False):
    parts = value.split(",")
    if len(parts) != n:
        raise argparse.ArgumentTypeError(f"{what} needs {n} comma-separated integers")
    try:
        out = tuple(int(p) for p in parts)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{what} needs {n} comma-separated integers")
    if any(v < 0 for v in out):
        raise argparse.ArgumentTypeError(f"{what} must be non-negative")
    if positive_last and (out[-2] <= 0 or out[-1] <= 0):
        raise argparse.ArgumentTypeError(f"{what} needs positive width and height")
    return out


def parse_rect(value):
    return _ints(value, 4, "rect", positive_last=True)


def parse_template(value):
    parts = value.split(",")
    if len(parts) != 5:
        raise argparse.ArgumentTypeError("template must be t,x,y,w,h")
    try:
        t = float(parts[0])
        x, y, w, h = (int(p) for p in parts[1:])
    except ValueError:
        raise argparse.ArgumentTypeError("template must be t,x,y,w,h with numeric values")
    if x < 0 or y < 0 or w <= 0 or h <= 0 or t < 0 or not math.isfinite(t):
        raise argparse.ArgumentTypeError("template needs t>=0, x,y>=0, w,h>0")
    return t, x, y, w, h


def parse_rot(value):
    parts = value.split(",")
    if len(parts) != 3:
        raise argparse.ArgumentTypeError("rotate must be A0,A1,STEP in degrees")
    try:
        a0, a1, step = (float(p) for p in parts)
    except ValueError:
        raise argparse.ArgumentTypeError("rotate must be A0,A1,STEP in degrees")
    if not (math.isfinite(a0) and math.isfinite(a1) and math.isfinite(step)) or step <= 0 or a1 < a0:
        raise argparse.ArgumentTypeError("rotate needs finite A0<=A1 and STEP>0")
    angles = []
    n = 0
    a = a0
    while a <= a1 + 1e-9:
        angles.append(round(a, 6))
        a = a0 + (n + 1) * step
        n += 1
        if n > 720:
            raise argparse.ArgumentTypeError("rotate yields more than 721 angles")
    return angles


def parse_points(value):
    pts = []
    for chunk in value.split(";"):
        if not chunk.strip():
            continue
        parts = chunk.split(",")
        if len(parts) != 2:
            raise argparse.ArgumentTypeError("points must be x,y;x,y;...")
        try:
            x, y = float(parts[0]), float(parts[1])
        except ValueError:
            raise argparse.ArgumentTypeError("points must be x,y;x,y;...")
        pts.append((x, y))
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
    xs = []
    x = x0
    while x <= x1 + 1e-9:
        xs.append(x)
        x += step
        if len(xs) > 400:
            raise argparse.ArgumentTypeError("grid has too many points (>400)")
    ys = []
    y = y0
    while y <= y1 + 1e-9:
        ys.append(y)
        y += step
        if len(ys) > 400:
            raise argparse.ArgumentTypeError("grid has too many points (>400)")
    pts = [(x, y) for y in ys for x in xs]
    if len(pts) > 400:
        raise argparse.ArgumentTypeError("grid has too many points (>400)")
    return pts


def open_cap(path):
    cv2, np = _cv()
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        fail(f"error: cannot open video {path}")
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    return cap, w, h


def video_frames(cap, start, limit):
    """Use decoder presentation times, including on variable-rate material."""
    cv2, _ = _cv()
    previous = -math.inf
    index = 0
    count = 0
    while (limit is None or count < limit) and cap.grab():
        t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
        if not math.isfinite(t) or t <= previous:
            fail(f"error: missing or non-increasing video timestamp at frame {index}; check PTS with ffprobe")
        previous = t
        if t >= start - 1e-6:
            ok, frame = cap.retrieve()
            if not ok:
                fail(f"error: cannot decode frame {index}")
            yield index, t, frame
            count += 1
        index += 1


def check_rect(rect, W, H, allow_default=True):
    if rect is None:
        return (0, 0, W, H)
    x, y, w, h = rect
    if x + w > W or y + h > H:
        fail(f"error: rect {x},{y},{w},{h} exceeds frame {W}x{H}")
    return rect


def gray_of(cv2, frame):
    return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)


def subpix(res, x, y):
    h, w = res.shape[:2]
    dx = dy = 0.0
    if 0 < x < w - 1:
        a, b, c = float(res[y, x - 1]), float(res[y, x]), float(res[y, x + 1])
        den = a - 2 * b + c
        if abs(den) > 1e-12:
            dx = max(-1.0, min(1.0, 0.5 * (a - c) / den))
    if 0 < y < h - 1:
        a, b, c = float(res[y - 1, x]), float(res[y, x]), float(res[y + 1, x])
        den = a - 2 * b + c
        if abs(den) > 1e-12:
            dy = max(-1.0, min(1.0, 0.5 * (a - c) / den))
    return dx, dy


def ensure_parent(path):
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)


def save_plot(path, t, series, labels, invert_y=(), title=None):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception as exc:
        fail(f"error: matplotlib missing ({exc}); cannot draw {path}")
    ylabels = list(labels)
    n = len(series)
    fig, axs = plt.subplots(n, 1, figsize=(13, max(2.6, 2.2 * n)), sharex=True, layout="constrained")
    if n == 1:
        axs = [axs]
    for i, ax in enumerate(axs):
        ax.plot(t, series[i], linewidth=0.8, marker=".", markersize=2)
        ax.set_ylabel(ylabels[i])
        ax.grid(alpha=0.3)
        if i in invert_y:
            ax.invert_yaxis()
    axs[-1].set_xlabel("time (s)")
    if title:
        axs[0].set_title(title)
    fig.savefig(os.path.abspath(path), dpi=110)
    plt.close(fig)


def write_outputs(prefix, header, rows, t, series, ylabels, invert_y=(), title=None):
    cv2, np = _cv()
    arr = np.array(rows, dtype=float)
    npy_path = prefix + ".npy"
    csv_path = prefix + ".csv"
    png_path = prefix + ".png"
    ensure_parent(npy_path)
    np.save(npy_path, arr)
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for r in rows:
            w.writerow([f"{v:.12g}" if not isinstance(v, (int, np.integer)) else int(v) for v in r])
    save_plot(png_path, t, series, ylabels, invert_y=invert_y, title=title)
    return npy_path, csv_path, png_path


def cmd_template(args):
    cv2, np = _cv()
    cap, W, H = open_cap(args.input)
    t_ref, tx, ty, tw, th = args.template
    if tx + tw > W or ty + th > H:
        fail(f"error: template rect {tx},{ty},{tw},{th} exceeds frame {W}x{H}")
    rx, ry, rw, rh = check_rect(args.roi, W, H)
    if tx < rx or ty < ry or tx + tw > rx + rw or ty + th > ry + rh:
        fail("error: template must be inside --roi")
    reference = next(video_frames(cap, t_ref, 1), None)
    cap.release()
    if reference is None:
        fail(f"error: no frame at template time {t_ref:g}s")
    ref_index, ref_time, ref = reference
    tmpl = gray_of(cv2, ref[ty:ty + th, tx:tx + tw])
    if np.ptp(tmpl) == 0:
        fail("error: constant template has no texture; choose a distinctive patch")
    print(f"template_frame={ref_index} template_time={ref_time:.9f}")
    angles = args.rotate if args.rotate else [None]
    variants = []
    for ang in angles:
        if ang is None:
            variants.append((float("nan"), tmpl))
        else:
            M = cv2.getRotationMatrix2D((tw / 2.0, th / 2.0), ang, 1.0)
            rt = cv2.warpAffine(tmpl, M, (tw, th), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            variants.append((ang, rt))
    cap, _, _ = open_cap(args.input)
    rows = []
    times = []
    for i, tt, frame in video_frames(cap, args.start, args.max_frames):
        roi = gray_of(cv2, frame[ry:ry + rh, rx:rx + rw])
        best = None
        for ang, rt in variants:
            res = cv2.matchTemplate(roi, rt, cv2.TM_CCOEFF_NORMED)
            _, mx, _, loc = cv2.minMaxLoc(res)
            if best is None or mx > best[0]:
                best = (float(mx), ang, loc[0], loc[1], res)
        mx, ang, lx, ly, res = best
        dx, dy = subpix(res, lx, ly)
        cx = rx + lx + tw / 2.0 + dx
        cy = ry + ly + th / 2.0 + dy
        rows.append((i, tt, cx, cy, mx, ang))
        times.append(tt)
    cap.release()
    if not rows:
        fail("error: no frames read")
    arr = np.array(rows)
    series = [arr[:, 2], arr[:, 3], arr[:, 4]]
    ylabels = ["x (px)", "y (px)", "score"]
    invert = (1,)
    if args.rotate:
        series.append(arr[:, 5])
        ylabels.append("angle (deg)")
        invert = (1,)
    title = f"template track: {os.path.basename(args.input)}"
    npy, csvp, png = write_outputs(args.out, ["frame", "time", "x", "y", "score", "angle"],
                                   rows, times, series, ylabels, invert_y=invert, title=title)
    print(f"frames={len(rows)} x={arr[:, 2].min():.1f}..{arr[:, 2].max():.1f} "
          f"y={arr[:, 3].min():.1f}..{arr[:, 3].max():.1f} npy={npy} csv={csvp} png={png}")
    return 0


def cmd_phase(args):
    cv2, np = _cv()
    cap, W, H = open_cap(args.input)
    rx, ry, rw, rh = check_rect(args.roi, W, H)
    method = args.method
    if method == "auto":
        try:
            import skimage  # noqa: F401
            method = "skimage"
        except Exception:
            method = "cv2"
    pcc = None
    if method == "skimage":
        try:
            from skimage.registration import phase_cross_correlation
        except Exception as exc:
            fail(f"error: --method skimage needs scikit-image ({exc}); use a venv with scikit-image or --method cv2")
        pcc = phase_cross_correlation
        win = np.outer(np.hanning(rh), np.hanning(rw)).astype(np.float32)
    else:
        win = cv2.createHanningWindow((rw, rh), cv2.CV_32F)
    ref = None
    rows = []
    times = []
    for i, tt, frame in video_frames(cap, args.start, args.max_frames):
        roi = gray_of(cv2, frame[ry:ry + rh, rx:rx + rw]).astype(np.float32)
        if ref is None:
            ref = roi.copy()
            dx = dy = 0.0
            response = 1.0
        elif method == "skimage":
            shift, _, _ = pcc(ref * win, roi * win, upsample_factor=args.upsample, normalization="phase")
            dx = -float(shift[1])
            dy = -float(shift[0])
            response = float("nan")
        else:
            # OpenCV can multiply inputs by the window in place.
            (dx, dy), response = cv2.phaseCorrelate(ref.copy(), roi, win)
        rows.append((i, tt, rx + rw / 2.0 + dx, ry + rh / 2.0 + dy, float(response)))
        times.append(tt)
    cap.release()
    if not rows:
        fail("error: no frames read")
    arr = np.array(rows)
    title = f"phase correlation ({method}) vs first frame: {os.path.basename(args.input)}"
    npy, csvp, png = write_outputs(args.out, ["frame", "time", "x", "y", "response"],
                                   rows, times, [arr[:, 2], arr[:, 3], arr[:, 4]],
                                   ["x (px)", "y (px)", "response"], invert_y=(1,), title=title)
    print(f"method={method} frames={len(rows)} x={arr[:, 2].min():.1f}..{arr[:, 2].max():.1f} "
          f"y={arr[:, 3].min():.1f}..{arr[:, 3].max():.1f} npy={npy} csv={csvp} png={png}")
    return 0


def cmd_lk(args):
    cv2, np = _cv()
    pts0 = args.points if args.points else args.grid
    cap, W, H = open_cap(args.input)
    rx, ry, rw, rh = check_rect(args.roi, W, H)
    pts = []
    for x, y in pts0:
        if not (rx <= x < rx + rw and ry <= y < ry + rh):
            fail(f"error: point {x:g},{y:g} is outside --roi {rx},{ry},{rw},{rh}")
        pts.append((x, y))
    K = len(pts)
    pts_cur = np.array([[x - rx, y - ry] for x, y in pts], dtype=np.float32).reshape(-1, 1, 2)
    alive = np.ones(K, dtype=bool)
    prev = None
    frames = []
    ok_frames = 0
    lk = dict(winSize=(21, 21), maxLevel=3,
              criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01))
    for i, tt, frame in video_frames(cap, args.start, args.max_frames):
        gray = gray_of(cv2, frame[ry:ry + rh, rx:rx + rw])
        cur = pts_cur.reshape(-1, 2)
        if prev is not None:
            nxt, st, _ = cv2.calcOpticalFlowPyrLK(prev, gray, pts_cur, None, **lk)
            back, st2, _ = cv2.calcOpticalFlowPyrLK(gray, prev, nxt, None, **lk)
            fb = np.linalg.norm(back.reshape(-1, 2) - cur, axis=1)
            good = (st.reshape(-1) > 0) & (st2.reshape(-1) > 0) & (fb < args.fb_max) & np.isfinite(fb)
            x1, y1 = nxt.reshape(-1, 2).T
            # A stale location cannot serve as a new observation of the same point.
            alive &= good & (x1 >= 0) & (x1 < rw) & (y1 >= 0) & (y1 < rh)
            good = alive
            new = np.where(good[:, None], nxt.reshape(-1, 2), cur)
            pts_cur = new.reshape(-1, 1, 2).astype(np.float32)
        else:
            new = cur
            good = np.ones(K, dtype=bool)
        ok_frames += int(good.any())
        frames.append((i, tt, new + np.array([rx, ry], dtype=np.float32), good.astype(float)))
        prev = gray
    cap.release()
    if not frames:
        fail("error: no frames read")
    # np array (N, K, 5): frame, time, x, y, ok
    out = np.zeros((len(frames), K, 5), dtype=np.float32)
    for fi, (idx, tt, xy, gd) in enumerate(frames):
        out[fi, :, 0] = idx
        out[fi, :, 1] = tt
        out[fi, :, 2:4] = xy
        out[fi, :, 4] = gd
    prefix = args.out
    ensure_parent(prefix + ".npy")
    np.save(prefix + ".npy", out)
    csv_path = prefix + ".csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["frame", "time", "point", "x", "y", "ok"])
        for fi, (idx, tt, xy, gd) in enumerate(frames):
            for k in range(K):
                w.writerow([idx, f"{tt:.12g}", k, f"{xy[k, 0]:.6g}", f"{xy[k, 1]:.6g}", int(gd[k])])
    # median displacement of valid points only, relative to frame 0 (full-frame coords)
    p0 = frames[0][2].astype(float)
    dxs, dys = [], []
    for fi, (idx, tt, xy, gd) in enumerate(frames):
        xy = xy.astype(float)
        sel = gd.astype(bool)
        if sel.any():
            dxs.append(float(np.median(xy[sel, 0] - p0[sel, 0])))
            dys.append(float(np.median(xy[sel, 1] - p0[sel, 1])))
        else:
            dxs.append(float("nan"))
            dys.append(float("nan"))
    times = [f[1] for f in frames]
    png_path = prefix + ".png"
    save_plot(png_path, times, [dxs, dys], ["median dx (px)", "median dy (px)"],
              invert_y=(), title=f"LK feature track: {os.path.basename(args.input)}")
    print(f"frames={len(frames)} points={K} valid_frames={ok_frames} "
          f"npy={prefix}.npy csv={csv_path} png={png_path}")
    return 0


def cmd_flow(args):
    """Advect points through dense DIS optical flow (no template needed; good for textured motion)."""
    cv2, np = _cv()
    pts0 = args.points if args.points else args.grid
    cap, W, H = open_cap(args.input)
    rx, ry, rw, rh = check_rect(args.roi, W, H)
    pts = []
    for x, y in pts0:
        if not (rx <= x < rx + rw and ry <= y < ry + rh):
            fail(f"error: point {x:g},{y:g} is outside --roi {rx},{ry},{rw},{rh}")
        pts.append([float(x), float(y)])
    K = len(pts)
    presets = {
        "ultrafast": cv2.DISOPTICAL_FLOW_PRESET_ULTRAFAST,
        "fast": cv2.DISOPTICAL_FLOW_PRESET_FAST,
        "medium": cv2.DISOPTICAL_FLOW_PRESET_MEDIUM,
    }
    dis = cv2.DISOpticalFlow_create(presets[args.preset])
    dis.setUseSpatialPropagation(True)
    prev = None
    frames = []
    ok_frames = 0
    for i, tt, frame in video_frames(cap, args.start, args.max_frames):
        gray = gray_of(cv2, frame[ry:ry + rh, rx:rx + rw])
        if prev is None:
            good = np.ones(K, dtype=bool)
            cur = np.array([[x - rx, y - ry] for x, y in pts], dtype=np.float32)
        else:
            flow = dis.calc(prev, gray, None)
            cur = np.array(cur, dtype=np.float32)
            previous_good = good
            good = np.zeros(K, dtype=bool)
            nxt = cur.copy()
            for k in np.flatnonzero(previous_good):
                x, y = float(cur[k, 0]), float(cur[k, 1])
                ix, iy = int(round(x)), int(round(y))
                if ix < 0 or iy < 0 or ix >= rw or iy >= rh:
                    continue
                v = np.median(flow[max(0, iy - 1):iy + 2, max(0, ix - 1):ix + 2].reshape(-1, 2), axis=0)
                nx, ny = x + float(v[0]), y + float(v[1])
                if 0 <= nx < rw and 0 <= ny < rh and np.isfinite(nx) and np.isfinite(ny):
                    nxt[k] = (nx, ny)
                    good[k] = True
            cur = nxt
        ok_frames += int(good.any())
        frames.append((i, tt, cur + np.array([rx, ry], dtype=np.float32), good.astype(float)))
        prev = gray
    cap.release()
    if not frames:
        fail("error: no frames read")
    out = np.zeros((len(frames), K, 5), dtype=np.float32)
    for fi, (idx, tt, xy, gd) in enumerate(frames):
        out[fi, :, 0] = idx
        out[fi, :, 1] = tt
        out[fi, :, 2:4] = xy
        out[fi, :, 4] = gd
    prefix = args.out
    ensure_parent(prefix + ".npy")
    np.save(prefix + ".npy", out)
    csv_path = prefix + ".csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["frame", "time", "point", "x", "y", "ok"])
        for fi, (idx, tt, xy, gd) in enumerate(frames):
            for k in range(K):
                w.writerow([idx, f"{tt:.12g}", k, f"{xy[k, 0]:.6g}", f"{xy[k, 1]:.6g}", int(gd[k])])
    p0 = frames[0][2].astype(float)
    dxs, dys = [], []
    for fi, (idx, tt, xy, gd) in enumerate(frames):
        xy = xy.astype(float)
        sel = gd.astype(bool)
        if sel.any():
            dxs.append(float(np.median(xy[sel, 0] - p0[sel, 0])))
            dys.append(float(np.median(xy[sel, 1] - p0[sel, 1])))
        else:
            dxs.append(float("nan"))
            dys.append(float("nan"))
    times = [f[1] for f in frames]
    png_path = prefix + ".png"
    save_plot(png_path, times, [dxs, dys], ["median dx (px)", "median dy (px)"],
              invert_y=(), title=f"DIS flow track ({args.preset}): {os.path.basename(args.input)}")
    print(f"frames={len(frames)} points={K} valid_frames={ok_frames} preset={args.preset} "
          f"npy={prefix}.npy csv={csv_path} png={png_path}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    auto = sub.add_parser("auto", help="adaptive LK/template tracking with reacquisition and joint refinement")
    auto.add_argument("input")
    auto.add_argument("--target", required=True, type=parse_rect, help="target x,y,w,h in first processed frame")
    auto.add_argument("--roi", type=parse_rect, help="allowed region x,y,w,h (default whole frame)")
    auto.add_argument("--min-score", type=float, default=0.7, help="minimum template correlation (default 0.7)")
    auto.add_argument("--margin", type=float, default=0.06, help="minimum lead over a competing peak (default 0.06)")
    auto.add_argument("--max-gap", type=float, default=0.35, help="reset tracking across larger time gaps (seconds)")
    auto.add_argument("--max-frames", type=int)
    auto.add_argument("--out", required=True, help="prefix for .csv and .json")

    t = sub.add_parser("template", help="subpixel template matching (optional rotation search)")
    t.add_argument("input")
    t.add_argument("--template", required=True, type=parse_template, help="t,x,y,w,h of the template in a source frame")
    t.add_argument("--roi", type=parse_rect, help="search region x,y,w,h (default whole frame)")
    t.add_argument("--rotate", type=parse_rot, help="search template rotation: A0,A1,STEP degrees")
    t.add_argument("--out", required=True, help="output prefix -> .npy .csv .png")
    t.add_argument("--max-frames", type=int, help="stop after N frames")
    t.set_defaults(func=cmd_template)

    p = sub.add_parser("phase", help="phase correlation vs first frame")
    p.add_argument("input")
    p.add_argument("--roi", required=True, type=parse_rect, help="tracked region x,y,w,h")
    p.add_argument("--method", choices=["cv2", "skimage", "auto"], default="cv2",
                   help="cv2 (fast, default), skimage (better subpixel with --upsample; needs scikit-image), or auto")
    p.add_argument("--upsample", type=int, default=20, help="skimage upsample_factor (default 20)")
    p.add_argument("--out", required=True, help="output prefix -> .npy .csv .png")
    p.add_argument("--max-frames", type=int, help="stop after N frames")
    p.set_defaults(func=cmd_phase)

    l = sub.add_parser("lk", help="Lucas-Kanade sparse feature tracking")
    l.add_argument("input")
    l.add_argument("--points", type=parse_points, help="x,y;x,y;... in source pixels")
    l.add_argument("--grid", type=parse_grid, help="x0,y0,x1,y1,step in source pixels")
    l.add_argument("--roi", type=parse_rect, help="crop x,y,w,h for speed (default whole frame)")
    l.add_argument("--fb-max", type=float, default=1.0, help="forward-backward error limit px (default 1.0)")
    l.add_argument("--out", required=True, help="output prefix -> .npy .csv .png")
    l.add_argument("--max-frames", type=int, help="stop after N frames")
    l.set_defaults(func=cmd_lk)

    fl = sub.add_parser("flow", help="DIS dense optical flow: advect points frame to frame (no template needed)")
    fl.add_argument("input")
    fl.add_argument("--points", type=parse_points, help="x,y;x,y;... in source pixels")
    fl.add_argument("--grid", type=parse_grid, help="x0,y0,x1,y1,step in source pixels")
    fl.add_argument("--roi", type=parse_rect, help="crop x,y,w,h (default whole frame)")
    fl.add_argument("--preset", choices=["ultrafast", "fast", "medium"], default="fast", help="DIS preset (default fast)")
    fl.add_argument("--out", required=True, help="output prefix -> .npy .csv .png")
    fl.add_argument("--max-frames", type=int, help="stop after N frames")
    fl.set_defaults(func=cmd_flow)

    for parser in (auto, t, p, l, fl):
        parser.add_argument("--start", type=float, default=0, help="first time in seconds, keep original frame numbers and times")
    args = ap.parse_args()
    if not math.isfinite(args.start) or args.start < 0:
        ap.error("--start must be finite and non-negative")
    if args.cmd in ("lk", "flow") and (args.points is None) == (args.grid is None):
        ap.error("give exactly one of --points or --grid")
    if args.max_frames is not None and args.max_frames < 1:
        ap.error("--max-frames must be >= 1")
    if args.cmd == "auto":
        if not (0 < args.min_score <= 1 and 0 <= args.margin <= 1):
            ap.error("--min-score must be in (0,1] and --margin in [0,1]")
        if not math.isfinite(args.max_gap) or args.max_gap <= 0:
            ap.error("--max-gap must be positive and finite")
        from adaptive import run
        return run(args)
    if args.cmd == "lk" and (not math.isfinite(args.fb_max) or args.fb_max <= 0):
        ap.error("--fb-max must be a positive finite number")
    if args.cmd == "phase" and not (1 <= args.upsample <= 100):
        ap.error("--upsample must be in 1..100")
    return args.func(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        sys.stderr.write(f"error: {exc}\n")
        sys.exit(1)
