"""Bounded, resumable ASR on the original playback clock. Invoked by transcribe.py."""
from contextlib import redirect_stdout
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import sys
import time

from listen import observed_cues, whisper_cues, whisper_model
from media_io import Audio, Source, fingerprint, save_json, window
from media_probe import file_sha256


def utterances(spans_ms, duration, gap_ms, max_s):
    """Split long voice regions and join nearby utterances without crossing the limit."""
    if gap_ms < 0 or max_s <= 0:
        raise ValueError("invalid VAD parameters")
    result = []
    for begin, end in spans_ms:
        a, b = max(0, begin / 1000), min(end / 1000, duration)
        if result:
            a = max(a, result[-1][1])
        while a < b:
            stop = min(b, a + max_s)
            if result and a - result[-1][1] < gap_ms / 1000 and stop - result[-1][0] <= max_s:
                result[-1][1] = stop
            else:
                result.append([a, stop])
            a = stop
    return result


class SenseVoice:
    def __init__(self, args):
        import torch
        from funasr import AutoModel
        torch.set_num_threads(args["threads"])
        self.args = args
        self.load = AutoModel
        self.vad = self.open(args["vad_model"], "cpu")
        self.asr = None

    def open(self, directory, device):
        return self.load(model=directory, disable_update=True, check_latest=False, trust_remote_code=False,
                         device=device, ncpu=self.args["threads"], log_level="ERROR", disable_pbar=True)

    def __call__(self, samples, start):
        args = self.args
        detected = self.vad.generate(input=samples, cache={}, disable_pbar=True)
        parts = utterances(detected[0]["value"], len(samples) / 16000, args["gap_ms"], args["max_seg_s"])
        if args.get("diarize"):
            from speaker_turns import split_phrases
            parts = list(split_phrases(parts, start, args["turns"]))
        if not parts:
            return [], None
        if self.asr is None:
            self.asr = self.open(args["model"], args["device"])
        slices = [samples[round(a * 16000):round(b * 16000)] for a, b in parts]
        results = self.asr.generate(input=slices, cache={}, language=args["language"], use_itn=True,
                                    batch_size_s=30, disable_pbar=True)
        if len(results) != len(parts):
            raise ValueError("SenseVoice returned the wrong number of segments")
        rows = []
        for (a, b), item in zip(parts, results):
            raw = item.get("text") or ""
            text = re.sub(r"<\|[^|]+\|>", "", raw).strip()
            if text:
                row = dict(start_s=start + a, end_s=start + b, text=text)
                tag = re.match(r"<\|(zh|en|ja|ko|yue)\|>", raw)
                if tag:
                    row["language"] = tag[1]
                rows.append(row)
        return rows, None


def recognizer(args):
    if args["engine"] == "sensevoice":
        return SenseVoice(args)
    engine = whisper_model(Path(args["model"]), args["threads"], args["device"])
    lang = None if args["language"] == "auto" else args["language"]

    def recognize(samples, start):
        data = whisper_cues(engine, samples, lang, start, vad=True, word_times=args.get("diarize", False))
        return data["cues"], data["language"]

    return recognize


def boundary(samples, rate=16000):
    """Pick a low-energy 100 ms interval near a window boundary; never skip audio."""
    import numpy as np
    width = rate // 10
    n = min(len(samples) // 5, rate * 3) // width
    if not n:
        return len(samples)
    power = (samples[-n*width:].reshape(n, width) ** 2).mean(axis=1)
    quiet = np.flatnonzero(power < 1e-4)
    if len(quiet):
        return len(samples) - (n - int(quiet[-1])) * width + width // 2
    return len(samples)


def model_identity(directory):
    return [(p.name, p.stat().st_size, p.stat().st_mtime_ns)
            for p in sorted(Path(directory).iterdir()) if p.is_file()]


def report(path, stage, done, total, *, exclusive=False, **fields):
    status = dict(id=Path(path).stem, label="Transcribe", stage=stage, done=done, total=total,
                  updated=int(time.time()), **fields)
    if os.getenv("PI_SESSION_ID"):
        status["owner"] = os.environ["PI_SESSION_ID"]
    save_json(path, status, exclusive=exclusive)


def progress(args, start, cursor, end):
    done = round(cursor - start, 4)
    total = round(end - start, 4)
    print(f"ASR {args['engine']} {done}/{total} s", file=sys.stderr, flush=True)
    if args.get("progress_file"):
        # Reserve the last step for exporting all files.
        report(args["progress_file"], "asr", round(done * 1000), round(total * 1000) + 1,
               done_s=done, total_s=total, job=args["progress_key"])


def transcribe(args):
    src = Source(args["path"])
    stream = src.select("audio", args["audio_stream"])
    start = max(args["start"], stream["offset_s"] or 0)
    end = stream.get("end_s") or src.duration
    if args["end"] is not None:
        end = min(args["end"], end) if end else args["end"]
    if end is None:
        raise ValueError("unknown audio duration, supply --end")
    window(start, end)
    engine = args["engine"]
    library = version("funasr" if engine == "sensevoice" else "faster-whisper")
    params = {k: args[k] for k in ("engine", "language", "model", "vad_model", "gap_ms", "max_seg_s",
                                   "chunk_seconds", "device", "channel", "threads")}
    models = [model_identity(d) for d in (args["model"], args["vad_model"]) if d]
    if args.get("diarize"):
        params["diarize"] = True
        if engine == "sensevoice":
            params["turns"] = args["turns"]
    identity = file_sha256(src.path) if args["remote"] else src.id
    key = fingerprint([2, identity, stream["index"], start, end, params, models, library])
    checkpoint = Path(args["checkpoint"])
    cues, gaps, cuts = [], [], []
    cursor = start
    have_samples = False
    if args["resume"] and checkpoint.exists():
        data = json.loads(checkpoint.read_text(encoding="utf-8"))
        if data["key"] != key or data["digest"] != fingerprint(data["state"]):
            raise ValueError("checkpoint does not match source, engine, options or saved content")
        cursor, cues, gaps, cuts = data["state"]
        if not start <= cursor <= end:
            raise ValueError("invalid resume time")
        have_samples = True  # Only save after the first nonempty decode.
    progress(args, start, cursor, end)
    recognize = None
    while cursor < end:
        size = args["chunk_seconds"]
        # Avoid cutting a word just to decode a very short final tail.
        limit = end if end - cursor <= min(120, size + 2) else cursor + size
        if 0 < end - limit < 2:
            limit = end - 2
        audio = Audio(src, stream["index"], cursor, limit)
        samples = audio.samples(16000, args["channel"], allow_empty=True)
        stop = limit
        if len(samples) and limit < end and len(samples) >= round((limit - cursor) * 16000):
            count = boundary(samples)
            if count == len(samples):
                cuts.append(limit)
            stop = min(limit, round(cursor + count / 16000, 9))
            samples = samples[:count]
        if stop <= cursor:
            raise ValueError("decoder did not advance")
        for a, b in audio.gaps:
            if a < stop:
                gaps.append([a, min(b, stop)])
        decoded_end = cursor + len(samples) / 16000
        if decoded_end < stop - .002:
            gaps.append([decoded_end, stop])
        if len(samples) and samples.any():
            if recognize is None:
                recognize = recognizer(args)
            rows, detected = recognize(samples.copy(), cursor)
            for row in observed_cues(rows, gaps):
                row["start_s"] = max(cursor, row["start_s"])
                row["end_s"] = min(stop, row["end_s"])
                if row["end_s"] > row["start_s"]:
                    if detected:
                        row["language"] = detected
                    cues.append(row)
        cursor = stop
        if have_samples or len(samples):
            state = [cursor, cues, gaps, cuts]
            save_json(checkpoint, dict(key=key, state=state, digest=fingerprint(state)), exclusive=not have_samples)
            have_samples = True
        progress(args, start, cursor, end)
    if not have_samples:
        raise ValueError("no audio samples in requested range")
    if not args["remote"] and Source(src.path).id != src.id:
        raise ValueError("input changed during transcription")
    checks = []
    languages = {row["language"] for row in cues if row.get("language")}
    language = "mul" if len(languages) > 1 else next(iter(languages), args["language"])
    if args["language"] != "auto" and language != args["language"]:
        checks.append("language_mismatch")
    if gaps:
        checks.append("audio_gaps")
    if cuts:
        checks.append("inspect_chunk_boundaries")
    return dict(kind="speech", origin="asr", engine=engine, version=library, model=Path(args["model"]).name,
                language=language, requested_language=args["language"], channel=args["channel"],
                audio_stream=stream["index"], source_id=src.id,
                start_s=start, end_s=end, gaps_s=gaps, hard_cuts_s=cuts, cues=cues, checks=checks,
                timestamp_basis="vad" if engine == "sensevoice" else "whisper",
                no_speech=not cues, remote_audio=args["remote"])


if __name__ == "__main__":
    job = json.load(sys.stdin)
    os.environ.update(HF_HUB_OFFLINE="1", MODELSCOPE_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    try:
        with redirect_stdout(sys.stderr):
            result = transcribe(job)
        save_json(job["result"], result)
    except Exception as exc:
        sys.exit(f"ASR failed: {exc}")
