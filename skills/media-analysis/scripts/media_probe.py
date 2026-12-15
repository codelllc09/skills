#!/usr/bin/env python3
"""Probe media metadata and local analysis tool availability."""
import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys

if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


def sh(cmd):
    try:
        return subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=60, stdin=subprocess.DEVNULL,
        )
    except Exception:
        return None


def first_line(cmd):
    r = sh(cmd)
    if not r or r.returncode != 0:
        return None
    lines = (r.stdout or "").strip().splitlines()
    return lines[0] if lines else None


def ratio(value):
    if not value:
        return None
    if "/" in value:
        a, b = value.split("/", 1)
        try:
            return round(float(a) / float(b), 3)
        except (ValueError, ZeroDivisionError):
            return None
    try:
        return round(float(value), 3)
    except ValueError:
        return None


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def print_tools():
    print("== tools ==")
    print(f"python {platform.python_version()} ({sys.executable})")
    ff = shutil.which("ffmpeg")
    fp = shutil.which("ffprobe")
    print(f"ffmpeg {ff or 'MISSING'}" + (f" | {first_line(['ffmpeg', '-version'])}" if ff else ""))
    print(f"ffprobe {fp or 'MISSING'}" + (f" | {first_line(['ffprobe', '-version'])}" if fp else ""))
    missing = []
    for mod in ("av", "cv2", "numpy", "scipy", "matplotlib", "PIL"):
        try:
            m = __import__(mod)
            print(f"{mod} {getattr(m, '__version__', '?')}")
        except Exception:
            missing.append(mod)
            print(f"{mod} MISSING")
    if missing:
        print(f"hint: missing {', '.join(missing)}; use this skill's .venv (see SKILL.md)")
    print(f"cpu {os.cpu_count()}")
    try:
        mem = {}
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                key, _, rest = line.partition(":")
                if key in ("MemTotal", "MemAvailable"):
                    mem[key] = int(rest.split()[0]) // 1024
        if mem:
            print(f"mem total {mem.get('MemTotal', '?')} MiB, available {mem.get('MemAvailable', '?')} MiB")
    except OSError:
        pass
    return bool(ff and fp)


def probe_media(path, want_sha):
    print(f"\n== {path} ==")
    if not os.path.isfile(path):
        print("error: not a regular file" if os.path.exists(path) else "error: file not found")
        return False
    size = os.path.getsize(path)
    print(f"bytes {size}")
    if want_sha:
        try:
            print(f"sha256 {file_sha256(path)}")
        except OSError as exc:
            print(f"error: cannot hash file: {exc}")
            return False
    r = sh(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", path])
    if not r or r.returncode != 0:
        detail = (r.stderr or "").strip()[:400] if r else "ffprobe not runnable"
        print(f"error: ffprobe failed: {detail}")
        return False
    try:
        info = json.loads(r.stdout)
    except json.JSONDecodeError:
        print("error: cannot parse ffprobe output")
        return False
    fmt = info.get("format") or {}
    print(
        f"format {fmt.get('format_name', '?')} duration {fmt.get('duration', '?')} "
        f"bit_rate {fmt.get('bit_rate', '?')}"
    )
    for st in info.get("streams") or []:
        ctype = st.get("codec_type")
        timing = f"stream {st.get('index', '?')} start {st.get('start_time', '?')}s"
        if ctype == "video":
            fps = ratio(st.get("avg_frame_rate")) or ratio(st.get("r_frame_rate"))
            rotation = ""
            for sd in st.get("side_data_list") or []:
                if "rotation" in sd:
                    rotation = f" rotation {sd['rotation']}"
            if not rotation and (st.get("tags") or {}).get("rotate"):
                rotation = f" rotation {st['tags']['rotate']}"
            print(
                f"video {st.get('codec_name')} {st.get('width')}x{st.get('height')} "
                f"fps {fps} frames {st.get('nb_frames')} pix_fmt {st.get('pix_fmt')}{rotation} {timing}"
            )
        elif ctype == "audio":
            print(
                f"audio {st.get('codec_name')} {st.get('sample_rate')} Hz "
                f"{st.get('channels')} ch {timing}"
            )
        else:
            print(f"{ctype} {st.get('codec_name')}")
    return True


def main():
    ap = argparse.ArgumentParser(
        description="Print ffprobe media metadata and local analysis tool availability."
    )
    ap.add_argument("media", nargs="*", help="audio/video files to probe")
    ap.add_argument("--sha256", action="store_true", help="also print each file's sha256")
    ap.add_argument("--json", metavar="FILE", help="stream indexes and source clock for one file")
    args = ap.parse_args()
    if args.json:
        from media_io import Source, protect, save_json
        if len(args.media) != 1:
            ap.error("--json requires exactly one media file")
        path = args.media[0]
        try:
            protect([path], [args.json])
            info = Source(path).summary()
            if args.sha256:
                info["sha256"] = file_sha256(path)
            save_json(args.json, info)
            return 0
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            ap.error(str(exc))

    tools_ok = print_tools()
    if not tools_ok:
        print("\nerror: ffmpeg/ffprobe missing; cannot probe media")
        return 1
    ok = True
    for path in args.media:
        ok = probe_media(path, args.sha256) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
