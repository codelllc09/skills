"""Align recognized words or VAD phrases to an ordered speaker timeline."""
from bisect import bisect_right
from collections import defaultdict

from listen import observed_cues


def during(turns, a, b):
    index = bisect_right(turns, a, key=lambda t: t["end_s"])
    while index < len(turns) and turns[index]["start_s"] < b:
        yield turns[index]
        index += 1


def split_phrases(parts, start, turns):
    """SenseVoice lacks word times. Cut before ASR, never split text by character ratio."""
    for a, b in parts:
        prior = None
        for turn in during(turns, start + a, start + b):
            if turn["end_s"] - turn["start_s"] < .2 - 1e-9:
                continue
            if prior and prior["speaker"] != turn["speaker"]:
                cut = (turn["start_s"] + prior["end_s"]) / 2 - start
                if a + .2 - 1e-9 <= cut <= b - .2 + 1e-9:
                    yield a, cut
                    a = cut
            prior = turn
        yield a, b


def owner(turns, a, b):
    support = defaultdict(float)
    overlap = 0.
    for turn in during(turns, a, b):
        span = min(b, turn["end_s"]) - max(a, turn["start_s"])
        support[turn["speaker"]] += span
        if turn["overlap"]:
            overlap += span
    total = sum(support.values())
    if not total:
        return None, False
    best = max(support, key=support.get)
    if support[best] < .6 * total or total < .15 * (b - a):
        best = None
    return best, overlap > .01


def label_cue(cue, turns, gaps=()):
    row = dict(cue)
    row.pop("overlap_gap", None)  # Recompute for each child cue after splitting.
    words = row.pop("words", [])
    a, b = row["start_s"], row["end_s"]
    if not words or "".join(w["text"] for w in words).strip() != row["text"].strip():
        speaker, overlap = owner(turns, a, b)
        return [dict(row, speaker=speaker, overlap=overlap)]
    # Keep all punctuation, including zero-duration tokens. Change labels only
    # at a word boundary, retaining the outer span on the original clock.
    groups = []
    prefix = ""
    pending = None
    dropped = False
    for word in words:
        left, right = max(a, word["start_s"]), min(b, word["end_s"])
        lexical = any(ch.isalnum() for ch in word["text"])
        if (not lexical and groups and not prefix and left == right
                and abs(left - groups[-1]["end_s"]) < 1e-9):
            groups[-1]["text"] += word["text"]
            continue
        if any(x <= left + 1e-9 and right <= y + 1e-9 and left < y for x, y in gaps):
            dropped = True
            continue
        if right <= left or not word["text"].strip():
            # Zero-duration words can be the first token after a VAD jump.
            # Punctuation alone normally belongs to the preceding word.
            if lexical:
                pending = left if pending is None else pending
                prefix += word["text"]
            elif groups and not prefix:
                groups[-1]["text"] += word["text"]
            else:
                prefix += word["text"]
            continue
        speaker, overlap = owner(turns, left, right)
        if pending is not None:
            if abs(left - pending) > .1:
                speaker = None
            pending = None
        if (groups and groups[-1]["speaker"] == speaker and groups[-1]["overlap"] == overlap
                and not any(x < left and groups[-1]["end_s"] < y for x, y in gaps)):
            groups[-1]["text"] += prefix + word["text"]
            groups[-1]["end_s"] = max(groups[-1]["end_s"], right)
        else:
            groups.append(dict(row, start_s=left, end_s=right, speaker=speaker,
                               overlap=overlap, text=prefix + word["text"]))
        prefix = ""
    if not groups:
        return [] if dropped and not prefix.strip() else [dict(row, text=prefix, speaker=None, overlap=False)]
    if prefix:
        groups[-1]["text"] += prefix
        if pending is not None and abs(groups[-1]["end_s"] - pending) > .1:
            groups[-1]["speaker"] = None
    if not dropped:
        groups[0]["start_s"], groups[-1]["end_s"] = a, b
    return groups


def assign(data, analysis):
    if analysis["source_id"] != data["source_id"]:
        raise ValueError("speaker analysis source mismatch")
    turns = analysis["turns"]
    gaps = data.get("gaps_s", [])
    split = (r for cue in data["cues"] for r in label_cue(cue, turns, gaps))
    rows = list(observed_cues(split, gaps))
    data.update(cues=rows, diarization=analysis, no_speech=not rows)
    if any(not r["speaker"] for r in rows):
        data["checks"].append("uncertain_speaker")
    if any(t["overlap"] for t in turns):
        data["checks"].append("overlapping_speech")
    if analysis["speaker_count"] < (analysis["requested_speakers"] or analysis["min_speakers"] or 1):
        data["checks"].append("insufficient_speaker_evidence")
    return data


def readable_cues(rows, gaps=()):
    """Join flashes for display only. Preserve raw JSON, turns and uncertain labels."""
    pending = None
    for row in rows:
        if pending:
            gap = row["start_s"] - pending["end_s"]
            brief = min(c["end_s"] - c["start_s"] for c in (pending, row)) < .6
            if (brief and row.get("speaker") and row["speaker"] == pending.get("speaker")
                    and not (pending.get("overlap") or row.get("overlap"))
                    and pending.get("language") == row.get("language") and 0 <= gap <= .35
                    and not any(x < row["start_s"] and pending["end_s"] < y for x, y in gaps)
                    and row["end_s"] - pending["start_s"] <= 7
                    and len(pending["text"]) + len(row["text"]) <= 90):
                left, right = pending["text"].rstrip(), row["text"].lstrip()
                space = " " if row["text"][:1].isspace() or (left[-1:].isascii() and right[:1].isalnum()) else ""
                pending = dict(pending, end_s=row["end_s"], text=left + space + right)
                continue
            yield pending
        pending = row
    if pending:
        yield pending
