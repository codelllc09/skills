#!/usr/bin/env python3
"""Create a dashboard fragment from the bundled starter and a CSV file.

Usage: make_dashboard.py <data.csv> <out.fragment.html> [--title TITLE]
Expected CSV headers: date,region,channel,orders,revenue,refunds.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "templates" / "dashboard.html"
REQUIRED = ("date", "region", "channel", "orders", "revenue", "refunds")
DATA_RE = re.compile(r'<script id="viz-data"[^>]*>.*?</script>', re.S)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--title", help="replace the dashboard H1 heading")
    args = parser.parse_args()
    if not args.csv.is_file():
        print(f"error: csv not found: {args.csv}", file=sys.stderr)
        return 2
    if not TEMPLATE.is_file():
        print(f"error: template missing: {TEMPLATE}", file=sys.stderr)
        return 2
    data = args.csv.read_text(encoding="utf-8-sig").strip()
    if not data:
        print("error: csv is empty", file=sys.stderr)
        return 2
    header = [h.strip() for h in data.splitlines()[0].split(",")]
    missing = [h for h in REQUIRED if h not in header]
    if missing:
        print(
            "error: CSV columns missing: " + ", ".join(missing) + "\n"
            "expected headers: " + ",".join(REQUIRED) + "\n"
            "rename columns or adapt templates/dashboard.html (parseRows and field names)",
            file=sys.stderr,
        )
        return 2
    template = TEMPLATE.read_text(encoding="utf-8")
    block = '<script id="viz-data" type="text/plain">\n' + data + "\n</script>"
    if not DATA_RE.search(template):
        print("error: template has no #viz-data block", file=sys.stderr)
        return 2
    result = DATA_RE.sub(lambda _m: block, template, count=1)
    if args.title:
        import html
        title = html.escape(args.title, quote=False)
        result = result.replace("<h1>销售仪表板</h1>", f"<h1>{title}</h1>", 1)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(result, encoding="utf-8")
    print(f"fragment: {args.out.resolve()}")
    print("next: python3 \"<skill-dir>/scripts/render.py\" fragment out.html && python3 \"<skill-dir>/scripts/run.py\" check out.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
