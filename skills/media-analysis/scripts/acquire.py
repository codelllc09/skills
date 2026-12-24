"""Network options, timed text and audio acquisition."""
import html
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import unicodedata

from listen import subtitles
from media_io import window


def network_options(parser):
    parser.add_argument("--allow-cookies", action="store_true",
                        help="only after explicit user permission in the current conversation")
    parser.add_argument("--cookies", type=Path, help="Netscape cookie file, requires --allow-cookies")
    parser.add_argument("--proxy", help="proxy URL")
    parser.add_argument("--network-config", type=Path, help="JSON proxy and, with --allow-cookies, cookiesFile")


def load_network_config(args):
    if args.cookies and not args.allow_cookies:
        raise ValueError("--cookies requires explicit user permission in this conversation (--allow-cookies)")
    cfg = json.loads(args.network_config.read_text(encoding="utf-8")) if args.network_config else {}
    if not isinstance(cfg, dict) or not isinstance(cfg.get("proxy") or "", str):
        raise ValueError("invalid network configuration")
    if args.allow_cookies and not args.cookies:
        if not isinstance(cfg.get("cookiesFile"), str) or not cfg["cookiesFile"]:
            raise ValueError("--allow-cookies requires --cookies FILE or --network-config with cookiesFile")
        args.cookies = Path(cfg["cookiesFile"]).expanduser()
    args.proxy = args.proxy or cfg.get("proxy")


class Unavailable(ValueError):
    """No usable timed text. In auto mode the caller may try local ASR."""


class SubtitleLoginRequired(RuntimeError):
    """Stop automatic fallback when the platform explicitly requests login."""


def run_child(command, *, payload=None, timeout=None, env=None, quiet=False, check_stderr=None):
    """Relay cancellation to the decoder/downloader and any children it started."""
    sink = subprocess.DEVNULL if quiet else None
    with subprocess.Popen(command, start_new_session=os.name == "posix", env=env,
                          stdin=subprocess.PIPE if payload is not None else subprocess.DEVNULL,
                          stdout=sink, stderr=subprocess.PIPE if check_stderr else sink) as proc:
        try:
            _, stderr = proc.communicate(payload, timeout=timeout)
        except BaseException:
            if os.name == "posix":
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                proc.kill()
            raise
        if check_stderr:
            check_stderr(stderr)
        return proc.returncode


def language_rank(lang, preferences):
    raw = lang.lower().replace("_", "-")
    for i, pref in enumerate(preferences):
        tag = raw if pref.startswith("ai-") else raw.removeprefix("ai-")
        if tag == pref or tag.startswith(pref + "-"):
            return (i, raw.startswith("ai-"), tag != pref)
    return (len(preferences), False, True)


def select_cues(rows, start, end):
    selected = []
    for row in rows:
        a, b = row["start_s"], row["end_s"]
        window(a, b)
        if b <= start or (end is not None and a >= end):
            continue
        plain = html.unescape(re.sub(r"<[^>]+>", "", row["text"]))
        if not any(ch != "\ufffd" and not ch.isspace() and unicodedata.category(ch) not in ("Cc", "Cf")
                   for ch in plain):
            continue
        if a < start or (end is not None and b > end):
            row = dict(row, partial=True)
        selected.append(row)
    if not selected:
        raise Unavailable("no subtitle text in requested time range")
    return selected


def timed_text(rows, args, origin, language=None, **metadata):
    cues = select_cues(rows, args.start, args.end)
    checks = ["verify_subtitle_content"]
    if any(r.get("partial") for r in cues):
        checks.append("partial_cue_at_boundary")
    if any("\ufffd" in r["text"] for r in cues):
        checks.append("replacement_characters")
    return dict(kind="subtitles", origin=origin, language=language, cues=cues, checks=checks,
                start_s=args.start, end_s=args.end if args.end is not None else max(c["end_s"] for c in cues),
                **metadata)


def track_language(track):
    lang = track.get("tags", {}).get("language", "und").lower()
    return {"eng": "en", "zho": "zh", "chi": "zh", "jpn": "ja", "kor": "ko",
            "fra": "fr", "deu": "de", "spa": "es"}.get(lang, lang)


def embedded(src, args, tmp):
    tracks = [s for s in src.streams if s["codec_type"] == "subtitle"]
    if args.subtitle_stream is not None:
        tracks = [src.select("subtitle", args.subtitle_stream)]
    elif args.sub_langs:
        tracks.sort(key=lambda s: (language_rank(track_language(s), args.sub_langs),
                                   not s.get("disposition", {}).get("default")))
    else:
        tracks.sort(key=lambda s: not s.get("disposition", {}).get("default"))
    for track in tracks:
        lang = track_language(track)
        if args.sub_langs and language_rank(lang, args.sub_langs)[0] == len(args.sub_langs):
            continue
        output = tmp / f"track-{track['index']}.srt"
        code = run_child([
            "ffmpeg", "-nostdin", "-v", "error", "-threads", "1", "-protocol_whitelist", "file",
            "-copyts", "-start_at_zero", "-i", str(src.path), "-map", f"0:{track['index']}",
            "-c:s", "srt", "-f", "srt", str(output),
        ], quiet=True, timeout=300)
        if code:
            continue  # e.g. bitmap subtitles
        try:
            return timed_text(subtitles(output), args, "embedded", lang, source_id=src.id,
                              subtitle_stream=track["index"])
        except ValueError:
            continue
    raise Unavailable("no usable embedded text subtitles for the requested language and window")


def check_subtitle_warnings(stderr):
    # yt-dlp can exit 0 with only danmaku. Premium format warnings also mention cookies.
    if re.search(rb"^WARNING: \[BiliBili\w*\] (?:\S+: )?Subtitles are only available when logged in\b",
                 stderr, re.MULTILINE | re.IGNORECASE):
        raise SubtitleLoginRequired(
            "Bilibili subtitles require login. Use --mode asr to transcribe audio. "
            "Only if the user already authorized cookies in this conversation, use --allow-cookies with "
            "--cookies FILE or --network-config FILE (cookiesFile).")


def download(args, tmp, options, *, check_stderr=None):
    binary = shutil.which("yt-dlp")
    if not binary:
        raise RuntimeError("yt-dlp is required for URLs")
    cmd = [binary, "--ignore-config", "--no-playlist", "--no-cache-dir", "--no-progress", "--color", "never",
           "--playlist-end", "1", *options]
    if args.cookies:
        # yt-dlp writes updated cookies on exit. Only give it a private copy.
        jar = tmp / "cookies.txt"
        if not jar.exists():
            shutil.copyfile(args.cookies, jar)
        cmd.extend(["--cookies", str(jar)])
    if args.proxy:
        cmd.extend(["--proxy", args.proxy])
    # Do not print signed URLs, proxy credentials, or raw downloader logs.
    try:
        code = run_child([*cmd, "--", args.source], quiet=True, timeout=600, check_stderr=check_stderr)
    except subprocess.TimeoutExpired:
        raise RuntimeError("yt-dlp timed out") from None
    if code:
        raise Unavailable(f"yt-dlp failed (exit {code}), check access, language or network")


def platform(args, tmp):
    # Some extractors put machine captions under regular tracks. Request both.
    langs = args.sub_langs or ["zh", "en"]
    patterns = [f"(?:ai-)?{lang}(?:-.*)?" for lang in langs]
    failure = None
    try:
        download(args, tmp, ["--skip-download", "--write-subs", "--write-auto-subs",
                             "--sub-langs", ",".join(patterns), "--sub-format", "vtt/srt/best",
                             "--convert-subs", "vtt", "-o", str(tmp / "sub.%(ext)s")],
                 check_stderr=check_subtitle_warnings)
    except (Unavailable, SubtitleLoginRequired) as exc:
        # yt-dlp can finish one language before a later track fails.
        failure = exc
    tracks = [p for p in tmp.glob("sub.*") if p.suffix in (".vtt", ".srt") and p.is_file()]
    for path in sorted(tracks, key=lambda p: (language_rank(p.stem[4:], langs), p.name)):
        if language_rank(path.stem[4:], langs)[0] == len(langs):
            continue
        try:
            data = timed_text(subtitles(path), args, "platform", path.stem[4:])
        except ValueError:
            continue
        if failure:
            data["checks"].append("some_tracks_failed")
        return data
    if failure:
        raise failure
    raise Unavailable("no usable platform subtitles for the requested language and window")


def audio_download(args, tmp):
    print("Downloading audio for local ASR", file=sys.stderr, flush=True)
    download(args, tmp, ["-f", "bestaudio/best", "-o", str(tmp / "audio.%(ext)s")])
    files = [p for p in tmp.glob("audio.*") if p.is_file() and p.suffix not in (".part", ".ytdl")]
    if len(files) != 1 or files[0].stat().st_size == 0:
        raise ValueError("expected one complete audio download")
    return files[0]
