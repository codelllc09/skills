"""Adaptive single-target tracker for track.py auto. Coordinates are ROI-local until export."""
import csv
import json
from collections import Counter, deque
from pathlib import Path

from track import _cv, check_rect, fail, gray_of, open_cap, subpix, video_frames
from motion_trace import within_gap

cv, np = _cv()


def corners(image, center, size):
    w, h = size
    x, y = np.rint(center - size / 2).astype(int)
    box = image[y:y+h, x:x+w]
    points = cv.goodFeaturesToTrack(box, 32, 0.02, 3, blockSize=3)
    if points is None:
        return np.empty((0, 2), np.float32)
    return points.reshape(-1, 2) + np.array([x, y], np.float32)


def displacement(old, image, points):
    """Robust translation from mutually consistent, forward/backward LK tracks."""
    if len(points) < 3:
        return None, "few_corners"
    opts = dict(winSize=(15, 15), maxLevel=2)
    forward, good, _ = cv.calcOpticalFlowPyrLK(old, image, points, None, **opts)
    back, reverse, _ = cv.calcOpticalFlowPyrLK(image, old, forward, None, **opts)
    keep = (good.ravel() > 0) & (reverse.ravel() > 0)
    keep &= np.linalg.norm(back - points, axis=1) <= 1
    keep &= np.all((forward >= 0) & (forward < image.shape[::-1]), axis=1)
    delta = (forward - points)[keep]
    if len(delta) < 3:
        return None, "flow_lost"
    inliers = np.linalg.norm(delta - np.median(delta, axis=0), axis=1) < 1.5
    if inliers.sum() < max(3, 0.5 * len(points)):
        return None, "inconsistent_flow"
    return np.median(delta[inliers], axis=0), "flow"


def locate(image, template, minimum, margin, guess=None):
    """Correlate the immutable seed, rejecting non-unique maxima."""
    h, w = template.shape
    side = np.array([w, h])
    origin = np.zeros(2, int)
    search = image
    if guess is not None:
        radius = max(3, min(w, h) // 4)
        origin = np.maximum(0, np.rint(guess - side / 2).astype(int) - radius)
        end = np.rint(guess - side / 2).astype(int) + side + radius
        if np.any(np.minimum(end, image.shape[::-1]) - origin < side):
            return None, None, "outside"
        search = image[origin[1]:end[1], origin[0]:end[0]]
    response = cv.matchTemplate(search, template, cv.TM_CCOEFF_NORMED)
    _, score, _, (x, y) = cv.minMaxLoc(response)
    if score < minimum:
        return None, score, "low_score"
    offset = np.array(subpix(response, x, y))
    # Suppress this peak's neighborhood before searching for competing placements.
    dx, dy = max(1, w // 4), max(1, h // 4)
    response[max(0, y-dy):y+dy+1, max(0, x-dx):x+dx+1] = -2
    if score - float(response.max()) < margin:
        return None, score, "ambiguous"
    center = origin + [x, y] + offset + side / 2
    return center, score, "ok"


def refine(raw, weights, links):
    """Fit absolute positions and relative 1/2/4-frame motion jointly with Huber IRLS.

    The normal matrix has lower bandwidth four. Invalid frames have no links
    and are masked again after the solve. Memory use is linear in frame count.
    """
    if not links:
        return raw.copy()
    from scipy.linalg import solveh_banded
    src, dst, move = zip(*links)
    src, dst, move = np.array(src), np.array(dst), np.array(move)
    xy = np.nan_to_num(raw)
    anchor = xy.copy()
    for _ in range(4):
        err = np.linalg.norm(xy[dst] - xy[src] - move, axis=1)
        w = 1 / (np.maximum(1, err) * np.sqrt(dst - src))
        normal = np.zeros((min(5, len(raw)), len(raw)))
        normal[0] = weights
        np.add.at(normal[0], src, w)
        np.add.at(normal[0], dst, w)
        np.add.at(normal, (dst - src, src), -w)
        rhs = weights[:, None] * anchor
        np.add.at(rhs, src, -w[:, None] * move)
        np.add.at(rhs, dst, w[:, None] * move)
        xy = solveh_banded(normal, rhs, lower=True)
    xy[~np.isfinite(raw)] = np.nan
    return xy


def run(args):
    cap, width, height = open_cap(args.input, args.video_stream)
    rx, ry, rw, rh = check_rect(args.roi, width, height)
    x, y, w, h = args.target
    x, y = x - rx, y - ry
    if min(x, y) < 0 or x+w > rw or y+h > rh or min(w, h) < 6:
        fail("error: --target must be inside --roi and at least 6x6 pixels")
    size = np.array([w, h])
    radius = max(4, max(w, h) * 0.75)
    rows, links = [], []
    history = deque(maxlen=4)
    pending = None
    previous_t = None
    for frame, t, source in video_frames(cap, args.start, args.max_frames):
        image = gray_of(cv, source[ry:ry+rh, rx:rx+rw])
        i = len(rows)
        gap = i > 0 and not within_gap(t - previous_t, args.max_gap)
        previous_t = t
        if gap:
            history.clear()
            pending = None
        delta = None
        if i == 0:
            template = image[y:y+h, x:x+w].copy()
            if template.std() < 2:
                fail("error: target lacks contrast; select a region with edges or texture")
            center = np.array([x, y]) + size / 2
            score, route, reason = 1.0, "seed", "initial"
        else:
            center = None
            reason = "time_gap" if gap else "lost"
            if history:
                _, old, last, points = history[-1]
                delta, reason = displacement(old, image, points)
                if delta is not None:
                    center, score, reason = locate(image, template, args.min_score, args.margin, last + delta)
                    route = "lk"
            if center is None:
                center, score, status = locate(image, template, args.min_score, args.margin)
                route = "template"
                if center is None:
                    reason = status
                elif not history or np.linalg.norm(center - history[-1][2]) > radius:
                    history.clear()
                    if pending is not None and np.linalg.norm(center - pending) <= radius:
                        route, reason = "reacquired", "confirmed"
                    else:
                        pending, center, reason = center, None, "confirming"
            if center is None:
                route = "missing"
                history.clear()
                if reason != "confirming":
                    pending = None
        if center is not None:
            pending = None
            for j, old, past, features in history:
                lag = i - j
                if lag not in (1, 2, 4):
                    continue
                shift = delta if lag == 1 else displacement(old, image, features)[0]
                if shift is not None and np.linalg.norm(center - past - shift) <= 3:
                    links.append((j, i, shift))
            history.append((i, image, center, corners(image, center, size)))
        rows.append((frame, t, center, score, route, reason, gap))
    if not rows:
        fail("error: no frames in the requested range")
    raw = np.array([r[2] if r[2] is not None else [np.nan, np.nan] for r in rows])
    weights = np.array([max(0.1, (r[3] or 0)**2) for r in rows])
    xy = refine(raw, weights, links)
    xy = np.clip(xy, size / 2, [rw, rh] - size / 2)
    routes = Counter(r[4] for r in rows)
    valid = len(rows) - routes["missing"]
    report = dict(frames=len(rows), valid=valid, coverage=valid / len(rows),
                  routes=routes, reasons=Counter(r[5] for r in rows), time_gaps=sum(r[6] for r in rows),
                  links_by_lag=Counter(i-j for j, i, _ in links),
                  max_adjustment_px=float(np.nanmax(np.linalg.norm(xy - raw, axis=1))),
                  target=args.target, roi=[rx, ry, rw, rh], min_score=args.min_score,
                  margin=args.margin, max_gap_s=args.max_gap)
    if valid < 2:
        report["warning"] = "seed only; no confirmed motion. Check ROI, texture, ambiguity and frame intervals."
    out = Path(args.out + ".csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["frame", "time", "x", "y", "ok", "score", "route", "reason", "raw_x", "raw_y", "time_gap"])
        for i, (frame, t, center, score, route, reason, gap) in enumerate(rows):
            writer.writerow([frame, t, *(xy[i]+[rx, ry]), int(center is not None),
                             score, route, reason, *(raw[i]+[rx, ry]), int(gap)])
    summary = json.dumps(report, allow_nan=False)
    Path(args.out + ".json").write_text(summary + "\n", encoding="utf-8")
    print(summary)
