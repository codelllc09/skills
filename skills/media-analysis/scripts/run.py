#!/usr/bin/env python3
"""Set up this skill's private uv project and run an analysis from the caller's directory."""
import argparse
from functools import partial
import os
from pathlib import Path
import shutil
import subprocess
import sys

from media_io import is_global_install as _is_global_install

ROOT = Path(__file__).resolve().parents[1]
TOOLS = {
    "media_probe": (), "frame_sheet": (), "motion_trace": (), "comments": (),
    "clip_view": ("video",), "geometry": ("video",),
    "cotracker_track": ("video", "plot", "cotracker"),
    # The remaining tools select dependencies from their arguments.
    "review": ("video", "plot"), "enhance": ("video",), "track": ("video",),
    "traj_render": ("plot",), "audio_signal": (), "listen": (), "ablate": (), "transcribe": (),
}


def needed_extras(tool, args):
    if "--" in args:
        args = args[:args.index("--")]
    if "-h" in args or "--help" in args:
        return ()
    mode = args[0] if args else None
    flags = {arg.partition("=")[0] for arg in args if arg.startswith("--")}

    def has(option):
        # The tools use argparse, which accepts unambiguous long-option prefixes.
        return any(option.startswith(flag) for flag in flags)

    extras = TOOLS[tool]
    if tool == "listen" and mode in ("speech", "events"):
        return (mode,)
    if tool == "ablate" and mode == "zero":
        return ("array",)
    if tool == "audio_signal":
        if mode == "probe":
            if has("--spectrogram") or has("--band-plot"):
                return ("audio", "plot")
            return ("audio",) if has("--bands") else ("array",)
        if mode == "align" and has("--out"):
            return ("audio", "plot")
        return ("audio",)
    if tool == "review" and not has("--no-audio"):
        return extras + ("audio",)
    if tool == "traj_render" and has("--audio"):
        return extras + ("audio",)
    if tool == "enhance" and has("--ocr"):
        return extras + ("ocr",)
    if tool == "track":
        if mode == "auto":
            return extras + ("refine",)
        extras += ("plot",)
        if mode == "phase":
            method = argparse.ArgumentParser(add_help=False)
            method.add_argument("--method", default="cv2")
            if method.parse_known_args(args)[0].method in ("skimage", "auto"):
                extras += ("phase",)
    return extras


def is_global_install():
    return _is_global_install(ROOT)


def prepare(extras=(), *, offline=False, all_extras=False):
    uv = shutil.which("uv")
    if not uv:
        raise SystemExit("uv is required for setup. See SKILL.md for offline alternatives.")
    venv = ROOT / ".venv"
    if venv.is_symlink() or venv.resolve().parent != ROOT:
        raise SystemExit("refusing to sync an external virtual environment")
    env = os.environ.copy()
    for key in ("VIRTUAL_ENV", "CONDA_PREFIX", "PYTHONPATH", "PYTHONHOME", "UV_PYTHON", "UV_ACTIVE"):
        env.pop(key, None)
    env.update(UV_PROJECT_ENVIRONMENT=str(venv), UV_CONCURRENT_DOWNLOADS="2", UV_CONCURRENT_INSTALLS="1",
               MPLCONFIGDIR=str(ROOT / ".cache" / "matplotlib"), PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
    # Keep extras installed by earlier calls when switching tools or engines.
    # Project installs use the shared uv cache; global installs keep a private cache-free env.
    cmd = [uv, "sync", "--project", str(ROOT), "--frozen", "--inexact", "--no-python-downloads"]
    if is_global_install():
        cmd.append("--no-cache")
    cmd.append("--quiet")
    if all_extras or "sensevoice" in extras:
        # Some FunASR dependencies are only distributed as source archives.
        env.update(UV_CONCURRENT_BUILDS="1", MAX_JOBS="1", CMAKE_BUILD_PARALLEL_LEVEL="1")
    else:
        cmd.append("--no-build")
    if offline:
        cmd.append("--offline")
    if all_extras:
        cmd.append("--all-extras")
    else:
        for extra in extras:
            cmd += ["--extra", extra]
    result = subprocess.run(cmd, env=env)
    if result.returncode:
        raise SystemExit(result.returncode)
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        raise SystemExit("uv did not create the skill interpreter")
    return python, env


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--offline", action="store_true", help="forbid fetching dependencies")
    ap.add_argument("--all-extras", action="store_true", help="include optional libraries (no model downloads)")
    ap.add_argument("tool", choices=("setup", *TOOLS))
    ap.add_argument("args", nargs=argparse.REMAINDER, help="tool arguments or groups to preinstall with setup")
    args = ap.parse_args()
    if args.tool == "setup":
        if args.args and (args.all_extras or any(name.startswith("-") for name in args.args)):
            ap.error("use setup [GROUP ...] or --all-extras setup")
        python, _ = prepare(args.args, offline=args.offline, all_extras=args.all_extras)
        print(f"ready={python}")
        return 0
    if args.tool == "transcribe":
        import transcribe
        return transcribe.main(args.args, offline=args.offline, prepare=partial(prepare, all_extras=args.all_extras))
    if args.tool == "comments":
        import comments
        return comments.main(args.args, offline=args.offline)
    extras = needed_extras(args.tool, args.args)
    script = ROOT / "scripts" / (args.tool + ".py")
    if not extras and not args.all_extras:
        return subprocess.run([sys.executable, "-B", str(script), *args.args]).returncode
    python, env = prepare(extras, offline=args.offline, all_extras=args.all_extras)
    return subprocess.run([str(python), str(script), *args.args], env=env).returncode


if __name__ == "__main__":
    sys.exit(main())
