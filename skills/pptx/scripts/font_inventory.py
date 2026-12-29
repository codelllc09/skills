"""Read font family names and, where available, Unicode coverage without installing fonts."""
from bisect import bisect_right
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def key(name):
    return " ".join(name.strip().removeprefix("@").casefold().split())


def inventory():
    if sys.platform == "win32":
        shell = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
        script = """$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Drawing
[System.Drawing.FontFamily]::Families | ForEach-Object { $_.GetName(1033) + ',' + $_.Name }"""
        command = [str(shell), "-NoProfile", "-NonInteractive", "-Command", script]
    else:
        command = ["fc-list", "-f", "%{family}\\t%{charset}\\n"]
    try:
        raw = subprocess.check_output(command, encoding="utf-8-sig", timeout=20,
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except FileNotFoundError:
        raise ValueError("font inventory unavailable; pass --target from the playback device") from None
    families, aliases, coverage = set(), {}, {}
    for line in raw.splitlines():
        names, _, charset = line.partition("\t")
        first, *others = names.split(",")
        if not first or first.startswith("@"):
            continue
        families.add(first)
        for name in others:
            if key(name) and key(name) != key(first):
                aliases.setdefault(name, first)
        if charset:
            coverage.setdefault(first, set()).update(charset.split())
    if not families:
        raise ValueError("empty system font inventory")
    return dict(platform=sys.platform, families=sorted(families),
                aliases={a: b for a, b in sorted(aliases.items()) if a not in families},
                coverage={k: " ".join(sorted(v)) for k, v in sorted(coverage.items())})


def read_inventory(path):
    data = json.loads(path.read_text(encoding="utf-8-sig")) if path else inventory()
    if isinstance(data, list):
        data = {"families": data}
    if not isinstance(data, dict) or not isinstance(data.get("families"), list):
        raise ValueError("expected an array of families or an exported font inventory")
    if not all(isinstance(f, str) and key(f) for f in data["families"]):
        raise ValueError("invalid font family name")
    names = {key(f): f for f in data["families"]}
    aliases, coverage = data.get("aliases", {}), data.get("coverage", {})
    for field in (aliases, coverage):
        if not isinstance(field, dict) or not all(isinstance(v, str) for v in field.values()):
            raise ValueError("invalid font aliases or coverage")
    for alias, family in aliases.items():
        if key(family) not in names:
            raise ValueError("alias refers to an unknown family")
        names.setdefault(key(alias), names[key(family)])
    for local, english in (("宋体", "SimSun"), ("微软雅黑", "Microsoft YaHei")):
        for a, b in ((local, english), (english, local)):
            if key(a) in names:
                names.setdefault(key(b), names[key(a)])
    return names, {key(f): v for f, v in coverage.items()}


@lru_cache(maxsize=128)
def intervals(charset):
    # Merge style ranges without expanding the Unicode code space.
    pairs = []
    for word in charset.split():
        if not re.fullmatch(r"[0-9a-fA-F]{1,6}(?:-[0-9a-fA-F]{1,6})?", word):
            raise ValueError("invalid font coverage")
        lo, _, hi = word.partition("-")
        a, b = int(lo, 16), int(hi or lo, 16)
        if not 0 <= a <= b <= 0x10FFFF:
            raise ValueError("invalid font coverage range")
        pairs.append((a, b))
    starts, ends = [], []
    for a, b in sorted(pairs):
        if ends and ends[-1]+1 >= a:
            ends[-1] = max(ends[-1], b)
        else:
            starts.append(a)
            ends.append(b)
    return starts, ends


def missing_glyphs(chars, charset):
    starts, ends = intervals(charset)
    for c in sorted(chars):
        n = ord(c)
        i = bisect_right(starts, n)-1
        if i < 0 or ends[i] < n:
            yield f"U+{n:04X}"
