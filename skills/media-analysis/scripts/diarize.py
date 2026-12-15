"""Offline sliding-window speaker activity and recording-wide CAM++ clustering."""
import json
import math
from pathlib import Path
import sys

import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage

from media_io import Audio, Source, save_json, window
from speech_engine import report

RATE, FPS = 16000, 50
FRAME = RATE // FPS
WINDOW, STEP = 10 * FPS, 4 * FPS
# pyannote segmentation-3.0 powerset: silence, three local slots, three pairs.
ACTIVE = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1],
                   [1, 1, 0], [1, 0, 1], [0, 1, 1]], dtype=bool)


def fbank(samples):
    """16 kHz Kaldi log filter banks with Povey windows and mean normalization."""
    frames = np.lib.stride_tricks.sliding_window_view(samples, 400)[::160].copy()
    frames -= frames.mean(axis=1, keepdims=True)
    frames[:, 1:] -= .97 * frames[:, :-1]
    frames[:, 0] *= .03
    frames *= np.hanning(400) ** .85
    power = np.abs(np.fft.rfft(frames, n=512)) ** 2
    mel = np.log1p(np.fft.rfftfreq(512, 1 / RATE) / 700)
    bins = np.linspace(math.log1p(20 / 700), mel[-1], 82)
    filters = np.maximum(0, 1 - abs(mel[:, None] - bins[1:-1]) / (bins[1] - bins[0]))
    feat = np.log(np.maximum(power @ filters.astype(np.float32), np.finfo(np.float32).eps))
    return (feat - feat.mean(axis=0)).astype(np.float32)[None]


def session(path, threads):
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = threads
    opts.inter_op_num_threads = 1
    return ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])


def gap_frames(a, b, start):
    # Mask any 20 ms cell intersecting synthetic padding, including partial cells.
    return slice(max(0, math.floor((a - start) * FPS + 1e-7)),
                 max(0, math.ceil((b - start) * FPS - 1e-7)))


def analyze(samples, segment, embed, valid):
    # Match 20 ms cells to the nearest receptive-field center (991 samples, stride 270).
    n = math.ceil(len(samples) / FRAME)
    x = np.pad(samples, (0, WINDOW * FRAME - len(samples)))
    logits = segment.run(None, {"x": x[None, None]})[0][0]
    if logits.shape != (589, 7) or not np.isfinite(logits).all():
        raise ValueError("expected pyannote segmentation-3.0 at 16 kHz")
    idx = np.rint((np.arange(n) * FRAME + FRAME / 2 - 495) / 270).astype(int)
    active = ACTIVE[logits.argmax(1)[idx.clip(0, len(logits) - 1)]]
    active[~valid[:n]] = False
    clean = active.sum(axis=1) == 1
    profiles = []
    for slot in active.T:
        mask = clean & slot
        if mask.sum() < 20:
            profiles.append(None)
            continue
        voice = x.reshape(-1, FRAME)[:n][mask].ravel()
        vector = embed.run(None, {"x": fbank(voice)})[0][0]
        norm = np.linalg.norm(vector)
        if vector.ndim != 1 or not np.isfinite(norm) or norm <= 0:
            raise ValueError("invalid CAM++ speaker embedding")
        profiles.append((len(voice) / RATE, vector / norm))
    return active, profiles


def extract(src, index, start, end, args):
    folder = Path(args["speaker_model"])
    segment = session(folder / "segmentation.onnx", args["threads"])
    embed = session(folder / "campplus.onnx", args["threads"])
    total = math.ceil((end - start) * FPS)
    count = 1 + max(0, math.ceil((total - WINDOW) / STEP))
    windows, gaps = [], []
    # Decode in bounded groups; the same local slot can be different people in each window.
    for first in range(0, count, 20):
        last = min(count, first + 20)
        begin = start + first * STEP / FPS
        stop = min(end, start + ((last - 1) * STEP + WINDOW) / FPS)
        audio = Audio(src, index, begin, stop)
        block = audio.samples(RATE, args["channel"], allow_empty=True)
        valid = np.ones(math.ceil(len(block) / FRAME), dtype=bool)
        for a, b in audio.gaps:
            valid[gap_frames(a, b, begin)] = False
            gaps.append((a, b))
        decoded_end = begin + len(block) / RATE
        if decoded_end < stop - .002:
            gaps.append((decoded_end, stop))
        for i in range(first, last):
            offset = (i - first) * STEP * FRAME
            x = block[offset:offset + WINDOW * FRAME]
            if len(x) and x.any():
                windows.append((i * STEP, *analyze(x, segment, embed, valid[offset // FRAME:])))
        print(f"Speaker analysis {last}/{count}", file=sys.stderr, flush=True)
        if args.get("progress_file"):
            report(args["progress_file"], "diarize", last, count + 1, job=args["progress_key"])
    return windows, total, gaps


def match(vector, centers):
    scores = centers @ vector
    best = int(scores.argmax())
    margin = scores[best] - (np.partition(scores, -2)[-2] if len(scores) > 1 else 0)
    return best if scores[best] >= .18 and margin >= .04 else None


def group_centers(labels, weights, vectors, low, high):
    groups = [np.flatnonzero(labels == k) for k in np.unique(labels)]
    groups.sort(key=lambda g: -weights[g].sum())
    keep = max(low, sum(weights[g].sum() >= min(5, weights.sum() * .025) for g in groups))
    centers = np.stack([np.average(vectors[g], axis=0, weights=weights[g]) for g in groups[:min(high, keep)]])
    return centers / np.maximum(1e-8, np.linalg.norm(centers, axis=1, keepdims=True))


def centroids(windows, low, high):
    voices = [p for _, _, profiles in windows for p in profiles if p is not None]
    if not voices:
        return None
    stable = [p for p in voices if p[0] >= 1.2]
    # Count distinct clusters, not windows. A second speaker may have only short replies.
    candidates = (stable, voices) if low <= len(stable) < len(voices) else (voices,)
    for profiles in candidates:
        if len(profiles) > 1600:
            # Bound pairwise distances without locking onto a repeating speaker slot.
            indices = np.random.default_rng(0).choice(len(profiles), 1600, replace=False)
            profiles = [profiles[i] for i in sorted(indices)]
        weights = np.array([min(4, p[0]) for p in profiles])
        vectors = np.stack([p[1] for p in profiles])
        if len(vectors) == 1:
            return vectors
        tree = linkage(vectors, method="average", metric="cosine")
        labels = fcluster(tree, .65, criterion="distance")
        if len(np.unique(labels)) >= low:
            break
    if len(np.unique(labels)) < low:
        # A requested split is credible only when each new center can actually win a vote.
        split = fcluster(tree, min(low, len(vectors)), criterion="maxclust")
        proposed = group_centers(split, weights, vectors, low, high)
        supported = {match(vector, proposed) for vector in vectors}
        if all(i in supported for i in range(len(proposed))):
            return proposed
    return group_centers(labels, weights, vectors, low, high)


def timeline(windows, total, centers, start, end, gaps=()):
    """Vote on the playback clock. Leave overlap and weak matches unattributed."""
    size = 0 if centers is None else len(centers)
    # Extra columns for silence, unknown and overlapping speech.
    votes = np.zeros((total, size + 3), dtype=np.float32)
    taper = .3 + .7 * np.hanning(WINDOW)
    for pos, active, profiles in windows:
        n = min(len(active), total - pos)
        part = votes[pos:pos+n]
        weight = taper[:n]
        count = active[:n].sum(axis=1)
        part[:, size] += weight * (count == 0)
        part[:, size+2] += weight * (count > 1)
        for slot, profile in zip(active[:n].T, profiles):
            best = match(profile[1], centers) if profile is not None and size else None
            label = size + 1 if best is None else best
            part[:, label] += weight * (slot & (count == 1))
    labels = votes.argmax(axis=1)
    support = votes.sum(axis=1)
    labels[votes.max(axis=1) < support * .51] = size + 1
    labels[votes[:, size+2] > support * .4] = size + 2
    labels[support == 0] = size
    for a, b in gaps:
        labels[gap_frames(a, b, start)] = -1
    edges = np.r_[0, np.flatnonzero(np.diff(labels)) + 1, total]
    names, turns = {}, []
    barrier = 0
    for i, j in zip(edges, edges[1:]):
        label = labels[i]
        if label == -1:
            barrier = len(turns)
            continue
        if label == size or j - i < 3:
            continue
        a, b = round(start + int(i) / FPS, 9), min(end, round(start + int(j) / FPS, 9))
        name = names.setdefault(label, chr(65 + len(names))) if label < size else None
        overlap = bool(label == size + 2)
        if (len(turns) > barrier and turns[-1]["speaker"] == name and turns[-1]["overlap"] == overlap
                and a - turns[-1]["end_s"] <= .12):
            turns[-1]["end_s"] = b
        else:
            turns.append(dict(start_s=a, end_s=b, speaker=name, overlap=overlap))
    return turns


def diarize(args):
    src = Source(args["path"])
    stream = src.select("audio", args["audio_stream"])
    start = max(args["start"], stream["offset_s"] or 0)
    end = stream.get("end_s") or src.duration
    if args["end"] is not None:
        end = min(end, args["end"]) if end else args["end"]
    if end is None:
        raise ValueError("unknown audio duration, supply --end")
    window(start, end)
    windows, total, gaps = extract(src, stream["index"], start, end, args)
    low = args["speakers"] or args["min_speakers"] or 1
    high = args["speakers"] or args["max_speakers"] or 26
    turns = timeline(windows, total, centroids(windows, low, high), start, end, gaps)
    if Source(src.path).id != src.id:
        raise ValueError("input changed during diarization")
    count = len({t["speaker"] for t in turns if t["speaker"]})
    return dict(turns=turns, speaker_count=count, requested_speakers=args["speakers"],
                min_speakers=args["min_speakers"], max_speakers=args["max_speakers"],
                source_id=src.id, model="pyannote-segmentation-3.0 + CAM++")


if __name__ == "__main__":
    try:
        job = json.load(sys.stdin)
        save_json(job["result"], diarize(job))
    except Exception as exc:
        sys.exit(f"Speaker analysis failed: {exc}")
