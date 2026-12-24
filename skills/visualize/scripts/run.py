#!/usr/bin/env python3
"""Run a figure script or export diagram HTML to PNG from the caller's directory."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
EXPORT_PNG = ROOT / "scripts" / "export_png.py"
GLOBAL_SKILL_DIRS = ((".agents", "skills"), (".pi", "agent", "skills"))


def is_global_install():
    try:
        home = Path.home()
    except RuntimeError:
        return False
    parent = ROOT.parent.resolve()
    return any(parent == home.joinpath(*parts).resolve() for parts in GLOBAL_SKILL_DIRS)


def prepare(extras, offline):
    uv = shutil.which("uv")
    if not uv:
        raise SystemExit("uv is required for figure and PNG dependencies. See SKILL.md.")
    venv = ROOT / ".venv"
    if venv.is_symlink() or venv.resolve().parent != ROOT:
        raise SystemExit("refusing to sync an external virtual environment")
    env = os.environ.copy()
    for key in ("VIRTUAL_ENV", "CONDA_PREFIX", "PYTHONPATH", "PYTHONHOME", "UV_PYTHON", "UV_ACTIVE"):
        env.pop(key, None)
    env.update(UV_PROJECT_ENVIRONMENT=str(venv), UV_CONCURRENT_DOWNLOADS="2", UV_CONCURRENT_INSTALLS="1",
               MPLCONFIGDIR=str(ROOT / ".cache" / "matplotlib"), PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
    # Keep earlier extras when switching between figures and diagrams.
    # Project installs use the shared uv cache; global installs keep a private cache-free env.
    cmd = [uv, "sync", "--project", str(ROOT), "--frozen", "--inexact", "--no-python-downloads",
           "--no-build"]
    if is_global_install():
        cmd.append("--no-cache")
    cmd.append("--quiet")
    if offline:
        cmd.append("--offline")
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="forbid fetching Python dependencies")
    commands = parser.add_subparsers(dest="tool", required=True)
    setup = commands.add_parser("setup", help="prepare Python dependencies without running a script")
    setup.add_argument("groups", nargs="+", choices=("figure", "stats", "parquet", "png"))
    figure = commands.add_parser("figure", help="run a plotting script with optional dependencies")
    figure.add_argument("--stats", action="store_true", help="include statsmodels")
    figure.add_argument("--parquet", action="store_true", help="include pyarrow")
    figure.add_argument("script", type=Path)
    figure.add_argument("args", nargs=argparse.REMAINDER)
    png = commands.add_parser("png", help="export a diagram using Playwright and Chromium")
    png.add_argument("src")
    png.add_argument("out")
    png.add_argument("scale", nargs="?")
    args = parser.parse_args()

    if args.tool == "setup":
        python, _ = prepare(args.groups, args.offline)
        print(python)
        return 0
    if args.tool == "figure":
        if not args.script.is_file():
            figure.error(f"script not found: {args.script}")
        command = [str(args.script.absolute()), *args.args]
        # An explicit interpreter is caller-managed. Never sync into it.
        if os.environ.get("PI_VIS_PY"):
            return subprocess.run([os.environ["PI_VIS_PY"], *command]).returncode
        extras = ["figure"]
        if args.stats:
            extras.append("stats")
        if args.parquet:
            extras.append("parquet")
    else:
        extras = ["png"]
        command = [str(EXPORT_PNG), args.src, args.out]
        if args.scale is not None:
            command.append(args.scale)
    python, env = prepare(extras, args.offline)
    return subprocess.run([str(python), *command], env=env).returncode


if __name__ == "__main__":
    sys.exit(main())
