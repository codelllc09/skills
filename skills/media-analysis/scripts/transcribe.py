#!/usr/bin/env python3
"""Fetch subtitles or transcribe speech to timed JSON, Markdown, SRT and WebVTT."""
import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

from acquire import Unavailable, audio_download, embedded, platform, run_child, timed_text
from listen import subtitles
from media_io import Source, channel_arg, protect, save_json, window

ROOT = Path(__file__).resolve().parents[1]


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="local media, SRT, VTT, or HTTP(S) URL")
    parser.add_argument("--out", required=True, help="output prefix in a new working directory")
    parser.add_argument("--mode", choices=("auto", "subtitle", "asr"), default="auto")
    parser.add_argument("--start", type=float, default=0)
    parser.add_argument("--end", type=float)
    parser.add_argument("--subtitle-stream", type=int, help="global text stream index, implies subtitle")
    parser.add_argument("--sub-langs", help="preferred language tags in order, e.g. zh,en")
    parser.add_argument("--cookies", type=Path, help="explicit cookie file for yt-dlp")
    parser.add_argument("--proxy", help="proxy URL for yt-dlp")
    parser.add_argument("--network-config", type=Path, help="only read cookiesFile and proxy from this JSON file")
    parser.add_argument("--engine", choices=("whisper", "sensevoice"), default="whisper")
    parser.add_argument("--model", type=Path, help="trusted local model directory")
    parser.add_argument("--vad-model", type=Path, help="local FSMN-VAD directory for SenseVoice")
    parser.add_argument("--language", default="auto", help="spoken language code")
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--audio-stream", type=int)
    parser.add_argument("--channel", type=channel_arg, default="mix")
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--chunk-seconds", type=int, default=90)
    parser.add_argument("--gap-ms", type=int, default=800)
    parser.add_argument("--max-seg-s", type=int, default=30)
    parser.add_argument("--resume", action="store_true", help="reuse matching ASR checkpoint")
    parser.add_argument("--progress-file", type=Path, help="optional machine-readable progress")
    parser.add_argument("--offline", action="store_true", help="reject network sources and dependency downloads")
    args = parser.parse_args(argv)
    window(args.start, args.end)
    args.remote = urlsplit(args.source).scheme.lower() in ("https", "http")
    if args.remote and not urlsplit(args.source).hostname:
        parser.error("invalid media URL")
    if args.network_config and args.remote:
        cfg = json.loads(args.network_config.read_text(encoding="utf-8"))
        if not isinstance(cfg, dict) or not all(isinstance(cfg.get(k) or "", str) for k in ("cookiesFile", "proxy")):
            parser.error("invalid network configuration")
        if not args.cookies and cfg.get("cookiesFile"):
            args.cookies = Path(cfg["cookiesFile"]).expanduser()
        args.proxy = args.proxy or cfg.get("proxy")
    if not 1 <= args.threads <= 32 or not 5 <= args.chunk_seconds <= 120:
        parser.error("use 1..32 threads and 5..120 seconds per window")
    if not 0 <= args.gap_ms <= 60000 or not 1 <= args.max_seg_s <= 60:
        parser.error("use gap-ms 0..60000 and max-seg-s 1..60")
    if args.channel == "all":
        parser.error("select one channel or mix")
    if args.subtitle_stream is not None:
        if args.mode == "asr" or args.remote:
            parser.error("--subtitle-stream needs local media and subtitle mode")
        args.mode = "subtitle"
    if args.audio_stream is not None or args.channel != "mix":
        if args.mode == "subtitle" or args.remote:
            parser.error("explicit audio selection requires local ASR")
        args.mode = "asr"
    if args.sub_langs:
        args.sub_langs = args.sub_langs.lower().split(",")
        if not all(re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*", tag) for tag in args.sub_langs):
            parser.error("invalid --sub-langs")
    if not re.fullmatch("[a-z]{2,4}", args.language):
        parser.error("invalid spoken language")
    return args


def clock(ms, sep="."):
    seconds, frac = divmod(ms, 1000)
    minutes, sec = divmod(seconds, 60)
    hours, minute = divmod(minutes, 60)
    return f"{hours:02}:{minute:02}:{sec:02}{sep}{frac:03}"


def render(data, fmt):
    if fmt == "vtt":
        yield "WEBVTT\n\n"
    if fmt == "md":
        yield f"# Transcript\n\n{data['origin']} · {data.get('language') or 'und'}\n\n"
        if data.get("no_speech"):
            yield "No speech detected.\n"
    for index, row in enumerate(data["cues"], 1):
        start = round(row["start_s"] * 1000)
        end = max(start + 1, round(row["end_s"] * 1000))
        text = row["text"].strip()
        if fmt == "md":
            yield f"[{clock(start)} – {clock(end)}] {text.replace(chr(10), ' ')}\n\n"
        else:
            if fmt == "srt":
                yield f"{index}\n"
            sep = "," if fmt == "srt" else "."
            yield f"{clock(start, sep)} --> {clock(end, sep)}\n{text}\n\n"


def export(data, outputs):
    for fmt in ("md", "srt", "vtt"):
        path = outputs[fmt]
        temp = tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
        try:
            with temp:
                temp.writelines(render(data, fmt))
            os.replace(temp.name, path)
        finally:
            Path(temp.name).unlink(missing_ok=True)
    save_json(outputs["json"], data)


def model_path(explicit, name, files):
    path = explicit or ROOT / ".models" / name
    if not all((path / f).is_file() for f in files):
        raise ValueError(f"provide a complete local {name} model directory")
    return str(path.resolve())


def speech(args, tmp, checkpoint, prepare, outputs):
    sense = args.engine == "sensevoice"
    if sense:
        model = model_path(args.model, "sensevoice", ["model.pt", "config.yaml", "configuration.json"])
        vad = model_path(args.vad_model, "fsmn-vad", ["model.pt", "config.yaml", "configuration.json"])
    else:
        model = model_path(args.model, "whisper", ["model.bin", "tokenizer.json", "config.json"])
        vad = None
    for directory in (model, vad):
        if directory and any(path and path.resolve().is_relative_to(Path(directory)) for path in outputs):
            raise ValueError("outputs must be outside model directories")
    media = audio_download(args, tmp) if args.remote else Path(args.source)
    src = Source(media)
    src.select("audio", args.audio_stream)
    python, env = sys.executable, os.environ.copy()
    if prepare:
        python, env = prepare(ROOT / "sensevoice" if sense else ROOT, None if sense else "speech", args.offline)
    env.update(OMP_NUM_THREADS=str(args.threads), MKL_NUM_THREADS=str(args.threads),
               OPENBLAS_NUM_THREADS="1", NUMBA_NUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1",
               MPLCONFIGDIR=str(tmp / "mpl"), NUMBA_CACHE_DIR=str(tmp / "numba"))
    # Use a private job description. URLs and downloader secrets never enter the ASR worker.
    job = {k: v for k, v in vars(args).items() if k not in ("source", "cookies", "proxy", "network_config")}
    result = tmp / "result.json"
    job.update(path=str(media), model=model, vad_model=vad, result=str(result), checkpoint=str(checkpoint))
    code = run_child([str(python), str(ROOT / "scripts" / "speech_engine.py")],
                     payload=json.dumps(job, default=str).encode(), env=env)
    if code:
        raise RuntimeError("speech recognition failed; see the worker diagnostic above")
    return json.loads(result.read_text(encoding="utf-8"))


def execute(args, prepare):
    if args.offline and args.remote:
        raise ValueError("offline mode requires local input")
    local = None if args.remote else Path(args.source).resolve(strict=True)
    paths = {ext: Path(args.out + "." + ext) for ext in ("json", "srt", "vtt", "md")}
    checkpoint = Path(args.out + ".partial.json")
    outputs = [*paths.values(), args.progress_file, checkpoint]
    protect([local, args.cookies, args.network_config], outputs)
    if any(p and (p.is_symlink() or p.is_dir()) for p in outputs):
        raise ValueError("expected regular output files")
    if checkpoint.exists():
        if not args.resume or args.mode == "subtitle":
            raise ValueError("checkpoint exists, use --resume for ASR or choose a new output prefix")
        args.mode = "asr"
    paths["json"].parent.mkdir(parents=True, exist_ok=True)
    data = None
    with tempfile.TemporaryDirectory(prefix="media-transcribe-") as tmp:
        tmp = Path(tmp)
        if local and local.suffix.lower() in (".srt", ".vtt"):
            if args.mode == "asr" or args.subtitle_stream is not None:
                raise ValueError("subtitle files do not contain media streams")
            data = timed_text(subtitles(local), args, "sidecar")
        elif args.mode != "asr":
            try:
                data = platform(args, tmp) if args.remote else embedded(Source(local), args, tmp)
            except Unavailable as exc:
                if args.mode == "subtitle":
                    raise
                print(f"Subtitles unavailable: {exc}. Trying ASR.", file=sys.stderr)
        if data is None:
            data = speech(args, tmp, checkpoint, prepare, outputs)
    export(data, paths)
    if data["kind"] == "speech":
        checkpoint.unlink(missing_ok=True)
    if args.progress_file:
        from speech_engine import report
        report(args.progress_file, "done", 1, 1, cues=len(data["cues"]))
    print(f"origin={data['origin']} cues={len(data['cues'])} out={paths['json']} checks={data['checks']}")
    if data.get("no_speech"):
        print("NO SPEECH DETECTED")


def interrupted(signum, frame):
    raise KeyboardInterrupt


def main(argv=None, *, offline=False, prepare=None):
    previous = signal.signal(signal.SIGTERM, interrupted)
    try:
        args = parse_args(argv)
        args.offline = args.offline or offline
        execute(args, prepare)
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.TimeoutExpired) as exc:
        print(f"transcribe: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    finally:
        signal.signal(signal.SIGTERM, previous)
    return 0


if __name__ == "__main__":
    sys.exit(main())
