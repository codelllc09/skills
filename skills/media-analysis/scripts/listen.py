#!/usr/bin/env python3
"""Read SRT/VTT or generate playback-clock annotations using explicit local models."""

import argparse
import csv
import os
from pathlib import Path
import re

from media_io import Audio, Source, channel_arg, protect, save_json, window


def timestamp(value):
    m = re.fullmatch(r"(?:(\d+):)?([0-5]\d):([0-5]\d)[.,](\d{3})", value)
    if not m:
        raise ValueError(f"invalid subtitle time {value!r}")
    h, minutes, s, ms = (int(v or 0) for v in m.groups())
    return h * 3600 + minutes * 60 + s + ms / 1000


def subtitles(path):
    """Preserve cue text, including line breaks and markup, as untrusted data."""
    text = Path(path).read_text(encoding="utf-8-sig").strip()
    result = []
    for block in re.split(r"\n[ \t]*\n+", text):
        lines = block.strip().splitlines()
        if not lines or lines[0].split()[0] in ("WEBVTT", "NOTE", "REGION", "STYLE"):
            continue
        if "-->" not in lines[0]:
            lines = lines[1:]
        if not lines or "-->" not in lines[0]:
            raise ValueError("malformed SRT/VTT cue")
        left, right = lines[0].split("-->", 1)
        fields = right.split()
        if not fields:
            raise ValueError("malformed SRT/VTT end time")
        start, end = timestamp(left.strip()), timestamp(fields[0])
        window(start, end)
        if len(lines) == 1:
            continue  # Empty placeholder between real cues.
        result.append(dict(start_s=start, end_s=end, text="\n".join(lines[1:])))
    if not result:
        raise ValueError("no SRT/VTT cues")
    return sorted(result, key=lambda row: row["start_s"])


def observed_cues(cues, gaps):
    """Discard estimates entirely inside synthetic padding. Flag partial support."""
    for row in cues:
        start, end = row["start_s"], row["end_s"]
        if any(a <= start + 1e-9 and b >= end - 1e-9 for a, b in gaps):
            continue
        if any(a < end and start < b for a, b in gaps):
            row = dict(row, overlap_gap=True)
        yield row


def whisper_model(model, threads=1, device="cpu"):
    if not all((model / f).is_file() for f in ("model.bin", "tokenizer.json", "config.json")):
        raise ValueError("provide a complete local faster-whisper model directory including tokenizer.json")
    os.environ["HF_HUB_OFFLINE"] = "1"
    from faster_whisper import WhisperModel

    return WhisperModel(
        str(model.resolve()),
        local_files_only=True,
        device=device,
        compute_type="float16" if device == "cuda" else "int8",
        cpu_threads=threads,
        num_workers=1,
    )


def whisper_cues(engine, x, language, start_s, *, vad=False, word_times=False):
    segments, info = engine.transcribe(x, language=language, beam_size=5 if vad else 1,
                                       vad_filter=vad, condition_on_previous_text=False,
                                       word_timestamps=word_times)
    rows = []
    for segment in segments:
        start, end = max(segment.start, 0), min(segment.end, len(x) / 16000)
        if end > start and segment.text.strip():
            rows.append(
                dict(
                    start_s=start_s + start,
                    end_s=start_s + end,
                    text=segment.text,
                    no_speech_prob=float(segment.no_speech_prob),
                )
            )
            if word_times and segment.words:
                rows[-1]["words"] = [
                    dict(start_s=start_s + w.start, end_s=start_s + w.end, text=w.word)
                    for w in segment.words
                ]
    return dict(language=info.language, cues=rows, end_s=start_s + len(x) / 16000)


def speech(audio, model, channel, language):
    if channel == "all":
        raise ValueError("select mix or one channel for speech")
    engine = whisper_model(model)
    return whisper_cues(engine, audio.samples(16000, channel), language, audio.start)


def yamnet_windows(samples, classify, labels, start, channel, top):
    """YAMNet uses 96 STFT frames (975 ms support) every 480 ms."""
    import numpy as np

    hop, support = 7680, 15600
    rows = []
    count = 1 + max(0, (len(samples) - support + hop - 1) // hop)
    for pos in range(0, count, 16):
        n = min(16, count - pos)
        size = support + (n - 1) * hop
        data = samples[pos * hop : pos * hop + size]
        if len(data) < size:
            data = np.pad(data, (0, size - len(data)))
        scores = classify(np.ascontiguousarray(data, dtype=np.float32))
        # Some ONNX exports round up an exact multiple of the hop in float32.
        # Only the first n patches have support in this batch.
        if scores.shape == (n + 1, len(labels)):
            scores = scores[:n]
        if scores.shape != (n, len(labels)) or not np.isfinite(scores).all():
            raise ValueError(f"unexpected YAMNet scores {scores.shape}, expected {(n, len(labels))}")
        for i, values in enumerate(scores, pos):
            top_ids = np.argsort(-values)[:top]
            last = min(i * hop + support, len(samples))
            rows.append(
                dict(
                    channel=channel,
                    start_s=start + i * hop / 16000,
                    end_s=start + last / 16000,
                    padded=last < i * hop + support,
                    labels=[dict(index=int(j), label=labels[j], score=float(values[j])) for j in top_ids],
                )
            )
    return rows


def events(audio, model, labels_path, channel, top):
    if not 1 <= top <= 20:
        raise ValueError("--top must be in 1..20")
    if not model.is_file():
        raise ValueError("provide a local YAMNet ONNX file")
    with labels_path.open(encoding="utf-8-sig", newline="") as f:
        labels = {int(row["index"]): row["display_name"] for row in csv.DictReader(f)}
    if set(labels) != set(range(521)):
        raise ValueError("expected 521 YAMNet labels")
    import onnxruntime as ort

    config = ort.SessionOptions()
    config.inter_op_num_threads = config.intra_op_num_threads = 1
    engine = ort.InferenceSession(str(model), config, providers=["CPUExecutionProvider"])
    inputs = engine.get_inputs()
    outputs = [o.name for o in engine.get_outputs() if len(o.shape) == 2 and o.shape[1] == 521]
    if len(inputs) != 1 or len(inputs[0].shape) != 1 or len(outputs) != 1:
        raise ValueError("expected YAMNet waveform [samples] -> scores [frames,521]")

    def classify(x):
        return engine.run(outputs, {inputs[0].name: x})[0]

    rows = []
    for ch in range(audio.channels) if channel == "all" else [channel]:
        x = audio.samples(16000, ch)
        rows.extend(yamnet_windows(x, classify, labels, audio.start, ch, top))
    return dict(
        cues=sorted(rows, key=lambda row: row["start_s"]),
        end_s=audio.start + len(x) / 16000,
        hop_s=0.48,
        support_s=0.975,
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="mode", required=True)
    for mode in ("subtitles", "events", "speech"):
        p = sub.add_parser(mode)
        p.add_argument("input")
        p.add_argument("--out", required=True)
        p.add_argument("--start", type=float, default=0)
        p.add_argument("--end", type=float)
        if mode == "subtitles":
            continue
        p.add_argument("--audio-stream", type=int)
        p.add_argument("--channel", type=channel_arg, default="all" if mode == "events" else "mix")
        p.add_argument("--model", type=Path, required=True)
        if mode == "events":
            p.add_argument("--labels", type=Path, required=True)
            p.add_argument("--top", type=int, default=3)
        else:
            p.add_argument("--language")
    args = ap.parse_args()
    try:
        window(args.start, args.end)
        protect([args.input, getattr(args, "model", None), getattr(args, "labels", None)], [args.out])
        if args.mode == "speech" and Path(args.out).absolute().parent.resolve().is_relative_to(args.model.resolve()):
            raise ValueError("output must be outside the speech model directory")
        if args.mode == "subtitles":
            data = dict(
                cues=[
                    r
                    for r in subtitles(args.input)
                    if r["end_s"] > args.start and (args.end is None or r["start_s"] < args.end)
                ]
            )
        else:
            src = Source(args.input)
            end = args.end if args.end is not None else src.duration
            if end is None or end - args.start > 120:
                raise ValueError("set --end for a window of at most 120 seconds")
            audio = Audio(src, args.audio_stream, args.start, end)
            if args.mode == "events":
                data = events(audio, args.model, args.labels, args.channel, args.top)
            else:
                data = speech(audio, args.model, args.channel, args.language)
            data["cues"] = list(observed_cues(data["cues"], audio.gaps))
            data.update(
                source_id=src.id,
                audio_stream=audio.stream["index"],
                channel=args.channel,
                start_s=audio.start,
                gaps_s=audio.gaps,
                model=args.model.name,
            )
        save_json(args.out, dict(kind=args.mode, **data))
        print(f"{args.mode} cues={len(data['cues'])} out={args.out}")
    except ImportError as exc:
        ap.error(f"install the {args.mode} extra with uv ({exc})")
    except Exception as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    main()
