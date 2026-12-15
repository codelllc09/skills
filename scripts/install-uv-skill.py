#!/usr/bin/env python3
"""Copy only skill files. The launcher prepares the environment on first use."""
import argparse
import os
from pathlib import Path
import shutil
import tempfile


def install(source, dest):
    source = source.resolve(strict=True)
    if dest.is_symlink() or dest.resolve() == source:
        raise ValueError("destination must be an independent skill directory")
    dest = dest.resolve()
    required = ("pyproject.toml", "uv.lock", "scripts/run.py", "SKILL.md")
    for rel in required:
        if not (source / rel).is_file():
            raise ValueError(f"missing {rel}")
    files = [f for pattern in ("pyproject.toml", "uv.lock", ".gitignore", "scripts/*.py",
                               "references/*.md", "agents/*.yaml", "sensevoice/pyproject.toml",
                               "sensevoice/uv.lock", "SKILL.md") for f in source.glob(pattern)]
    for f in files:
        target = dest / f.relative_to(source)
        if f.is_symlink() or not f.resolve().is_relative_to(source) or not target.resolve().is_relative_to(dest):
            raise ValueError(f"unexpected link: {f.name}")
    for f in files:
        target = dest / f.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
            name = Path(tmp.name)
        try:
            shutil.copy2(f, name)
            os.replace(name, target)
        finally:
            name.unlink(missing_ok=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path)
    ap.add_argument("dest", type=Path)
    args = ap.parse_args()
    try:
        install(args.source, args.dest)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    main()
