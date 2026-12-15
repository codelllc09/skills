#!/usr/bin/env python3
"""Set up this skill's private uv project and run an analysis from the caller's directory."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ("media_probe", "frame_sheet", "review", "clip_view", "audio_signal", "listen", "enhance",
         "geometry", "track", "motion_trace", "traj_render", "ablate", "cotracker_track")


def needed_extra(tool, args):
    if tool == "listen" and args and args[0] in ("speech", "events"):
        return args[0]
    if tool == "enhance" and "--ocr" in args:
        return "ocr"
    if tool == "track" and args[:1] == ["phase"]:
        method = argparse.ArgumentParser(add_help=False)
        method.add_argument("--method", default="cv2")
        if method.parse_known_args(args)[0].method in ("skimage", "auto"):
            return "phase"
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--offline", action="store_true", help="forbid fetching dependencies")
    ap.add_argument("--all-extras", action="store_true", help="include optional libraries (no model downloads)")
    ap.add_argument("tool", choices=("setup", *TOOLS))
    ap.add_argument("args", nargs=argparse.REMAINDER)
    args = ap.parse_args()
    if args.tool == "setup" and args.args:
        ap.error("setup options go before the tool name")
    uv = shutil.which("uv")
    if not uv:
        ap.error("uv is required for setup. See SKILL.md for offline alternatives.")
    venv = ROOT / ".venv"
    if venv.is_symlink() or venv.resolve().parent != ROOT:
        ap.error("refusing to sync an external virtual environment")
    env = os.environ.copy()
    for key in ("VIRTUAL_ENV", "CONDA_PREFIX", "PYTHONPATH", "PYTHONHOME", "UV_PYTHON", "UV_ACTIVE"):
        env.pop(key, None)
    env.update(UV_PROJECT_ENVIRONMENT=str(venv), UV_CONCURRENT_DOWNLOADS="2", UV_CONCURRENT_INSTALLS="1",
               MPLCONFIGDIR=str(ROOT / ".cache" / "matplotlib"), PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
    cmd = [uv, "sync", "--project", str(ROOT), "--frozen", "--inexact", "--no-python-downloads",
           "--no-build", "--no-cache", "--quiet"]
    if args.offline:
        cmd.append("--offline")
    extra = needed_extra(args.tool, args.args)
    if args.all_extras:
        cmd.append("--all-extras")
    elif extra:
        cmd += ["--extra", extra]
    result = subprocess.run(cmd, env=env)
    if result.returncode:
        return result.returncode
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        ap.error("uv did not create the skill interpreter")
    if args.tool == "setup":
        print(f"ready={python}")
        return 0
    script = ROOT / "scripts" / (args.tool + ".py")
    return subprocess.run([str(python), str(script), *args.args], env=env).returncode


if __name__ == "__main__":
    sys.exit(main())
