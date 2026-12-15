#!/usr/bin/env python3
"""Register a short sequence to the first frame, inspect residuals and fuse stable pixels."""

import argparse
from pathlib import Path

from frame_sheet import parse_crop
from media_io import Video, protect, save_json, window, write_png


def register(reference, image, points):
    """Map the current frame to reference coordinates. Reject poorly constrained motion."""
    import cv2 as cv
    import numpy as np

    if points is None or len(points) < 8:
        return None, dict(reason="few_corners")
    flow = dict(winSize=(19, 19), maxLevel=3)
    q, ok, _ = cv.calcOpticalFlowPyrLK(reference, image, points, None, **flow)
    back, valid, _ = cv.calcOpticalFlowPyrLK(image, reference, q, None, **flow)
    good = (
        (ok.ravel() > 0)
        & (valid.ravel() > 0)
        & (np.linalg.norm((back - points).reshape(-1, 2), axis=1) < 1)
    )
    stats = dict(matches=int(good.sum()))
    if stats["matches"] < 8:
        return None, dict(stats, reason="few_matches")
    p, q = points.reshape(-1, 2)[good], q.reshape(-1, 2)[good]
    matrix, mask = cv.estimateAffinePartial2D(q, p, method=cv.RANSAC, ransacReprojThreshold=1.75)
    if matrix is None or not np.isfinite(matrix).all():
        return None, dict(stats, reason="fit_failed")
    keep = mask.ravel().astype(bool)
    stats.update(inliers=int(keep.sum()), scale=float(np.linalg.norm(matrix[:, 0])))
    h, w = reference.shape
    if stats["inliers"] < max(8, 0.6 * len(p)) or not 0.85 <= stats["scale"] <= 1.15:
        return None, dict(stats, reason="weak_fit")
    if np.any(np.ptp(p[keep], axis=0) < np.array([w, h]) * 0.15):
        return None, dict(stats, reason="localized_features")
    return matrix, stats


def recognize(engine, image):
    import numpy as np

    result, _ = engine(image)
    return [
        dict(box=np.asarray(box).tolist(), text=text, score=float(score))
        for box, text, score in (result or [])
    ]


def enhance(args):
    import cv2 as cv
    import numpy as np

    window(args.start, args.end)
    if not 1 <= args.max_frames <= 32:
        raise ValueError("--max-frames must be within 1..32")
    if args.ocr:
        from rapidocr_onnxruntime import RapidOCR
    video = Video(args.input, args.video_stream, args.crop)
    h, w = video.height, video.width
    if w * h > 3_000_000:
        raise ValueError("crop to at most 3 megapixels")
    dest = Path(args.out)
    report = dest / "report.json"
    paths = ["reference.png", "fused.png", "support.png"]
    paths += [
        f"{n:03}.{kind}.png" for n in range(args.max_frames) for kind in ("aligned", "residual", "valid")
    ]
    protect([args.input], [report] + [dest / p for p in paths])
    records = []
    for i, (_, t, image) in enumerate(video.frames(args.start, args.end, limit=args.max_frames)):
        gray = cv.cvtColor(image, cv.COLOR_BGR2GRAY)
        if i == 0:
            ref, base = image, gray
            points = cv.goodFeaturesToTrack(base, 400, 0.015, 5)
            write_png(dest / "reference.png", ref)
            total = ref.astype(np.float32)
            counts = np.ones((h, w), np.uint8)
            records.append(dict(pts_s=t, status="reference", file="reference.png"))
            continue
        matrix, stats = register(base, gray, points)
        row = dict(pts_s=t, status="rejected", **stats)
        records.append(row)
        if matrix is None:
            continue
        aligned = cv.warpAffine(image, matrix, (w, h))
        valid = cv.warpAffine(np.full_like(gray, 255), matrix, (w, h)) == 255
        row["overlap"] = float(valid.mean())
        if row["overlap"] < 0.65:
            row["reason"] = "low_overlap"
            continue
        delta = cv.absdiff(aligned, ref)
        diff = cv.cvtColor(delta, cv.COLOR_BGR2GRAY)
        before = cv.cvtColor(cv.absdiff(image, ref), cv.COLOR_BGR2GRAY)
        row.update(mae_before=float(before[valid].mean()), mae_after=float(diff[valid].mean()))
        if row["mae_after"] > min(30, row["mae_before"] * 1.1 + 1):
            row["reason"] = "high_residual"
            continue
        # Never borrow invalid borders or large local changes from another frame.
        stable = valid & (delta.max(axis=2) <= 36)
        cv.accumulate(aligned, total, mask=stable.astype(np.uint8))
        counts += stable
        diff[~valid] = 0
        row.update(status="aligned", to_reference=matrix.tolist(), stable_fraction=float(stable.mean()))
        for key, array in (
            ("aligned", aligned),
            ("valid", valid.astype(np.uint8) * 255),
            ("residual", diff),
        ):
            row[key] = f"{i:03}.{key}.png"
            write_png(dest / row[key], array)
    if not records:
        raise ValueError("no frames in window")
    total /= counts[:, :, None]
    fused = cv.convertScaleAbs(total)
    merged = bool(counts.max() > 1)
    write_png(dest / "support.png", counts)
    if merged:
        write_png(dest / "fused.png", fused)
    data = dict(
        source_id=video.source.id,
        video_stream=video.stream["index"],
        crop=video.crop,
        frames=records,
        fused="fused.png" if merged else None,
        support="support.png",
    )
    if args.ocr:
        engine = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)
        data["ocr"] = dict(reference=recognize(engine, ref))
        if merged:
            data["ocr"]["fused"] = recognize(engine, fused)
    save_json(report, data)
    print(f"frames={len(records)} aligned={sum(r['status'] == 'aligned' for r in records)} report={report}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input")
    ap.add_argument("--start", type=float, default=0)
    ap.add_argument("--end", type=float)
    ap.add_argument("--video-stream", type=int)
    ap.add_argument("--crop", type=parse_crop)
    ap.add_argument("--max-frames", type=int, default=9)
    ap.add_argument("--ocr", action="store_true")
    ap.add_argument("--out", required=True, help="directory for PNGs and report.json")
    args = ap.parse_args()
    try:
        import cv2 as cv
        cv.setNumThreads(1)
        enhance(args)
    except ImportError as exc:
        ap.error(f"check the environment and ocr extra ({exc})")
    except Exception as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    main()
