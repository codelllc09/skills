#!/usr/bin/env python3
"""Export a diagram HTML to PNG, or smoke-check a rendered page, with on-demand Playwright dependencies."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
EXPORT_PNG = ROOT / "scripts" / "export_png.py"
CHECK_PAGE = ROOT / "scripts" / "check_page.py"
GLOBAL_SKILL_DIRS = ((".agents", "skills"), (".pi", "agent", "skills"))


def is_global_install():
    try:
        home = Path.home()
    except RuntimeError:
        return False
    parent = ROOT.parent.resolve()
    return any(parent == home.joinpath(*parts).resolve() for parts in GLOBAL_SKILL_DIRS)


def prepare(offline):
    uv = shutil.which("uv")
    if not uv:
        raise SystemExit("uv is required for the PNG exporter. See SKILL.md.")
    venv = ROOT / ".venv"
    if venv.is_symlink() or venv.resolve().parent != ROOT:
        raise SystemExit("refusing to sync an external virtual environment")
    env = os.environ.copy()
    for key in ("VIRTUAL_ENV", "CONDA_PREFIX", "PYTHONPATH", "PYTHONHOME", "UV_PYTHON", "UV_ACTIVE"):
        env.pop(key, None)
    env.update(UV_PROJECT_ENVIRONMENT=str(venv), UV_CONCURRENT_DOWNLOADS="2", UV_CONCURRENT_INSTALLS="1",
               PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
    # Project installs use the shared uv cache; global installs keep a private cache-free env.
    cmd = [uv, "sync", "--project", str(ROOT), "--frozen", "--inexact", "--no-python-downloads",
           "--no-build", "--extra", "png"]
    if is_global_install():
        cmd.append("--no-cache")
    cmd.append("--quiet")
    if offline:
        cmd.append("--offline")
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
    commands.add_parser("setup", help="prepare Python dependencies without running a browser")
    png = commands.add_parser("png", help="export a diagram using Playwright and Chromium")
    png.add_argument("src")
    png.add_argument("out")
    png.add_argument("scale", nargs="?")
    scope=png.add_mutually_exclusive_group()
    scope.add_argument("--selector", help="CSS selector for a specific SVG")
    scope.add_argument("--page", action="store_true", help="capture the full HTML page")
    png.add_argument("--width", type=int, help="set the page width in CSS pixels (320 to 2560)")
    png.add_argument("--dark", action="store_true", help="use dark mode")
    check = commands.add_parser("check", help="smoke-check a rendered HTML page (console, 360px overflow, light/dark)")
    check.add_argument("html")
    check.add_argument("--offline", dest="local_page", action="store_true", help="check an existing page without external resources")
    check.add_argument("--test", help="offline JS function for browser assertions")
    check.add_argument("--one-page", action="store_true", help="check single-sheet printing offline")
    check.add_argument("--shots", help="save viewport screenshots in a directory")
    check.add_argument("--png", action="store_true", help="also save a PNG of the initial page")
    args = parser.parse_args()

    python, env = prepare(args.offline)
    if args.tool == "setup":
        print(python)
        return 0
    if args.tool == "check":
        command = [str(CHECK_PAGE), args.html]
        if args.local_page:
            command.append("--offline")
        if args.one_page:
            command.append("--one-page")
        if args.test is not None:
            command.extend(["--test",args.test])
        if args.shots:
            command.extend(["--shots",args.shots])
        if args.png:
            command.append("--png")
    else:
        command = [str(EXPORT_PNG), args.src, args.out]
        if args.scale is not None:
            command.append(args.scale)
        if args.selector:
            command.extend(["--selector",args.selector])
        if args.page:
            command.append("--page")
        if args.width is not None:
            command.extend(["--width",str(args.width)])
        if args.dark:
            command.append("--dark")
    return subprocess.run([str(python), *command], env=env).returncode


if __name__ == "__main__":
    sys.exit(main())
