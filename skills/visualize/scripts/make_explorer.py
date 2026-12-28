#!/usr/bin/env python3
"""Build a local time-series explorer from a rectangular CSV. No external scripts."""
from __future__ import annotations

import argparse
import csv
import datetime
import json
import math
import subprocess
import sys
from pathlib import Path


def read_table(path: Path, date_field: str, numeric: list[str], fields: list[str], allow_null=True):
    """Return header, rows. Preserve a blank reading as missing, never as zero."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, strict=True)
        headers = [h.strip() for h in next(reader, [])]
        if not headers or "" in headers or len(set(headers)) != len(headers):
            raise ValueError("CSV requires unique non-empty column names")
        missing = [h for h in dict.fromkeys([date_field, *numeric, *fields]) if h not in headers]
        if missing:
            raise ValueError("CSV columns missing: " + ", ".join(missing))
        if date_field in numeric or set(fields) & set(numeric):
            raise ValueError("dates and categorical fields cannot be numeric measures")
        rows = []
        for row in reader:
            n = reader.line_num
            if not row:
                continue
            if len(row) != len(headers):
                raise ValueError(f"line {n} has {len(row)} columns, expected {len(headers)}")
            values = dict(zip(headers, (v.strip() for v in row)))
            raw = values[date_field]
            try:
                values[date_field] = datetime.date.fromisoformat(raw).isoformat()
            except ValueError:
                raise ValueError(f"line {n}, {date_field}: expected ISO date YYYY-MM-DD") from None
            for key in numeric:
                raw = values[key]
                if not raw and allow_null:
                    values[key] = None
                    continue
                try:
                    value = float(raw)
                except ValueError:
                    raise ValueError(f"line {n}, {key}: invalid number") from None
                if not math.isfinite(value) or abs(value) > 2**53 - 1:
                    raise ValueError(f"line {n}, {key}: out of range")
                values[key] = int(value) if value.is_integer() else value
            rows.append(values)
        if not rows:
            raise ValueError("no rows")
        return headers, rows


def safe_json(data):
    # HTML script-text parsing recognizes end tags even in quoted JSON.
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")


def write_fragment(output, source, input_path):
    if len(source.encode("utf-8")) > 1_000_000:
        raise ValueError("fragment exceeds 1 MB, aggregate or narrow the CSV first")
    if output.is_symlink() or output.resolve() == input_path.resolve():
        raise ValueError("choose a separate output path")
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_text(source, encoding="utf-8")
    print(f"fragment: {output.resolve()}")


def pairs(items):
    result = {}
    for item in items:
        key, sep, value = item.partition("=")
        if not sep or not key or not value:
            raise ValueError(f"expected FIELD=TEXT, got {item}")
        result[key] = value
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--auto-dir", action="store_true", help="choose a new project or Pi session path for a bare filename")
    parser.add_argument("--date", default="date", help="column containing ISO calendar dates")
    parser.add_argument("--trend", required=True, help="column summed by day")
    parser.add_argument("--sum", nargs="+", action="extend", default=[], help="numeric columns for totals (defaults to trend)")
    parser.add_argument("--count", nargs="+", action="extend", default=[], help="count non-blank readings in these numeric columns")
    parser.add_argument("--filter", nargs="+", action="extend", default=[], help="categorical filter columns")
    parser.add_argument("--label", nargs="+", action="extend", default=[], help="column labels, e.g. units=數量")
    parser.add_argument("--unit", nargs="+", action="extend", default=[], help="measure suffixes, e.g. mass=kg")
    parser.add_argument("--title", default="")
    parser.add_argument("--lang", choices=["zh-Hant", "zh-CN", "en"], default="zh-Hant")
    parser.add_argument("--standalone", action="store_true", help="output a complete HTML page and its editable fragment")
    parser.add_argument("--verify", action="store_true", help="also verify the page in a browser (implies --standalone)")
    args = parser.parse_args()
    try:
        if args.auto_dir:
            if not args.standalone and not args.verify:
                parser.error("--auto-dir requires --standalone or --verify")
            if sys.flags.safe_path:
                sys.path.insert(0, str(Path(__file__).resolve().parent))
            try:
                from render import auto_destination
            finally:
                if sys.flags.safe_path:
                    sys.path.pop(0)
            args.out = auto_destination(args.out)
        labels, units = pairs(args.label), pairs(args.unit)
        totals = list(dict.fromkeys(args.sum or [args.trend]))
        args.count = list(dict.fromkeys(args.count))
        args.filter = list(dict.fromkeys(args.filter))
        numeric = list(dict.fromkeys([args.trend, *totals, *args.count]))
        headers, rows = read_table(args.csv, args.date, numeric, args.filter)
        for key in [*labels, *units]:
            if key not in headers:
                raise ValueError(f"unknown field {key}")
        # A portable HTML file should not carry unrelated CSV columns.
        selected = {args.date, *numeric, *args.filter}
        headers = [h for h in headers if h in selected]
        idx = headers.index
        cfg = dict(title=args.title, lang=args.lang, date=idx(args.date), trend=idx(args.trend),
                   totals=list(map(idx, totals)), counts=list(map(idx, args.count)),
                   filters=list(map(idx, args.filter)), labels=[labels.get(k, k) for k in headers],
                   units=[units.get(k, "") for k in headers], data=[[r[k] for k in headers] for r in rows])
        template = (Path(__file__).resolve().parents[1] / "templates/explorer.html").read_text(encoding="utf-8")
        source = template.replace("/*LANG*/", args.lang, 1).replace("/*DATA*/null", safe_json(cfg), 1)
        whole = args.standalone or args.verify
        fragment = args.out.with_suffix(".fragment.html") if whole else args.out
        if whole and (args.out.resolve() in (args.csv.resolve(), fragment.resolve()) or args.out.is_symlink()):
            raise ValueError("choose a separate output path")
        write_fragment(fragment, source, args.csv)
        if whole:
            command = [sys.executable, str(Path(__file__).with_name("render.py")), str(fragment), str(args.out),
                       "--title", args.title or labels.get(args.trend, args.trend), "--lang", args.lang]
            if args.verify:
                command.append("--verify")
            result = subprocess.run(command)
            if result.returncode:
                return result.returncode
        print(f"{len(rows)} rows, ISO dates, sum by day, blank numeric values ignored")
    except (ValueError, OSError, csv.Error) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
