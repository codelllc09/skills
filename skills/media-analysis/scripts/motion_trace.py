#!/usr/bin/env python3
"""Turn tracker CSV into one quality-masked 2D trace, with optional axis calibration."""
import argparse
import csv
import json
import math
from pathlib import Path
import sys


def within_gap(interval, limit):
    """Allow sub-nanosecond rounding when subtracting two timestamps (scalar or array)."""
    return interval <= limit + 1e-9


def observations(path, ids, min_score):
    """Preserve missing observations as breaks, never carry coordinates forward."""
    frames = {}
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = csv.DictReader(fh)
        fields = set(rows.fieldnames or [])
        if not {"frame", "time", "x", "y"} <= fields:
            raise ValueError("expected tracker CSV with frame,time,x,y")
        if ("point" in fields) != bool(ids):
            raise ValueError("use --point or --axis only for multi-point CSV, required for those tables")
        score = "score" if "score" in fields else "response"
        if min_score is not None and score not in fields:
            raise ValueError("--min-score requires score or response")
        for row in rows:
            frame, time = int(row["frame"]), float(row["time"])
            if not math.isfinite(time):
                raise ValueError(f"nonfinite time at frame {frame}")
            timestamp, points = frames.setdefault(frame, (time, {}))
            if timestamp != time:
                raise ValueError(f"inconsistent time at frame {frame}")
            point = int(row.get("point", 0))
            if ids and point not in ids:
                continue
            if point in points:
                raise ValueError(f"duplicate observation at frame {frame}, point {point}")
            valid = all(float(row.get(k, 1)) > 0.5 for k in ("ok", "vis"))
            if min_score is not None:
                valid = valid and float(row[score]) >= min_score
            xy = float(row["x"]), float(row["y"])
            points[point] = xy if valid and all(map(math.isfinite, xy)) else None
    result = {}
    previous = -math.inf
    for frame, (t, pts) in sorted(frames.items()):
        if t <= previous:
            raise ValueError("timestamps must increase with frame number")
        previous = t
        a = pts.get(ids[0] if ids else 0)
        delta = None
        if len(ids) == 2:
            b = pts.get(ids[1])
            if a and b and a != b:
                delta = (b[0] - a[0], b[1] - a[1])
            else:
                a = None
        result[frame] = t, a, delta
    return result


def labels(path):
    truth = {}
    if path:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                frame = int(row["frame"])
                xy = float(row["x"]), float(row["y"])
                if frame in truth or not all(map(math.isfinite, xy)):
                    raise ValueError(f"duplicate or invalid label at frame {frame}")
                truth[frame] = xy
        if not truth:
            raise ValueError("empty labels, expected frame,x,y")
    return truth


def fit_ratio(samples, truth):
    # Least squares for P = A + k (B - A) in the image plane.
    numerator = denominator = 0.0
    for frame, target in truth.items():
        if frame not in samples or not samples[frame][1]:
            continue
        _, a, delta = samples[frame]
        for v, p, d in zip(target, a, delta):
            numerator += (v - p) * d
            denominator += d * d
    if denominator <= 0:
        raise ValueError("no usable calibration frames with two distinct valid points")
    return numerator / denominator


def errors(trace, truth):
    distances = [math.dist(trace[i][1], xy) for i, xy in truth.items()
                 if i in trace and trace[i][1] is not None]
    if not distances:
        raise ValueError("no valid trace points match the labelled frames")
    return {"labels": len(truth), "matched": len(distances),
            "rmse_px": math.sqrt(sum(d*d for d in distances) / len(distances)),
            "max_px": max(distances)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", help="tracker CSV (template, phase, LK, DIS or CoTracker)")
    selection = ap.add_mutually_exclusive_group()
    selection.add_argument("--point", type=int, help="point ID from the long table")
    selection.add_argument("--axis", help="two distinct point IDs A,B for P=A+k*(B-A)")
    model = ap.add_mutually_exclusive_group()
    model.add_argument("--fit", help="fit k on target positions CSV frame,x,y in source pixels")
    model.add_argument("--ratio", type=float, help="fixed k (hypothesis unless validated)")
    ap.add_argument("--check", help="measure error on separate labels CSV frame,x,y")
    ap.add_argument("--min-score", type=float, help="reject template score or phase response below this")
    ap.add_argument("--max-gap", type=float, default=0.35, help="maximum interval for speed in seconds")
    ap.add_argument("--out", required=True, help="prefix for .csv and .json")
    args = ap.parse_args()
    if (args.axis is not None) != (args.fit is not None or args.ratio is not None):
        ap.error("--axis requires --fit or --ratio, and vice versa")
    for value in (args.ratio, args.min_score, args.max_gap):
        if value is not None and not math.isfinite(value):
            ap.error("numeric options must be finite")
    if args.max_gap <= 0:
        ap.error("--max-gap must be positive")
    ids = [] if args.point is None else [args.point]
    if args.axis is not None:
        ids = [int(i) for i in args.axis.split(",")]
        if len(ids) != 2 or ids[0] == ids[1]:
            ap.error("--axis needs two distinct IDs A,B")

    samples = observations(args.input, ids, args.min_score)
    fit, check = labels(args.fit), labels(args.check)
    if fit.keys() & check.keys():
        ap.error("--fit and --check must not share frames")
    ratio = fit_ratio(samples, fit) if fit else args.ratio
    trace = {}
    for frame, (time, a, delta) in samples.items():
        xy = a if delta is None else tuple(p + ratio*d for p, d in zip(a, delta))
        trace[frame] = time, xy
    valid = sum(xy is not None for _, xy in trace.values())
    if valid < 2:
        raise ValueError(f"only {valid} valid samples, check IDs, visibility and threshold")
    report = {"model": "axis_2d" if args.axis else "observed", "point_ids": ids,
              "ratio": ratio, "min_score": args.min_score, "max_gap_s": args.max_gap,
              "frames": len(trace), "valid": valid, "invalid": len(trace) - valid,
              "fit": errors(trace, fit) if fit else None,
              "check": errors(trace, check) if check else None}
    summary = json.dumps(report, allow_nan=False)
    out = Path(args.out + ".csv")
    if any(out.resolve() == Path(src).resolve() for src in (args.input, args.fit, args.check) if src):
        ap.error("--out would overwrite input data")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["frame", "time", "x", "y", "ok", "speed_time", "speed"])
        for frame, (t, xy) in trace.items():
            prev_t, prev_xy = trace.get(frame - 1, (None, None))
            mid = speed = math.nan
            if xy and prev_xy and within_gap(t - prev_t, args.max_gap):
                mid = (t + prev_t) / 2
                speed = math.dist(xy, prev_xy) / (t - prev_t)
            writer.writerow([frame, t, *(xy or (math.nan, math.nan)), int(bool(xy)), mid, speed])
    Path(args.out + ".json").write_text(summary + "\n", encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, csv.Error) as exc:
        sys.exit(f"error: {exc}")
