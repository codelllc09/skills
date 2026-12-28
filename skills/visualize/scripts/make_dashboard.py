#!/usr/bin/env python3
"""Create a dashboard fragment from the bundled starter and a CSV file.

Usage: make_dashboard.py <data.csv> <out.fragment.html> [--title TITLE]
Expected CSV headers: date,region,channel,orders,revenue,refunds.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# -I / -P omit the script directory. Resolve only our bundled helper.
if sys.flags.safe_path:
    sys.path.insert(0, str(ROOT / "scripts"))
try:
    from make_explorer import read_table, safe_json, write_fragment
finally:
    if sys.flags.safe_path:
        sys.path.pop(0)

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
    try:
        _, rows = read_table(args.csv, "date", ["orders", "revenue", "refunds"], ["region", "channel"], allow_null=False)
    except (ValueError, OSError, csv.Error) as exc:
        parser.error(str(exc))
    # Fields outside the dashboard schema are not included in the exported page.
    data = safe_json([{k: r[k] for k in REQUIRED} for r in rows])
    template = TEMPLATE.read_text(encoding="utf-8")
    block = '<script id="viz-data" type="application/json">\n' + data + "\n</script>"
    if not DATA_RE.search(template):
        print("error: template has no #viz-data block", file=sys.stderr)
        return 2
    result = DATA_RE.sub(lambda _m: block, template, count=1)
    if args.title:
        import html
        title = html.escape(args.title, quote=False)
        result = result.replace("<h1>销售仪表板</h1>", f"<h1>{title}</h1>", 1)
    try:
        write_fragment(args.out, result, args.csv)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print('next: render.py <fragment> <page.html> --verify')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
