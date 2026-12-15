#!/usr/bin/env python3
"""Fit a straight image edge or rectify a fixed plane and optional tracker CSV."""
import argparse
import csv
import json
import math
from pathlib import Path
import sys

from track import _cv, check_rect, fail, open_cap, parse_points, parse_rect, video_frames


def fit_edge(gray, start, end, radius, contrast):
    cv, np = _cv()
    length = np.linalg.norm(end - start)
    if length < 10:
        fail("error: edge needs at least 10 pixels of support")
    tang = (end - start) / length
    normal = np.array([-tang[1], tang[0]])
    # Sample a strip perpendicular to the proposed edge, avoiding its corners.
    centers = np.linspace(start, end, min(512, int(length)))[1:-1]
    offsets = np.arange(-radius-1, radius+2)
    grid = centers[:, None] + offsets[None, :, None] * normal
    inside = ((grid >= 0) & (grid <= np.array(gray.shape[::-1]) - 1)).all(axis=2)
    profiles = cv.remap(gray, grid.astype(np.float32), None, cv.INTER_LINEAR).astype(float)
    slopes = np.abs(profiles[:, 2:] - profiles[:, :-2])
    slopes[~(inside[:, :-2] & inside[:, 2:])] = 0
    peak = slopes.argmax(axis=1)
    idx = np.arange(len(peak))
    magnitude = slopes[idx, peak]
    # Subpixel vertex of a local parabola around the normal gradient maximum.
    prev = slopes[idx, np.maximum(0, peak-1)]
    nxt = slopes[idx, np.minimum(2*radius, peak+1)]
    offset = 0.5 * (nxt - prev) / np.maximum(1e-9, 2*magnitude - prev - nxt)
    offset[(peak == 0) | (peak == 2*radius)] = 0
    points = centers + (peak-radius+offset)[:, None]*normal
    good = magnitude >= contrast
    for _ in range(2):
        if good.sum() < max(6, 0.55 * len(points)):
            fail("error: insufficient edge support; check contrast and search radius")
        vx, vy, x, y = cv.fitLine(points[good].astype(np.float32), cv.DIST_HUBER, 0, 0.01, 0.01).ravel()
        n = np.array([-vy, vx], dtype=float)
        c = -float(n @ [x, y])
        dist = points @ n + c
        good &= np.abs(dist) < 1.5
    if good.sum() < max(6, 0.55 * len(points)) or np.ptp(centers[good] @ tang) < length * 0.6:
        fail("error: inconsistent or localized edge support")
    ends = np.array([start, end])
    shift = ends @ n + c
    if np.max(np.abs(shift)) > radius + 1:
        fail("error: fitted edge falls outside search strip")
    return np.r_[n, c], ends - shift[:, None]*n, {
        "inliers": int(good.sum()), "samples": len(points),
        "rmse_px": float(np.sqrt(np.mean(dist[good]**2))),
    }


def check_quad(quad):
    _, np = _cv()
    sides = np.roll(quad, -1, axis=0) - quad
    length = np.linalg.norm(sides, axis=1)
    if min(length) < 2:
        fail("error: quadrilateral sides must be at least 2 pixels")
    unit = sides / length[:, None]
    turn = unit[:, 0]*np.roll(unit[:, 1], -1) - unit[:, 1]*np.roll(unit[:, 0], -1)
    if np.min(turn) < 0.02:
        fail("error: need a convex, nondegenerate clockwise quad (TL,TR,BR,BL)")


def plane_transform(quad, size):
    """Fit in float64. Set the origin at a corner, where the denominator is nonzero."""
    _, np = _cv()
    a, b = quad[0]
    target = np.array([[0, 0], [1, 0], [1, 1], [0, 1]]) * (size-1)
    equations = []
    for (x, y), (u, v) in zip(quad - quad[0], target):
        equations.append([x, y, 1, 0, 0, 0, -u*x, -u*y])
        equations.append([0, 0, 0, x, y, 1, -v*x, -v*y])
    coefficients = np.linalg.solve(equations, target.ravel())
    return np.r_[coefficients, 1].reshape(3, 3) @ np.array([[1,0,-a],[0,1,-b],[0,0,1]])


def map_track(path, out, matrix, size):
    """Only transform observations within the calibrated plane. Derived speeds are stale."""
    _, np = _cv()
    if Path(path).resolve() == out.resolve():
        fail("error: --out would overwrite the input CSV")
    with open(path, encoding="utf-8-sig", newline="") as src:
        rows = csv.DictReader(src)
        fields = rows.fieldnames or []
        if not {"frame", "time", "x", "y"} <= set(fields):
            fail("error: --track requires frame,time,x,y in source pixels")
        keys = ["frame", "time"] + (["point"] if "point" in fields else [])
        count = valid = 0
        with out.open("w", encoding="utf-8", newline="") as dest:
            writer = csv.writer(dest)
            writer.writerow(keys + ["x", "y", "ok"])
            for row in rows:
                count += 1
                xy = np.array([np.nan, np.nan])
                if all(float(row.get(k, 1)) > 0.5 for k in ("ok", "vis")):
                    p = np.array([float(row["x"]), float(row["y"]), 1.0])
                    if np.isfinite(p).all():
                        q = matrix @ p
                        if abs(q[2]) > 1e-10:
                            point = q[:2] / q[2]
                            if np.all((point >= -1e-5) & (point <= size-1+1e-5)):
                                xy = np.clip(point, 0, size-1)
                ok = int(np.isfinite(xy).all())
                valid += ok
                writer.writerow([*(row[k] for k in keys), *xy, ok])
    return {"rows": count, "valid": valid}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", help="image or video")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--line", type=parse_points, help="x,y;x,y near one straight edge")
    mode.add_argument("--quad", type=parse_points, help="four x,y pairs separated by ; in TL,TR,BR,BL order")
    ap.add_argument("--video-stream", type=int, help="global stream index from media_probe")
    ap.add_argument("--time", type=float, default=0, help="first frame at or after this time in seconds")
    ap.add_argument("--roi", type=parse_rect, help="only analyze this x,y,w,h crop")
    ap.add_argument("--edge-radius", type=int, help="search +/- pixels (line: 5, quad: 0 uses supplied corners)")
    ap.add_argument("--contrast", type=float, default=15, help="minimum gray-level difference across two pixels")
    ap.add_argument("--size", help="rectified width,height (required for --quad)")
    ap.add_argument("--track", help="optional source-pixel tracker CSV for a static plane")
    ap.add_argument("--out", required=True, help="prefix for .json, rectified .png, optional .csv")
    args = ap.parse_args()
    cv, np = _cv()
    points = np.array(args.line or args.quad)
    radius = args.edge_radius if args.edge_radius is not None else (5 if args.line else 0)
    if not 0 <= radius <= 100 or not 0 < args.contrast <= 255:
        ap.error("require --edge-radius in 0..100 and --contrast in (0,255]")
    if not math.isfinite(args.time) or args.time < 0:
        ap.error("invalid --time")
    if args.line:
        if len(points) != 2 or not radius or args.size or args.track:
            ap.error("--line requires two points, a positive search radius and no --size/--track")
    else:
        if len(points) != 4 or not args.size:
            ap.error("--quad requires four points and --size W,H")
        size = np.array([int(v) for v in args.size.split(",")])
        if len(size) != 2 or min(size) < 2 or max(size) > 16384 or math.prod(size) > 16000000:
            ap.error("invalid size: 2..16384 per dimension, at most 16 MP")
    prefix = args.out
    outputs = [Path(prefix + ext) for ext in ([".json"] if args.line else [".json", ".png"])]
    if args.track:
        outputs.append(Path(prefix + ".csv"))
    if any(dst.resolve() == Path(src).resolve() for dst in outputs for src in (args.input, args.track) if src):
        ap.error("--out would overwrite input")
    cap, width, height = open_cap(args.input, args.video_stream)
    x, y, w, h = check_rect(args.roi, width, height)
    origin = np.array([x, y])
    local = points - origin
    if not np.all((local >= 0) & (local <= [w-1, h-1])):
        ap.error("coordinates must be finite and inside the allowed ROI")
    reference = next(video_frames(cap, args.time, 1), None)
    if reference is None:
        fail("error: no frame at requested time")
    frame, t, source = reference
    crop = source[y:y+h, x:x+w].copy()
    gray = cv.cvtColor(crop, cv.COLOR_BGR2GRAY)
    report = dict(frame=frame, time=t, roi=[x,y,w,h], edge_radius=radius, edges=[])
    if args.quad:
        check_quad(local)
    if radius:
        lines = []
        for i in range(1 if args.line else 4):
            line, ends, stats = fit_edge(gray, local[i], local[(i+1) % len(local)], radius, args.contrast)
            lines.append(line)
            report["edges"].append(dict(stats, endpoints=(ends + origin).tolist()))
        if args.quad:
            for i in range(4):
                corner = np.cross(lines[i-1], lines[i])
                if abs(corner[2]) < 1e-6:
                    fail("error: fitted edges parallel")
                local[i] = corner[:2] / corner[2]
            if not np.all((local >= 0) & (local <= [w-1,h-1])):
                fail("error: fitted corners outside ROI")
            check_quad(local)
    Path(prefix).parent.mkdir(parents=True, exist_ok=True)
    if args.quad:
        hom = plane_transform(local, size)
        matrix = hom @ np.array([[1,0,-x],[0,1,-y],[0,0,1]])
        report.update(quad=(local+origin).tolist(), size=size.tolist(),
                      source_to_plane=matrix.tolist(), plane_to_source=np.linalg.inv(matrix).tolist())
        if args.track:
            report["track"] = map_track(args.track, Path(prefix + ".csv"), matrix, size)
        image = cv.warpPerspective(crop, hom, tuple(map(int, size)))
        if not cv.imwrite(prefix + ".png", image):
            fail("error: cannot write rectified image")
    summary = json.dumps(report, allow_nan=False)
    Path(prefix + ".json").write_text(summary + "\n", encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"error: {exc}")
