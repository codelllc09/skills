#!/usr/bin/env python3
"""Render an HTML fragment as a standalone visualization page (runtime CSS/JS inlined).

Usage: render.py <fragment.html|-> [destination.html] [--kind KIND | --app] [--title T] [--verify]
       render.py output.html (--line | --bar | --dot | --box | --trend | --matrix | --points | --lookup | --rates) <input.csv|-> [--columns NAME ...] [--verify]
       render.py output.html --series input.csv --columns X GROUP --metric FIELD LABEL UNIT [--metric ...]
       render.py existing.html (--verify | --png) [--test FUNCTION] [--one-page]
Use --png to verify and attach a PNG of the initial view alongside the HTML, replacing any same-name preview.
Only the single-path verification form accepts a complete document. It never rewrites it.
Relative media beside the fragment are inlined as data URIs, up to 32 MB in total.
"""
from __future__ import annotations

import argparse
import base64
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8")
            except Exception:
                pass

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
APP_MARK = "<!-- visualize-app -->"
FIGURE_MODULES = {"analytics": ("box", "interval", "funnel", "dots"), "geo": ("geo",), "linked": ("linked",), "procedures": ("process", "clocks", "requests"), "operations": ("queue", "order")}
KINDS = tuple(k for group in FIGURE_MODULES.values() for k in group) + ("compare", "draws", "stacked", "border", "rates", "seating", "slots", "projection", "angles", "route", "share", "folds", "field", "blend", "walk", "plane", "lineage", "breakdown", "layers", "threshold", "scene", "matchups", "ring", "viewport", "pivot", "sets", "gantt", "line", "sequence", "matrix", "bars", "paired", "bridge", "histogram", "timeline",
         "graph", "flow", "scatter", "regions", "steps", "calendar", "waterfall", "flame", "stack", "form", "pick")
KIND_CHARTS = ("plot", "echarts")
LIBRARIES = ("d3", "plot", "echarts")  # dependency order
FIGURE_PURE_HELPERS = frozenset({"esc", "tone", "num", "signed"})
MAX_FRAGMENT_BYTES = 1_000_000
MAX_MEDIA_BYTES = 32_000_000
MEDIA_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
    ".webp": "image/webp", ".avif": "image/avif", ".bmp": "image/bmp",
    ".ico": "image/x-icon", ".svg": "image/svg+xml",
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm",
    ".ogv": "video/ogg", ".mov": "video/quicktime",
    ".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg",
    ".m4a": "audio/mp4", ".aac": "audio/aac", ".flac": "audio/flac",
}
MEDIA_ATTRIBUTES = {
    "img": {"src"}, "video": {"src", "poster"}, "audio": {"src"},
    "source": {"src"}, "image": {"href", "xlink:href"},
}
MEDIA_ATTR = re.compile(
    r"(?P<lead>\s)(?P<name>src|poster|href|xlink:href)(?P<eq>\s*=\s*)"
    r"(?:(?P<q>[\"'])(?P<quoted>.*?)(?P=q)|(?P<bare>[^\s\"'=<>`]+))",
    re.I | re.S,
)
ALLOWED_ORIGINS = {
    "cdn.jsdelivr.net", "unpkg.com", "cdnjs.cloudflare.com", "esm.sh",
    "fonts.googleapis.com", "fonts.gstatic.com", "fonts.bunny.net",
}
CSP = (
    "default-src 'none'; "
    "script-src 'unsafe-inline' 'unsafe-eval' 'wasm-unsafe-eval' "
    "https://cdn.jsdelivr.net https://unpkg.com https://cdnjs.cloudflare.com https://esm.sh; "
    "style-src 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com "
    "https://cdnjs.cloudflare.com https://esm.sh https://fonts.googleapis.com; "
    "img-src data: blob: https:; media-src data: blob: https:; "
    "font-src data: https://cdn.jsdelivr.net https://unpkg.com "
    "https://fonts.gstatic.com https://fonts.googleapis.com https://fonts.bunny.net; "
    "connect-src https://cdn.jsdelivr.net https://unpkg.com https://cdnjs.cloudflare.com https://esm.sh blob: data:; "
    "worker-src blob:; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"
)
VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
}
INERT_TAGS = {"template", "noscript", "title", "textarea"}
DOC_RE = re.compile(r"<!doctype|<html\b|<head\b|<body\b", re.I)


def auto_destination(filename: Path) -> Path:
    """Apply the regular Pi save location to a new, unspecific destination only."""
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*\.html", str(filename)):
        raise ValueError("--auto-dir needs a name like chart.html, without a directory")
    cwd = Path.cwd()
    project = any((cwd / p).is_file() for p in ("package.json", "pyproject.toml", "Cargo.toml", "go.mod"))
    project = project or any((p / ".git").exists() for p in (cwd, *cwd.parents))
    if project:
        folder = cwd / "visualizations"
    else:
        root = Path.home() / "Documents" / "visualizations"
        if root.is_symlink():
            raise ValueError("choose an explicit destination for a symlinked visualization directory")
        session = os.environ.get("PI_SESSION_ID", "")[:8]
        suffix = "." + session if re.fullmatch(r"[a-zA-Z0-9_-]{8}", session) else ""
        existing = []
        if suffix and root.is_dir():
            existing = sorted(p for p in root.glob("????-??-??_*" + suffix)
                              if p.is_dir() and not p.is_symlink())
        folder = existing[0] if existing else root / (date.today().isoformat() + "_" + filename.stem + suffix)
    if folder.is_symlink():
        raise ValueError("choose an explicit destination for a symlinked visualization directory")
    dest = folder / filename
    # Matching names can belong to previous turns. Only explicit paths allow overwrites.
    i = 1
    while any(p.is_symlink() or p.exists() for p in (dest, dest.with_suffix(".fragment.html"))):
        i += 1
        dest = folder / f"{filename.stem}-{i}.html"
    return dest


class FragmentCheck(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.errors: list[str] = []
        self.ids: list[str] = []
        self.scripts: list[dict] = []
        self.external: list[str] = []
        self.stack: list[str] = []
        self.inert = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag in INERT_TAGS:
            self.inert += 1
        if tag in ("html", "head", "body"):
            self.errors.append(f"fragment must not contain <{tag}>")
        if "id" in attributes and attributes["id"]:
            self.ids.append(attributes["id"])
        for attr in ("src", "href"):
            value = (attributes.get(attr) or "").strip()
            if re.match(r"^https?://", value):
                self.external.append(value)
        if tag == "script":
            script = {
                "attrs": attributes,
                "source": "",
                "inert": self.inert > 0,
                "js": (attributes.get("type") or "").strip().lower() in (
                    "", "module", "text/javascript", "application/javascript", "text/ecmascript",
                ),
            }
            self.scripts.append(script)
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS and self.stack and self.stack[-1] == tag:
            self.stack.pop()

    def handle_endtag(self, tag):
        if tag in INERT_TAGS and self.inert:
            self.inert -= 1
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i] == tag:
                del self.stack[i:]
                break

    def handle_decl(self, decl):
        if decl.lower().startswith("doctype"):
            self.errors.append("fragment must not contain a doctype")

    def handle_data(self, data):
        if self.stack and self.stack[-1] == "script" and self.scripts:
            self.scripts[-1]["source"] += data


def read_fragment(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise SystemExit(f"fragment must be a regular file: {path}")
    if path.stat().st_size > MAX_FRAGMENT_BYTES:
        raise SystemExit("fragment exceeds 1 MB")
    source = path.read_text(encoding="utf-8")
    if DOC_RE.search(source):
        raise SystemExit("fragment must not contain doctype/html/head/body; "
                         "--check expects the source .fragment.html, use --verify to check a rendered HTML page")
    return source


class MediaEmbedder(HTMLParser):
    """Collect local media references so rendering can inline them as data URIs."""

    def __init__(self, source: str, base: Path) -> None:
        super().__init__(convert_charrefs=False)
        self.base = base.resolve()
        self.edits: list[tuple[int, int, str]] = []
        self.cache: dict[Path, str] = {}
        self.total = 0
        self.offsets = [0]
        for line in source.splitlines(keepends=True):
            self.offsets.append(self.offsets[-1] + len(line))

    def embed(self, value: str) -> str | None:
        if not value or value.startswith(("#", "//")):
            return None
        parts = urlsplit(value)
        if parts.scheme or parts.netloc:
            return None
        relative = unquote(parts.path)
        if not relative:
            return None
        target = (self.base / relative).resolve()
        if target != self.base and self.base not in target.parents:
            raise ValueError(f"media must stay inside the fragment directory: {value}")
        mime = MEDIA_TYPES.get(target.suffix.lower())
        if not mime:
            raise ValueError(f"unsupported media type: {value}")
        if not target.is_file():
            raise ValueError(f"media file not found: {value}")
        uri = self.cache.get(target)
        if uri is None:
            if target.stat().st_size > MAX_MEDIA_BYTES:
                raise ValueError(f"embedded media exceeds {MAX_MEDIA_BYTES // 1_000_000} MB")
            uri = f"data:{mime};base64,{base64.b64encode(target.read_bytes()).decode('ascii')}"
            self.cache[target] = uri
        self.total += len(uri)
        if self.total > MAX_MEDIA_BYTES:
            raise ValueError(f"embedded media exceeds {MAX_MEDIA_BYTES // 1_000_000} MB")
        return uri

    def handle_starttag(self, tag, attrs):
        allowed = MEDIA_ATTRIBUTES.get(tag.lower())
        text = self.get_starttag_text()
        if not allowed or not text:
            return

        def replace(match):
            if match.group("name").lower() not in allowed:
                return match.group(0)
            value = match.group("quoted") if match.group("quoted") is not None else match.group("bare")
            uri = self.embed(html.unescape(value).strip())
            if uri is None:
                return match.group(0)
            quote = match.group("q") or '"'
            return f'{match.group("lead")}{match.group("name")}{match.group("eq")}{quote}{uri}{quote}'

        updated = MEDIA_ATTR.sub(replace, text)
        if updated != text:
            line, column = self.getpos()
            start = self.offsets[line - 1] + column
            self.edits.append((start, start + len(text), updated))


def embed_media(source: str, base: Path) -> str:
    """Inline fragment-local media; external, data and blob URLs stay untouched."""
    parser = MediaEmbedder(source, base)
    parser.feed(source)
    parser.close()
    for start, end, value in reversed(parser.edits):
        source = source[:start] + value + source[end:]
    return source


def embedded_data(name: str, data) -> str:
    import json
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    blob = json.dumps(payload, ensure_ascii=False)
    for c in "<>&\u2028\u2029":
        blob = blob.replace(c, f"\\u{ord(c):04x}")
    return f"const {name}=JSON.parse({blob});\n"


def csv_records(path: Path, columns: list[str] | None = None, *, allow_stdin=False, where=None) -> tuple[list[str], list[dict[str, str]]]:
    """Read only named fields, preserving original column order and strings."""
    import csv
    if allow_stdin and path==Path("-"):
        import io
        if sys.stdin.isatty():
            raise ValueError("pipe a CSV with headers into stdin or supply a CSV path")
        payload = sys.stdin.buffer.read(MAX_FRAGMENT_BYTES+1)
        if len(payload)>MAX_FRAGMENT_BYTES:
            raise ValueError("CSV input exceeds 1 MB")
        stream = io.StringIO(payload.decode("utf-8-sig"), newline="")
    else:
        if not path.is_file() or path.stat().st_size > MAX_FRAGMENT_BYTES:
            raise ValueError("--csv requires a regular UTF-8 file no larger than 1 MB")
        stream = path.open(encoding="utf-8-sig", newline="")
    try:
        with stream as file:
            reader = csv.reader(file, strict=True)
            head = next(reader, [])
            if not head or not all(c.strip() for c in head) or len(set(head)) != len(head):
                raise ValueError("--csv requires unique, nonempty headings")
            fields = head if columns is None else list(dict.fromkeys(columns))
            if not fields or any(k not in head for k in fields):
                raise ValueError("--columns must name columns present in the CSV")
            if any(k not in head for k, _ in where or ()):
                raise ValueError("--where requires existing CSV headings")
            checks = [(head.index(k), wanted) for k, wanted in where or ()]
            offsets = [head.index(k) for k in fields]
            data = []
            size = 0
            for row in reader:
                if not row:
                    continue
                if len(row) != len(head):
                    raise ValueError(f"--csv wrong field count near line {reader.line_num}")
                if any(row[i] != wanted for i, wanted in checks):
                    continue
                row = [row[k] for k in offsets]
                size += sum(map(len, fields)) + sum(map(len, row)) + 6*len(fields)
                if size > MAX_FRAGMENT_BYTES:
                    raise ValueError("--csv expanded data exceeds 1 MB, use a smaller file")
                data.append(dict(zip(fields, row)))
    except (csv.Error, OSError) as err:
        raise ValueError(f"--csv read failed: {err}") from err
    return fields, data


def embedded_csv(path: Path, columns: list[str] | None = None) -> str:
    """Only data, never executable code from CSV fields."""
    return embedded_data("csvRows", csv_records(path, columns)[1])


def infer_language(text: str) -> str:
    if re.search("[與圖趨線數據價較選擇時開關顯檔階動標註詢區體樣點單種務總級節備錄戶組見範寬調資]", text):
        return "zh-Hant"
    return "zh-CN" if re.search(r"[\u4e00-\u9fff]", text) else "en"


def csv_view(path: Path, columns: list[str] | None, title: str, trend: bool, lang: str | None,
             *, long_fields=None, matrix=False, points_only=False, indexed=False, unit="", source="",
             gap=None, above=None, below=None, rates=False, where=None, agg=None, summary="", filters=None,
             chart=None, mark=None, label=None, by=None, sort=None, every=None, minus=None, metrics=None,
             report=None) -> str:
    """Map CSV fields directly to existing views. No implicit fill, aggregation or rebasing."""
    import math
    def tr(hant, hans, en):
        return en if lang == "en" else hans if lang in ("zh-CN", "zh-Hans") else hant

    if every is not None and (every not in ("day","month") or not (trend or chart in ("line","series"))):
        raise ValueError("--every day|month requires --line, --series or --trend")
    if long_fields and (columns or len(long_fields)!=3 or len(set(long_fields))!=3):
        raise ValueError("--long needs three distinct fields, without --columns")
    if metrics and chart != "series":
        raise ValueError("--metric requires --series")
    if chart == "series":
        if not columns or len(columns) != 2 or not metrics or long_fields:
            raise ValueError("--series needs --columns X GROUP and one or more --metric FIELD LABEL UNIT")
        fields = [*columns, *(field for field, _, _ in metrics)]
        labels = {name.strip() for _, name, _ in metrics}
        if len(set(fields)) != len(fields) or len(labels) != len(metrics) or "" in labels:
            raise ValueError("--series needs distinct columns and unique, nonempty metric labels")
        if unit or mark not in (None, "max"):
            raise ValueError("--series marks the maximum automatically. Set units with --metric FIELD LABEL UNIT")
        long_fields = fields
        lang = lang or infer_language(title + "".join(labels))
    if (indexed or any(z is not None for z in (gap, above, below))) and not trend:
        raise ValueError("--index, --gap, --above and --below require --trend")
    if gap is not None and (not math.isfinite(gap) or gap<=0):
        raise ValueError("--gap must be positive")
    if above is not None or below is not None:
        if indexed or (above is not None and below is not None):
            raise ValueError("choose one of --index, --above or --below")
        threshold = above if above is not None else below
        if not math.isfinite(threshold):
            raise ValueError("threshold must be finite")
    if long_fields and not (trend or matrix or chart in ("line","series")):
        raise ValueError("--long requires --line, --trend or --matrix")
    if unit and not (trend or matrix or chart):
        raise ValueError("--unit requires --line, --bar, --dot, --box, --trend or --matrix")
    if mark and chart not in ("line", "dot", "bar", "series"):
        raise ValueError("use --mark with --line, --bar or --dot")
    if chart == "bar" and mark not in (None, "min", "max"):
        raise ValueError("--bar highlights min or max, including ties")
    if mark in ("rise", "drop") and chart != "line":
        raise ValueError("rise and drop compare adjacent readings on --line")
    if sort and not (chart == "bar" or rates):
        raise ValueError("--sort requires --bar or a three-field --rates")
    if (by or label) and chart != "dot":
        raise ValueError("--by and --label require --dot. Use --long for grouped lines")
    if label and not mark:
        raise ValueError("--label requires --mark")
    if agg and ((not long_fields and chart != "bar") or agg not in ("sum","mean","min","max","count")):
        raise ValueError("--agg needs --bar or --long and one of sum, mean, min, max, count")
    if rates and (long_fields or trend or matrix or points_only or chart or
                  (columns and (len(columns) not in (3,4) or len(set(columns)) != len(columns)))):
        raise ValueError("--rates needs three or four distinct fields: row [column] part total")
    if minus is not None and (chart != "bar" or not columns or len(columns)!=2 or
                              not minus or minus in columns or agg == "count"):
        raise ValueError("--minus requires --bar --columns GROUP VALUE --minus DEDUCTION with distinct fields, not --agg count")
    extra = [k for k in (by, label, minus) if k]
    selected = long_fields or (columns + extra if columns else None)
    fields, rows = csv_records(path, selected, allow_stdin=True, where=where)
    if extra:
        if any(k not in fields for k in extra):
            raise ValueError("--by and --label must name CSV columns")
        fields = columns or [k for k in fields if k not in extra]
    if not rows:
        raise ValueError("no matching rows for --where" if where else "empty CSV")
    prefix = '<div id="fig"></div>\n<script type="module">\n'
    def emit(spec, js):
        if summary:
            spec['takeaway'] = summary
        notes = [spec.get('note')]
        if where:
            notes.append(" · ".join(f"{col}={value}" for col,value in where))
        if agg:
            notes.append({"sum":tr("求和","求和","Sum"),"mean":tr("平均","平均","Mean"),
                          "min":tr("最小","最小","Min"),"max":tr("最大","最大","Max"),
                          "count":tr("非空計數","非空计数","Count present")}[agg])
        if source:
            notes.append(tr('來源','来源','Source')+" · "+source)
        if any(notes):
            spec['note'] = " · ".join(filter(None,notes))
        if metrics:
            template = (ROOT / "templates" / "app-starter.html").read_text(encoding="utf-8")
            before, rest = template.split("/* @series:start */", 1)
            _, after = rest.split("/* @series:end */", 1)
            # Keep the language across edits. The template includes strings for all three locales.
            before = before.replace('<section id="app-line">', f'<section id="app-line" data-viz-lang="{lang}">')
            return APP_MARK + "\n" + before + embedded_data("source", spec) + after
        return prefix + embedded_data("source", spec) + js + '\n</script>\n'

    if not (chart or trend or matrix or points_only or rates):
        data = {"title": title, "fields": fields, "rows": [[r[k] for k in fields] for r in rows]}
        prefix = f'<div id="fig" data-viz-lookup="{len(rows)}"></div>\n<script type="module">\n'
        facet = "true"
        if filters:
            if any(k not in fields for k in filters):
                raise ValueError("--filter must name visible --lookup columns")
            # Pass only column indices to the existing table, never header text as code.
            facet = str([fields.index(k) for k in dict.fromkeys(filters)])
        return emit(data, 'Viz.scene({title:source.title,note:source.note,takeaway:source.takeaway,draw(_,ui){ui.table(source.fields,source.rows,'
                          '{search:true,filters:' + facet + ',sort:true,pageSize:30})}},"#fig");')

    pattern = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
    def number(text):
        if not pattern.fullmatch(text):
            raise ValueError("select numeric series with --columns or --long (empty cells mean missing)")
        value = float(text)
        if not math.isfinite(value):
            raise ValueError("invalid numeric range")
        return value

    def aggregate(groups):
        import statistics
        f = {"sum":math.fsum, "mean":statistics.mean, "min":min, "max":max, "count":len}[agg]
        try:
            return {k: f(v) if v or agg == "count" else None for k,v in groups.items()}
        except OverflowError as err:
            raise ValueError("aggregate exceeds numeric range") from err

    def sorted_points(points):
        if sort:
            points.sort(key=lambda p: (p["y"] is None, (p["y"] or 0) * (-1 if sort == "desc" else 1)))
        return points

    if chart in ("bar", "dot", "box"):
        if len(fields) != 2 or fields[0] == fields[1]:
            raise ValueError(f"--{chart} requires two fields. Use --columns X Y")
        x, y = fields
        points, categories, groups, batches = [], set(), set(), {}
        for r in rows:
            a, b = r[x].strip(), r[y].strip()
            if not a:
                raise ValueError(f"--{chart} needs nonempty positions")
            if minus is not None:
                from decimal import Decimal
                deduction = r[minus].strip()
                if not b or not deduction:
                    raise ValueError("--minus needs both readings on every selected row. Resolve blanks explicitly")
                number(b)
                number(deduction)
                b = str(Decimal(b)-Decimal(deduction))
            if agg:
                entries = batches.setdefault(a, [])
                if b:
                    entries.append(1 if agg == "count" else number(b))
                continue
            if chart == "bar" and a in categories:
                raise ValueError("--bar needs unique categories. Choose --agg for repeated categories")
            categories.add(a)
            p = {"x": number(a) if chart == "dot" else a, "y": number(b) if b else None}
            if by:
                group = r[by].strip()
                if not group:
                    raise ValueError("--by requires nonempty groups")
                p["group"] = group
                groups.add(group)
            if label:
                p["label"] = r[label]
            points.append(p)
        if agg:
            points = [{"x":k, "y":v} for k,v in aggregate(batches).items()]
        if not any(p["y"] is not None for p in points):
            raise ValueError(f"--{chart} needs numeric readings")
        if len(groups) > 6:
            raise ValueError("--by supports up to six distinct groups. Filter with --where")
        spec = {"kind":chart, "title":title, "x":x, "y":f"{y} − {minus}" if minus else y, "points":sorted_points(points), "unit":unit,
                "by":by, "mark":mark, "label":label}
        if any(p["y"] is None for p in points):
            spec["note"] = (tr("空缺標為 —", "缺测标为 —", "Missing values shown as —") if chart == "bar"
                            else tr("不繪空缺值", "不绘缺测值", "Missing values omitted"))
        return emit(spec, 'VizCharts.quick(source,"#fig");')

    if rates:
        if len(fields) not in (3,4):
            raise ValueError("--rates needs --columns ROW [COLUMN] PART TOTAL")
        if sort and len(fields) == 4:
            raise ValueError("--sort needs three fields for rate bars")
        row, *group, part, total = fields
        # Keep only aggregate counts in the page. Never average per-row percentages.
        cells = {}
        for rec in rows:
            k = rec[row].strip(), rec[group[0]].strip() if group else None
            if not k[0] or k[1] == "":
                raise ValueError("--rates requires nonempty category labels")
            raw = [rec[c].strip() for c in (part,total)]
            if any(not re.fullmatch("[0-9]+",x) or len(x)>16 for x in raw):
                raise ValueError("--rates expects nonnegative integer counts for part and total")
            a,b = map(int,raw)
            if a>b:
                raise ValueError("--rates: part exceeds total")
            cell=cells.setdefault(k,[0,0])
            cell[0]+=a
            cell[1]+=b
        if sum(v[1] for v in cells.values())>2**53-1:
            raise ValueError("--rates: combined counts exceed exact integer range")
        if not group:
            points = []
            for (key,_), (a,b) in cells.items():
                # Round the displayed percentage once, half-up. Sort and scale on unrounded rates.
                tenths = (2000*a + b) // (2*b) if b else None
                points.append({"x":key, "y":100*a/b if b else None, "counts":[a,b],
                               "display":f"{tenths//10}.{tenths%10}%" if b else "—"})
            spec = {"kind":"bar", "title":title, "x":row, "y":part+" / "+total,
                    "rate":True, "points":sorted_points(points)}
            if any(p["y"] is None for p in points):
                spec["note"] = tr("分母為零時顯示 —", "分母为零时显示 —", "Zero denominator shown as —")
            return emit(spec, 'VizCharts.quick(source,"#fig");')
        col = group[0]
        if len({i for i,j in cells})*len({j for i,j in cells})>4096:
            raise ValueError("--rates grid too large, choose a smaller subset")
        label=tr("合計","合计","Total")
        if any(j==label for i,j in cells):
            label=tr("各組合計","各组合计","All groups")
            while any(j==label for i,j in cells):
                label+="*"
        spec={"title":title,"note":part+" / "+total,"corner":row+" × "+col,
              "row":"r","col":"c","ratio":["a","b"],"total":label,
              "data":[dict(r=i,c=j,a=a,b=b) for (i,j),(a,b) in cells.items()]}
        return emit(spec,'Viz.rates(source,"#fig");')

    if points_only:
        if len(fields)!=2:
            raise ValueError("--points needs two numeric columns. Use --columns X Y")
        x,y = fields
        pairs = [[number(r[x].strip()), number(r[y].strip()) if r[y].strip() else None] for r in rows]
        if not any(y is not None for _,y in pairs):
            raise ValueError("--points needs at least one complete pair")
        spec = {"title":title, "points":pairs, "xLabel":x, "yLabel":y}
        return emit(spec, 'Viz.scene({title:source.title,note:source.note,takeaway:source.takeaway,draw(_,ui){ui.plot(source)}},"#fig");')

    axis, *names = fields
    if long_fields:
        # The grid may be sparse. Bound it before materializing the Cartesian product.
        a, b, *value_fields = fields
        cells, row_keys, col_keys = {}, {}, {}
        for r in rows:
            i,j = r[a].strip(), r[b].strip()
            if not i or not j:
                raise ValueError("expected nonempty axis and series labels")
            row_keys[i] = None
            for val in value_fields:
                key = (j, val) if metrics else j
                col_keys[key] = None
                text = r[val].strip()
                if agg:
                    entries = cells.setdefault((i, key), [])
                    if text:
                        entries.append(1 if agg=="count" else number(text))
                else:
                    if (i, key) in cells:
                        raise ValueError("duplicate position and series. Pick --agg explicitly")
                    cells[i, key] = text
        if agg:
            cells={k:str(v) if v is not None else "" for k,v in aggregate(cells).items()}
        raw, names = list(row_keys), list(col_keys)
        if matrix:
            for keys in (raw, names):
                if all(re.fullmatch(r"\d{4}-\d\d-\d\d", k) for k in keys):
                    keys.sort(key=date.fromisoformat)
                elif all(pattern.fullmatch(k) for k in keys):
                    keys.sort(key=number)
        def cell(i,k):
            return cells.get((raw[i],names[k]), "")
    else:
        raw = [r[axis].strip() for r in rows]
        def cell(i,k):
            return rows[i][names[k]].strip()
    if not names or ((trend or chart in ("line","series")) and len(raw)<2):
        raise ValueError("provide a position column and numeric values, with at least two positions for trends")
    if not all(raw) or len(set(raw)) != len(raw):
        raise ValueError("use unique, nonempty positions")
    if len(raw)*len(names) > (4096 if matrix else 100000):
        raise ValueError("grid too large, choose a smaller subset")
    if indexed and len(names)>6:
        raise ValueError("--index supports up to 6 series, choose a smaller subset")
    def reading(i,k):
        t = cell(i,k)
        return number(t) if t else None

    if matrix:
        grid = [[reading(i,k) for k in range(len(names))] for i in range(len(raw))]
        if not any(v is not None for row in grid for v in row):
            raise ValueError("matrix: no readings")
        note = " × ".join(fields[:2])+" · "+fields[2] if long_fields else axis
        spec = {"title":title, "rows":raw, "cols":names, "data":grid, "unit":unit, "note":note, "digits":6}
        return emit(spec,'Viz.matrix(source,"#fig");')

    options = {"title":title, "compare":"first", "panels":[]}
    order = list(range(len(raw)))
    dates = [bool(re.fullmatch(r"\d{4}-\d\d-\d\d", s)) for s in raw]
    clocks = [re.fullmatch(r"(\d{1,2}):(\d{2})", s) for s in raw]
    months = [re.fullmatch(r"(\d{4})-(\d\d)", s) for s in raw]
    options["durationUnit"] = ""
    if all(clocks):
        if any(int(v[1])>=24 or int(v[2])>=60 for v in clocks):
            raise ValueError("trend: invalid clock time, use HH:MM within one day")
        x = [60*int(v[1])+int(v[2]) for v in clocks]
        if len(set(x))!=len(x):
            raise ValueError("trend: duplicate clock times, use dates for distinct days")
        order.sort(key=x.__getitem__)
        options["x"] = [x[i] for i in order]
        options["durationUnit"] = tr(" 分鐘", " 分钟", " min")
    elif all(months):
        if any(not 1<=int(v[2])<=12 or int(v[1])==0 for v in months):
            raise ValueError("trend: invalid month, use YYYY-MM")
        order.sort(key=raw.__getitem__)
        options["x"] = [12*int(months[i][1])+int(months[i][2])-1 for i in order]
        options["durationUnit"] = tr(" 個月", " 个月", " mo")
    elif all(dates):
        options["durationUnit"] = tr(" 天", " 天", " d")
        order.sort(key=lambda i: date.fromisoformat(raw[i]))
        options["dates"] = [raw[i] for i in order]
    elif all(pattern.fullmatch(s) for s in raw):
        x = list(map(number,raw))
        if len(set(x)) != len(x):
            raise ValueError("trend: duplicate numeric positions")
        order.sort(key=x.__getitem__)
        options["x"] = [x[i] for i in order]
    elif any(dates) or any(clocks) or any(months):
        raise ValueError("trend: mixed formats, use HH:MM, YYYY-MM or YYYY-MM-DD consistently")
    elif gap is not None:
        raise ValueError("--gap needs numeric or time positions")
    else:
        options["categorical"] = True
    if gap is not None:
        options["maxGap"] = gap
    labels = [raw[i] for i in order]
    # Only a declared sampling interval makes absent positions missing observations.
    if every:
        if every == "day" and all(dates):
            positions = [date.fromisoformat(t).toordinal() for t in labels]
        elif every == "month" and all(months):
            positions = options["x"]
        else:
            raise ValueError("--every day needs YYYY-MM-DD, --every month needs YYYY-MM")
        span = range(positions[0], positions[-1]+1)
        if len(span)*len(names) > 100000:
            raise ValueError("--every would exceed 100000 cells, choose a shorter interval")
        present = dict(zip(positions, order))
        order = [present.get(i) for i in span]
        if every == "day":
            labels = options["dates"] = [date.fromordinal(i).isoformat() for i in span]
        else:
            options["x"] = list(span)
            labels = [f"{i//12:04d}-{i%12+1:02d}" for i in span]
    options["labels"] = labels
    coords = options.get("x")
    if "dates" in options:
        coords = [date.fromisoformat(v).toordinal() for v in options["dates"]]
    if metrics:
        groups = list(dict.fromkeys(group for group, _ in names))
        if len(groups) > 6:
            raise ValueError("--series supports up to six groups. Filter with --where")
        spec = {"title": title, "axis": axis, "labels": labels, "names": groups, "metrics": []}
        if coords is not None:
            spec["positions"] = coords
        offsets = {name: k for k, name in enumerate(names)}
        for field, label, suffix in metrics:
            data = [[None if i is None else reading(i, offsets[group, field]) for i in order]
                    for group in groups]
            peak = max(((v, g, i) for g, line in enumerate(data) for i, v in enumerate(line)
                        if v is not None), key=lambda p: p[0], default=None)
            if peak is None:
                raise ValueError(f"--series: {field} has no readings")
            if report is not None:
                value, g, i = peak
                report.append(f"{label} max: {groups[g]} · {labels[i]} · {value}{suffix}")
            spec["metrics"].append({"field":field, "label":label, "unit":suffix, "data":data})
        return emit(spec, "")
    for k,name in enumerate(names):
        points = [None if i is None else reading(i,k) for i in order]
        if not any(v is not None for v in points):
            raise ValueError("trend: a selected column has no readings")
        if indexed:
            if points[0] is None or points[0]<=0:
                raise ValueError("--index needs a positive reading for every series at the same first position")
            if any(v is not None and not math.isfinite(v/points[0]*100) for v in points):
                raise ValueError("--index: invalid numeric range")
        panel = {"name":name, "data":points, "digits":6, "unit":unit}
        if above is not None or below is not None:
            panel["target"] = threshold
            panel["highlight"] = "above" if above is not None else "below"
            panel["targetName"] = tr("超過","高于","Above") if above is not None else tr("低於","低于","Below")
        options["panels"].append(panel)
    note = [axis]
    if long_fields:
        note.append(fields[2])
    if indexed:
        options['indexed'] = True
    elif len(names)>1 and not chart:
        note.append(tr("各圖縱軸獨立", "各图纵轴独立", "Each panel has its own vertical scale"))
    if gap is not None:
        note.append(tr("斷線間隔","断线间隔","Breaks for gaps")+" > "+str(gap).removesuffix(".0")+options['durationUnit'])
    if any(None in p['data'] for p in options['panels']):
        note.append(tr("空缺處斷線", "缺测处断线", "Gaps indicate missing readings"))
    if chart == "line":
        if len(names)>6:
            raise ValueError("--line supports up to six series, choose a smaller subset")
        # Reuse trend parsing, including proportional time intervals and missing cells.
        spec = {"kind":"line", "title":title, "x":axis, "y":fields[2] if long_fields else names[0] if len(names)==1 else "",
                "unit":unit, "mark":mark, "positions":coords, "labels":options["labels"],
                "series":[[p["name"],p["data"]] for p in options["panels"]],
                "note":" · ".join(note[(2 if long_fields else 1):])}
        if mark in ("rise","drop"):
            # Never jump across an explicit blank or mix adjacent points from different series.
            from decimal import Decimal
            sign = 1 if mark == "rise" else -1
            best = None
            for s, (_, data) in enumerate(spec["series"]):
                for i, (a, b) in enumerate(zip(data, data[1:]), 1):
                    if a is None or b is None:
                        continue
                    change = Decimal(str(b)) - Decimal(str(a))
                    if sign*change > 0 and (best is None or sign*change > best[0]):
                        best = (sign*change, s, i)
            if best is None:
                raise ValueError(f"no adjacent {mark} in the selected series")
            amount, s, i = best
            if not math.isfinite(float(amount)):
                raise ValueError("change exceeds numeric range")
            spec["change"] = {"series":s, "index":i, "delta":float(amount)*sign,
                              "name":tr("最大增加","最大增加","Largest rise") if sign>0 else
                                     tr("最大減少","最大减少","Largest drop")}
        return emit(spec, 'VizCharts.quick(source,"#fig");')
    options["note"] = " · ".join(note)
    return emit(options, 'Viz.linked(source,"#fig");')


def embedded_geo(path: Path, fields: list[str] | None = None) -> str:
    """Drop unused properties and foreign metadata from the portable page."""
    import json
    if not path.is_file() or path.stat().st_size > MAX_FRAGMENT_BYTES:
        raise ValueError("--geojson needs a UTF-8 GeoJSON file up to 1 MB")
    keys = fields or ["name", "value"]
    def feature(f):
        if not isinstance(f, dict) or f.get("type") != "Feature":
            raise ValueError("--geojson expected a Feature")
        geom = f.get("geometry")
        props = f.get("properties")
        if props is None:
            props = {}
        if not isinstance(props, dict) or not isinstance(geom, dict):
            raise ValueError("--geojson needs feature properties and geometry")
        allowed = {"Polygon","MultiPolygon","LineString","MultiLineString","Point","MultiPoint"}
        if geom.get("type") not in allowed or not isinstance(geom.get("coordinates"),list):
            raise ValueError("--geojson needs points, lines or polygons")
        chosen = {k: props[k] for k in keys if k in props}
        if any(isinstance(v, (list, dict)) for v in chosen.values()):
            raise ValueError("--geo-fields must refer to simple properties")
        return {"type":"Feature", "properties":chosen,
                "geometry":{"type":geom["type"], "coordinates":geom["coordinates"]}}
    try:
        obj = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(obj,dict) and obj.get("type") == "FeatureCollection":
            items = obj.get("features")
            if not isinstance(items,list) or not items:
                raise ValueError("empty or invalid FeatureCollection")
            data = {"type":"FeatureCollection", "features":[feature(f) for f in items]}
        else:
            data = feature(obj)
        return embedded_data("geoData", data)
    except (OSError, ValueError, RecursionError, TypeError) as err:
        raise ValueError(f"--geojson: {err}") from err


def figure_source(kind: str, code: str, csv_path: Path | None = None, *,
                  columns: list[str] | None = None, geo_path: Path | None = None,
                  geo_fields: list[str] | None = None, source: str = "", summary: str = "") -> str:
    """Accept one authored JS configuration expression. Never evaluate it in Python."""
    code = code.strip().removesuffix(";").strip()
    if not code or re.search(r"</?script\b", code, re.I):
        raise ValueError("--kind expects one JS object expression, without script tags")
    prefix = embedded_csv(csv_path, columns) if csv_path else ""
    if source:
        prefix += embedded_data("sourceCaption", source)
        code = ("(spec=>({...spec,note:[spec.note,sourceCaption].filter(Boolean).join(' · ')}))(" + code + ")")
    if summary.strip():
        prefix += embedded_data("summaryCaption", summary.strip())
        code = "({...(" + code + "),takeaway:summaryCaption})"
    if geo_path:
        prefix += embedded_geo(geo_path, geo_fields)
        if kind == "geo":
            code = "({...(" + code + "),geojson:geoData})"
    namespace = "VizCharts" if kind in KIND_CHARTS else "Viz"
    return (f'<div id="fig"></div>\n<script type="module">\n{prefix}'
            f'{namespace}.{kind}(\n{code}\n,"#fig");\n</script>\n')


def check_fragment(source: str) -> tuple[list[str], list[str]]:
    parser = FragmentCheck()
    parser.feed(source)
    parser.close()
    errors = list(parser.errors)
    warnings: list[str] = []
    seen = set()
    for name in parser.ids:
        if name in seen:
            errors.append(f"duplicate id: {name}")
        seen.add(name)
    for origin_url in parser.external:
        host = re.sub(r"^https?://([^/:?#]+).*$", r"\1", origin_url)
        if host not in ALLOWED_ORIGINS:
            errors.append(f"external URL not in CDN allowlist: {origin_url}")
    refs = sorted(set(re.findall(r"getElementById\(\s*['\"]([^'\"]+)['\"]\s*\)", source)))
    for ref in refs:
        if ref not in seen:
            errors.append(f"getElementById references missing id: {ref}")
    if not parser.ids:
        warnings.append("fragment has no id attribute")
    if re.search(r"\b(?:fetch|XMLHttpRequest|WebSocket)\s*\(", source):
        warnings.append("fragment appears to use fetch/XHR/WebSocket (disallowed contract)")
    node = shutil.which("node")
    if node:
        with tempfile.TemporaryDirectory(prefix="viz-check-") as tmp:
            for i, script in enumerate(parser.scripts):
                if script["inert"] or not script.get("js", True):
                    continue
                src = script["attrs"].get("src")
                if src or not script["source"].strip():
                    continue
                is_module = (script["attrs"].get("type") or "").strip().lower() == "module"
                suffix = ".mjs" if is_module else ".cjs"
                path = Path(tmp) / f"script-{i}{suffix}"
                path.write_text(script["source"], encoding="utf-8")
                result = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
                if result.returncode:
                    detail = (result.stderr or result.stdout).strip().splitlines()
                    message = " ".join(d.strip() for d in detail[:4])[:440] if detail else "syntax error"
                    errors.append(f"inline script #{i + 1}: {message}")
    else:
        warnings.append("node not found; skipped inline script syntax check")
    return errors, warnings


def active_scripts(source: str) -> str:
    """Exclude inert scripts and embedded datasets from dependency detection."""
    parser = FragmentCheck()
    parser.feed(source)
    parser.close()
    scripts = "\n".join(s["source"] for s in parser.scripts
                        if s["js"] and not s["inert"] and not s["attrs"].get("src"))
    return re.sub(r'^const (?:source|csvRows|geoData|sourceCaption)=JSON\.parse\(".*"\);$', "", scripts, flags=re.M)


def chart_libraries(source: str, scripts: str | None = None) -> tuple[set[str], bool]:
    if scripts is None:
        scripts = active_scripts(source)
    libs = set()
    for spec in re.findall(r"^<!-- visualize-libs ([a-z0-9 ]+) -->$", source, re.M):
        libs.update(spec.split())
    calls = set(re.findall(r"\bVizCharts\s*\.\s*(\w+)\s*\(", scripts))
    if calls & {"quick", "plot"} or re.search(r"\bPlot\s*\.", scripts):
        libs.add("plot")
    if "plot" in libs or re.search(r"\bd3\s*\.", scripts):
        libs.add("d3")
    if calls & {"mount", "load", "echarts"} or re.search(r"\becharts\s*\.", scripts):
        libs.add("echarts")
    return libs, bool(calls & {"quick", "plot", "echarts"})


FEATURE_MARK = re.compile(r"^\s*/\* @viz-feature:([a-z0-9-]+):(start|end) \*/\s*$")
RUNTIME_KIT_KEYS = ("frame", "$", "tr", "esc", "tone", "num", "finite", "observe", "svg", "text", "measure",
                    "scaleMarks", "values", "signed", "noData", "shorter", "dataTable", "plot", "keyFor",
                    "groups", "fitTicks", "scene", "clockMinute", "hm")
FIG_TAIL_MARK = "  // Optional modules are inlined by render.py."
FIG_TOP_DECL = re.compile(r"^  (?:(?:async )?function\s+([A-Za-z_$][\w$]*)|(?:const|let)\s+([A-Za-z_$][\w$]*)\s*=)", re.M)


def select_features(text: str, enabled: set[str]) -> str:
    """Keep core code and only the marked runtime feature blocks in enabled."""
    out: list[str] = []
    skip: str | None = None
    for line in text.splitlines(keepends=True):
        match = FEATURE_MARK.match(line.rstrip("\r\n"))
        if match:
            name, edge = match.groups()
            if edge == "start":
                if name not in enabled:
                    skip = name
            elif skip == name:
                skip = None
            continue
        if skip is None:
            out.append(line)
    return "".join(out)


def runtime_features(source: str, charts: bool) -> set[str]:
    features: set[str] = set()
    if re.search(r"\blucide\b|\bvizRefreshIcons\b", source, re.I):
        features.add("icons")
    if re.search(r"\bTweak\b|\bdata-tweak\b", source):
        features.add("tweak")
    if re.search(r"\bdash-(?:date-range|filters|filter-bar|block|metric|table)\b|\bDash(?:DateRange|Filters|FilterBar|Block|Metric|Table)\b", source):
        features.add("dash")
    dynamic = re.search(r"\bViz\s*\[", source)
    widgets = {
        "calendar": r"\bviz-calendar\b|\bVizCalendar\b|\bViz\s*\.\s*calendar\s*\(",
        "waterfall": r"\bviz-waterfall\b|\bVizWaterfall\b|\bViz\s*\.\s*waterfall\s*\(",
        "flame": r"\bviz-flame-chart\b|\bVizFlameChart\b|\bViz\s*\.\s*flame\s*\(",
        "stack": r"\bviz-stack-trace\b|\bVizStackTrace\b|\bViz\s*\.\s*stack\s*\(",
    }
    for name, pattern in widgets.items():
        if dynamic or re.search(pattern, source):
            features.add(name)
    if features & set(widgets):
        features.add("widgets")
    if charts or re.search(r"\bVizCharts\b|\becharts\s*\.", source):
        features.add("vizcharts")
    return features


def minify_js(text: str) -> str:
    """Conservative JS trimmer: drop comments/indent/blank lines, keep line breaks and strings."""
    out: list[str] = []
    block = False
    for raw in text.splitlines():
        result: list[str] = []
        quote: str | None = None
        i = 0
        while i < len(raw):
            if block:
                j = raw.find("*/", i)
                if j < 0:
                    i = len(raw)
                    break
                i = j + 2
                block = False
                if result and result[-1] not in " \t([{=,:;!&|?+-*%<>~^" and i < len(raw) and raw[i] not in " \t)]},;:.":
                    result.append(" ")
                continue
            c = raw[i]
            if quote:
                result.append(c)
                if c == "\\" and i + 1 < len(raw):
                    result.append(raw[i + 1])
                    i += 2
                    continue
                if c == quote:
                    quote = None
                i += 1
                continue
            if c in "'\"`":
                quote = c
                result.append(c)
                i += 1
                continue
            if raw.startswith("//", i):
                break
            if raw.startswith("/*", i):
                j = raw.find("*/", i + 2)
                if j < 0:
                    block = True
                    i = len(raw)
                    break
                i = j + 2
                if result and result[-1] not in " \t([{=,:;!&|?+-*%<>~^":
                    result.append(" ")
                continue
            result.append(c)
            i += 1
        line = "".join(result).strip()
        if line:
            out.append(line)
    return "\n".join(out) + "\n"


def minify_css(text: str) -> str:
    """Drop CSS comments and redundant layout whitespace without touching strings."""
    out: list[str] = []
    i = 0
    n = len(text)
    quote: str | None = None
    space = False
    while i < n:
        c = text[i]
        if quote:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == quote:
                quote = None
            i += 1
            continue
        if text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
            space = True
            continue
        if c in "'\"":
            if space and out and out[-1] not in "{,;:(":
                out.append(" ")
            space = False
            quote = c
            out.append(c)
            i += 1
            continue
        if c.isspace():
            space = True
            i += 1
            continue
        if space:
            # A space before a pseudo-class can be the descendant combinator.
            # In particular, ".table :is(th,td)" must not become ".table:is(th,td)".
            if out and out[-1] not in "{,;:" and c not in "},;":
                out.append(" ")
            space = False
        out.append(c)
        i += 1
    return "".join(out).strip()


def _js_tokens(code: str) -> list[tuple[str, str]]:
    """Tokenize enough JS to collect real identifier references (not strings, keys or properties)."""
    out: list[tuple[str, str]] = []
    n = len(code)
    regex_start = {"(", ",", "=", ":", "[", "!", "&", "|", "?", "{", ";", "+", "-", "*", "%", "~", "^", "<", ">",
                   "return", "case", "typeof", "instanceof", "in", "of", "=>", "new", "delete", "void", "await", "yield"}

    def prev_value():
        return out[-1][1] if out else None

    def scan(i: int, stop: str | None = None) -> int:
        depth = 0
        while i < n:
            c = code[i]
            if stop == "}" and c == "}" and depth == 0:
                return i + 1
            if c.isspace():
                i += 1
                continue
            if code.startswith("//", i):
                j = code.find("\n", i)
                i = n if j < 0 else j + 1
                continue
            if code.startswith("/*", i):
                j = code.find("*/", i + 2)
                i = n if j < 0 else j + 2
                continue
            if c in "'\"":
                q = c
                i += 1
                while i < n:
                    if code[i] == "\\":
                        i += 2
                        continue
                    if code[i] == q:
                        i += 1
                        break
                    i += 1
                out.append(("str", ""))
                continue
            if c == "`":
                i += 1
                while i < n:
                    if code[i] == "\\":
                        i += 2
                        continue
                    if code[i] == "`":
                        i += 1
                        break
                    if code.startswith("${", i):
                        i = scan(i + 2, "}")
                        continue
                    i += 1
                out.append(("str", ""))
                continue
            if c == "/":
                pv = prev_value()
                if pv is None or pv in regex_start:
                    i += 1
                    in_class = False
                    while i < n:
                        if code[i] == "\\":
                            i += 2
                            continue
                        if code[i] == "[":
                            in_class = True
                        elif code[i] == "]":
                            in_class = False
                        elif code[i] == "/" and not in_class:
                            i += 1
                            break
                        elif code[i] == "\n":
                            break
                        i += 1
                    while i < n and code[i].isalpha():
                        i += 1
                    out.append(("regex", ""))
                    continue
                out.append(("punc", "/"))
                i += 1
                continue
            if c.isalpha() or c in "_$":
                j = i + 1
                while j < n and (code[j].isalnum() or code[j] in "_$"):
                    j += 1
                out.append(("id", code[i:j]))
                i = j
                continue
            if c.isdigit() or (c == "." and i + 1 < n and code[i + 1].isdigit()):
                j = i + 1
                while j < n and (code[j].isalnum() or code[j] in "._"):
                    j += 1
                out.append(("num", code[i:j]))
                i = j
                continue
            if stop == "}" and c == "{":
                depth += 1
            elif stop == "}" and c == "}" and depth > 0:
                depth -= 1
            out.append(("punc", c))
            i += 1
        return i

    scan(0)
    return out


def _block_locals(block: str, name: str) -> set[str]:
    local: set[str] = set()
    for match in re.finditer(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)", block):
        local.add(match.group(1))
    for match in re.finditer(r"\bfunction\s+([A-Za-z_$][\w$]*)\s*\(", block):
        local.add(match.group(1))
    for match in re.finditer(r"\bfunction\s*(?:[A-Za-z_$][\w$]*)?\s*\(([^)]*)\)", block):
        params = match.group(1)
        params = re.sub(r"\{[^{}]*\}|\[[^\[\]]*\]", "", params)
        for part in params.split(","):
            key = part.split("=")[0].strip()
            if re.match(r"^[A-Za-z_$][\w$]*$", key):
                local.add(key)
    for match in re.finditer(r"\(([^()]*)\)\s*=>", block):
        params = re.sub(r"\{[^{}]*\}|\[[^\[\]]*\]", "", match.group(1))
        for part in params.split(","):
            key = part.split("=")[0].strip()
            if re.match(r"^[A-Za-z_$][\w$]*$", key):
                local.add(key)
    for match in re.finditer(r"\b([A-Za-z_$][\w$]*)\s*=>", block):
        local.add(match.group(1))
    local.discard(name)
    return local


def _block_refs(block: str, name: str, known: set[str]) -> set[str]:
    tokens = _js_tokens(block)
    local = _block_locals(block, name)
    called: set[str] = set()
    for idx, (kind, val) in enumerate(tokens):
        if kind != "id" or val not in known:
            continue
        nxt = tokens[idx + 1] if idx + 1 < len(tokens) else None
        prev = tokens[idx - 1] if idx else None
        if nxt and nxt[0] == "punc" and nxt[1] == "(":
            if not (prev and prev[0] == "punc" and prev[1] == ".") and not (prev and prev[0] == "id" and prev[1] in ("function", "class")):
                called.add(val)
    refs: set[str] = set()
    for idx, (kind, val) in enumerate(tokens):
        if kind != "id" or val not in known or val == name:
            continue
        prev = tokens[idx - 1] if idx else None
        nxt = tokens[idx + 1] if idx + 1 < len(tokens) else None
        if prev and prev[0] == "punc" and prev[1] == ".":
            continue
        if (nxt and nxt[0] == "punc" and nxt[1] == ":" and prev and prev[0] == "punc"
                and prev[1] in "{,;"):
            continue
        if val in local and val not in called:
            continue
        refs.add(val)
    return refs


def _figure_bundle(figures_text: str, used: set[str], dynamic: bool, modules: dict[str, str]) -> str | None:
    """Return a tree-shaken figures.js for explicit Viz.<kind> calls; None keeps the full bundle."""
    if dynamic or not used:
        return None
    starts = [(m.start(), m.group(1) or m.group(2)) for m in FIG_TOP_DECL.finditer(figures_text)]
    if not starts:
        return None
    tail = figures_text.find(FIG_TAIL_MARK)
    if tail < 0:
        return None
    bounds = [pos for pos, _ in starts] + [tail]
    blocks = {name: figures_text[a:b] for (a, name), b in zip(starts, bounds[1:])}
    export_match = re.search(r"globalThis\.Viz=Object\.freeze\(\{([^}]*)\}\)", figures_text, re.S)
    if not export_match:
        return None
    exports = [x.strip() for x in export_match.group(1).split(",") if x.strip() and x.strip() != "...extras"]
    module_exports = {name: module for module, names in FIGURE_MODULES.items() for name in names}
    known = set(exports) | set(module_exports)
    if used - known:
        return None
    needed_modules = [m for m, names in FIGURE_MODULES.items() if used.intersection(names)]
    roots = set(used) & set(exports)
    module_deps: set[str] = set()
    for name in needed_modules:
        match = re.search(r"const\s*\{([^}]*)\}\s*=\s*kit", modules[name], re.S)
        if not match:
            return None
        for part in match.group(1).split(","):
            key = part.split(":")[0].strip()
            if key:
                module_deps.add(key)
    roots.update(module_deps)
    included: set[str] = set()
    pending = [r for r in roots if r in blocks]
    missing = roots - set(blocks)
    if missing:
        return None
    while pending:
        name = pending.pop()
        if name in included:
            continue
        included.add(name)
        for dep in _block_refs(blocks[name], name, set(blocks)):
            if dep not in included:
                pending.append(dep)
    if not module_deps <= included:
        return None
    kit_names = [name for name in RUNTIME_KIT_KEYS if name in included]
    specs = figures_text[:starts[0][0]]
    specs += "".join(blocks[name] for _, name in starts if name in included)
    module_code = ",\n".join(modules[name] for name in needed_modules)
    exported = [name for name in exports if name in included]
    kit_obj = ", ".join(kit_names)
    specs += f"""  // Optional modules are inlined by render.py. No globals, fetches or script loader.
  const modules = [{module_code}];
  const kit = {{{kit_obj}}};
  const extras = Object.assign({{}}, ...modules.map(make => make(kit)));
  globalThis.Viz=Object.freeze({{...extras, {", ".join(exported)}}});
}})();
"""
    return specs


def render(source: str, title: str, lang: str | None = None) -> str:
    code = active_scripts(source)
    libs, charts = chart_libraries(source, code)
    features = runtime_features(source, charts)
    # Use fixed paths, never a filename from a fragment. Keep licenses in the standalone file.
    scripts = []
    for name in LIBRARIES:
        if name in libs:
            path = ASSETS / "vendor" / f"{name}.js"
            if not path.is_file():
                raise SystemExit(f"missing {name} browser build, reinstall the complete visualize skill")
            scripts.append(f'<script data-viz-lib="{name}">\n{path.read_text(encoding="utf-8")}\n</script>\n')
    css = minify_css(select_features((ASSETS / "runtime.css").read_text(encoding="utf-8"), features))
    js = minify_js(select_features((ASSETS / "runtime.js").read_text(encoding="utf-8"), features))
    app = source.startswith(APP_MARK + "\n")
    if app:
        css += "\n" + minify_css((ASSETS / "app.css").read_text(encoding="utf-8"))
    # A custom design may call UI.id(...) or destructure helpers without opting into form styles.
    if app or re.search(r"\bUI\s*\.\s*(?:id|live|drag)\b|\}\s*=\s*(?:(?:window|globalThis)\s*\.\s*)?UI\b", code):
        js += "\n" + minify_js((ASSETS / "app.js").read_text(encoding="utf-8"))
    if charts:
        css += "\n" + minify_css((ASSETS / "charts.css").read_text(encoding="utf-8"))
        js += "\n" + minify_js((ASSETS / "charts.js").read_text(encoding="utf-8"))
    if re.search(r"\bViz\s*[.\[]", source):
        figures = (ASSETS / "figures.js").read_text(encoding="utf-8")
        used = set(re.findall(r"\bViz\s*\.\s*(\w+)", source))
        dynamic = bool(re.search(r"\bViz\s*\[", source))
        modules: dict[str, str] = {}
        for name, exports in FIGURE_MODULES.items():
            if dynamic or used.intersection(exports):
                modules[name] = (ASSETS / f"{name}.js").read_text(encoding="utf-8")
                css += "\n" + minify_css((ASSETS / f"{name}.css").read_text(encoding="utf-8"))
        if dynamic or not used or not used.issubset(FIGURE_PURE_HELPERS) or modules:
            figure_css = (ASSETS / "figures.css").read_text(encoding="utf-8")
            if not dynamic and (used - FIGURE_PURE_HELPERS) <= {"line", "lineMarker"}:
                figure_css = select_features(figure_css, set())
            css += "\n" + minify_css(figure_css)
        bundle = _figure_bundle(figures, used, dynamic, modules)
        if bundle is None:
            fig_js = figures.replace("/* bundled modules */", ",\n".join(modules.values()))
        else:
            fig_js = bundle
        js += "\n" + minify_js(fig_js.replace("</script", "<\\/script"))
    if not lang:
        hint = re.search(r'data-viz-lang="(zh-Hant|zh-TW|zh-Hans|zh-CN|en)"', source)
        if hint:
            lang = hint.group(1)
    if not lang:
        lang = infer_language(source)
    runtime = '<script data-viz-design-api="1">' if "tweak" in features else "<script>"
    return f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{html.escape(CSP, quote=True)}">
<title>{html.escape(title)}</title>
<style>
{css}
</style></head>
<body>
{"".join(scripts)}{runtime}
{js}
</script>
<!-- visualize:fragment -->
{source}
</body></html>
"""


def verify_page(out: Path, args, *, offline=False) -> int:
    # A provisioned skill interpreter already has the browser driver. Running
    # the checker directly also works in a read-only installation.
    import importlib.util
    if (Path(sys.prefix).resolve() == (ROOT / ".venv").resolve()
            and importlib.util.find_spec("playwright") is not None):
        cmd = [sys.executable, str(ROOT / "scripts/check_page.py")]
    else:
        cmd = [sys.executable, str(ROOT / "scripts/run.py"), "check"]
    if offline:
        cmd.append("--offline")
    cmd.append(str(out))
    if args.png:
        cmd.append("--png")
    if args.shots:
        cmd.extend(["--shots", str(args.shots)])
    if args.one_page:
        cmd.append("--one-page")
    if args.test is not None:
        cmd.extend(["--test", args.test])
    return subprocess.run(cmd).returncode


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("fragment", type=Path, help="HTML fragment, - for stdin, or output.html with --kind")
    parser.add_argument("destination", type=Path, nargs="?", help="output standalone HTML file")
    parser.add_argument("--auto-dir", action="store_true", help="choose a new project or Pi session path for a bare filename")
    parser.add_argument("--title", help="document title; defaults to first heading or file name")
    parser.add_argument("--csv", type=Path, help="embed a UTF-8 CSV as csvRows (strings) for --kind or --app")
    quick = parser.add_mutually_exclusive_group()
    quick.add_argument("--line", type=Path, help="Plot line chart, shared y-axis, time or ordered categories and numeric series")
    quick.add_argument("--series", type=Path, help="interactive lines from long CSV: --columns X GROUP, metric tabs, group filters, peak and summary")
    parser.add_argument("--metric", action="append", nargs=3, metavar=("FIELD", "LABEL", "UNIT"),
                        help="--series numeric column, display label and unit ('' for none), repeatable")
    quick.add_argument("--bar", type=Path, help="Plot horizontal bars with values, one row per category")
    parser.add_argument("--minus", metavar="FIELD", help="--bar --columns GROUP VALUE: subtract FIELD on each row before aggregation. Both readings required")
    quick.add_argument("--dot", type=Path, help="Plot scatter: two numeric fields with optional groups")
    quick.add_argument("--box", type=Path, help="Plot box plots: category and individual measurement")
    quick.add_argument("--trend",type=Path,help="CSV to linked plots. First field is the axis, remaining fields are numbers")
    quick.add_argument("--lookup",type=Path,help="CSV to a searchable, sortable table with category filters")
    quick.add_argument("--points", type=Path, help="numeric CSV pairs as a measured point chart with no interpolated lines")
    quick.add_argument("--matrix", type=Path, help="CSV heatmap. Row labels in the first column, or use --long")
    quick.add_argument("--rates",type=Path,help="pooled rates: --columns ROW PART TOTAL (bars) or ROW COLUMN PART TOTAL (matrix)")
    parser.add_argument("--mark", choices=("max", "min", "last", "rise", "drop"), help="highlight min/max on --bar or label a point on --line or --dot. For lines, rise/drop show the largest adjacent signed change")
    parser.add_argument("--label", metavar="FIELD", help="text for the marked dot, kept as a string")
    parser.add_argument("--by", metavar="FIELD", help="use a group column for --dot symbol and color")
    parser.add_argument("--sort", choices=("asc", "desc"), help="sort --bar or three-field --rates, blanks last")
    parser.add_argument("--filter", dest="filters", action="extend", nargs="+", metavar="FIELD",
                        help="--lookup only: show filter menus for the named columns, in order")
    parser.add_argument("--where", action="append", nargs=2, metavar=("FIELD","VALUE"), help="CSV views only: exact match, repeat for AND")
    parser.add_argument("--agg", choices=("sum","mean","min","max","count"), help="combine --long entries by group, ignoring blanks. count counts present cells")
    parser.add_argument("--columns", nargs="+", help="only embed these CSV columns")
    parser.add_argument("--long", nargs=3, metavar=("ROW", "SERIES", "VALUE"), help="map three fields to a trend or heatmap")
    parser.add_argument("--index", action="store_true", help="compare trends from a common base of 100 and keep raw values")
    parser.add_argument("--every", choices=("day","month"), help="--line, --series or --trend: add missing dates (YYYY-MM-DD) or months (YYYY-MM) between the first and last readings as gaps")
    parser.add_argument("--gap", type=float, help="break a trend across gaps longer than this many minutes, days, months or axis units")
    threshold = parser.add_mutually_exclusive_group()
    threshold.add_argument("--above", type=float, help="mark readings strictly above this limit and report the longest runs")
    threshold.add_argument("--below", type=float, help="mark readings strictly below this limit and report the longest runs")
    parser.add_argument("--unit", default="", help="unit of numeric chart values")
    parser.add_argument("--source", default="", help="short source caption for a CSV view or figure")
    parser.add_argument("--summary", default="", help="show the main finding or recommendation as plain text above a CSV view or --kind figure")
    parser.add_argument("--geojson", type=Path, help="embed GeoJSON as geoData, automatically used by --kind geo")
    parser.add_argument("--geo-fields", nargs="+", help="GeoJSON properties to keep (default: name value)")
    parser.add_argument("--lib", choices=LIBRARIES, action="append", help="embed a pinned browser library for indirect calls, repeatable")
    parser.add_argument("--app", action="store_true", help="style an HTML fragment with responsive controls, panels and UI helpers")
    parser.add_argument("--kind", choices=KINDS + KIND_CHARTS, help="stdin contains a figure configuration instead of HTML")
    parser.add_argument("--serve", action="store_true", help="serve the rendered page locally and open a browser")
    parser.add_argument("--port", type=int, default=0, help="--serve port, 0 picks a free port")
    parser.add_argument("--check", action="store_true", help="validate the source fragment offline without rendering (for a rendered HTML page use --verify)")
    parser.add_argument("--verify", action="store_true", help="open the result in a fresh headless browser for layout and JS checks")
    parser.add_argument("--png", action="store_true", help="verify offline and save a 2x PNG of the initial page beside the HTML, replacing any same-name preview")
    parser.add_argument("--test", help="offline browser JS assertion function, implies --verify")
    parser.add_argument("--one-page", action="store_true", help="check single-sheet printing offline, implies --verify")
    parser.add_argument("--shots", type=Path, help="save viewport images while verifying (implies --verify)")
    parser.add_argument("--lang", choices=("zh-Hant","zh-TW","zh-Hans","zh-CN","en"), help="document language")
    args = parser.parse_args()
    chart = next((k for k in ("line", "bar", "dot", "box", "series") if getattr(args, k)), None)
    if args.metric and not args.series:
        parser.error("--metric requires --series")
    report = []
    quick_input = getattr(args, chart) if chart else args.trend or args.lookup or args.matrix or args.points or args.rates
    if args.app and (quick_input or args.kind):
        parser.error("--app expects an HTML fragment, not a CSV view or --kind")
    if not chart and (args.by or args.label or args.mark or (args.sort and not args.rates)):
        parser.error("--by/--label require --dot, --mark requires --line, --bar or --dot, --sort requires --bar or --rates")
    if args.minus is not None and not args.bar:
        parser.error("--minus needs --bar")
    if args.every and not (args.line or args.series or args.trend):
        parser.error("--every needs --line, --series or --trend")
    if args.filters and not args.lookup:
        parser.error("--filter requires --lookup")
    if (args.where or args.agg) and not quick_input:
        parser.error("--where and --agg require a CSV view")
    if args.summary and not (args.kind or quick_input):
        parser.error("--summary needs a CSV view or --kind")
    if not quick_input and (args.long or args.index or args.unit or any(z is not None for z in (args.gap,args.above,args.below))):
        parser.error("--long, --index, --unit, --gap, --above and --below are for CSV views")
    if args.source and not (args.kind or quick_input):
        parser.error("--source needs a CSV view or --kind")
    if quick_input:
        if (args.csv or args.kind or args.geojson or args.check or args.destination or
                args.fragment.suffix.lower() not in (".html",".htm") or args.fragment.name.lower().endswith(".fragment.html")):
            parser.error("use render.py output.html with exactly one CSV view, for example --line data.csv")
        args.title = args.title or (args.fragment.stem if quick_input == Path("-") else quick_input.stem)
        args.destination, args.fragment = args.fragment, Path("-")
        args.csv = quick_input
    elif args.csv and not (args.kind or args.app):
        parser.error("--csv requires --kind or --app")
    if args.columns and not args.csv:
        parser.error("--columns requires --csv")
    if args.geojson and not args.kind:
        parser.error("--geojson requires --kind")
    if args.geo_fields and not args.geojson:
        parser.error("--geo-fields requires --geojson")
    if args.png or args.shots or args.one_page or args.test is not None:
        args.verify = True
    if args.check and args.verify:
        parser.error("--check and --verify are mutually exclusive")
    if args.verify and not (args.destination or args.kind or args.app) and args.fragment != Path("-"):
        if args.serve or args.auto_dir or args.title is not None or args.lib or args.lang:
            parser.error("to render a fragment, supply both the source and destination")
        if (args.fragment.suffix.lower() not in (".htm", ".html") or
            args.fragment.name.lower().endswith(".fragment.html") or not args.fragment.is_file()):
            parser.error("verify an existing HTML page, or supply a fragment and destination")
        return verify_page(args.fragment.resolve(), args, offline=True)
    if (args.kind or (args.app and not args.destination and not args.check)) and args.fragment != Path("-"):
        if (args.destination or args.check or sys.stdin.isatty()
            or args.fragment.suffix.lower() not in (".html", ".htm")
            or args.fragment.name.lower().endswith(".fragment.html")):
            parser.error("use render.py - output.html --app for stdin" if args.app else "--kind expects stdin. Use: render.py - output.html --kind KIND")
        args.destination, args.fragment = args.fragment, Path("-")

    if args.auto_dir:
        if args.check or not args.destination:
            parser.error("--auto-dir needs an output filename")
        try:
            args.destination = auto_destination(args.destination)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))

    piped = args.fragment == Path("-")
    if piped:
        if not args.destination or args.check:
            parser.error("stdin requires a destination")
        raw = b"" if quick_input else sys.stdin.buffer.read(MAX_FRAGMENT_BYTES+1)
        if len(raw) > MAX_FRAGMENT_BYTES:
            parser.error("fragment exceeds 1 MB")
        try:
            content = raw.decode("utf-8")
            if quick_input:
                if quick_input.resolve() in (args.destination.resolve(), args.destination.with_suffix(".fragment.html").resolve()):
                    raise ValueError("input CSV must be different from the output")
                content = csv_view(quick_input,args.columns,args.title,bool(args.trend),args.lang,
                                   long_fields=args.long, matrix=bool(args.matrix), indexed=args.index,
                                   unit=args.unit, source=args.source, points_only=bool(args.points),
                                   gap=args.gap, every=args.every, above=args.above, below=args.below, rates=bool(args.rates), where=args.where, agg=args.agg,
                                   summary=args.summary, filters=args.filters, chart=chart, by=args.by,
                                   label=args.label, mark=args.mark, sort=args.sort, minus=args.minus,
                                   metrics=args.metric, report=report)
            elif args.kind:
                if args.csv and args.csv.resolve() in (args.destination.resolve(), args.destination.with_suffix(".fragment.html").resolve()):
                    raise ValueError("--csv input must be different from the output")
                if args.geojson and args.geojson.resolve() in (args.destination.resolve(), args.destination.with_suffix(".fragment.html").resolve()):
                    raise ValueError("--geojson input must be different from the output")
                content = figure_source(args.kind, content, args.csv, columns=args.columns,
                                        geo_path=args.geojson, geo_fields=args.geo_fields, source=args.source, summary=args.summary)
            if len(content.encode("utf-8")) > MAX_FRAGMENT_BYTES:
                parser.error("expanded fragment exceeds 1 MB")
        except ValueError as exc:
            parser.error(str(exc))
        args.fragment = args.destination.with_suffix(".fragment.html")
        if args.fragment.is_symlink() or args.destination.is_symlink() or args.fragment == args.destination:
            parser.error("invalid fragment target")
        if DOC_RE.search(content):
            parser.error("fragment must not contain doctype/html/head/body; "
                         "--check expects the source fragment, use --verify to check a rendered HTML page")
        source = content
    else:
        source = read_fragment(args.fragment)
    app = args.app or source.startswith(APP_MARK + "\n")
    if app:
        source = source.removeprefix(APP_MARK + "\n")
        if not source.strip():
            parser.error("--app needs a non-empty HTML fragment. Use output.html --verify to check an existing page")
        if args.csv and not quick_input:
            if args.csv.resolve() in (p.resolve() for p in (args.fragment, args.destination) if p):
                parser.error("--csv input must be different from the fragment and output")
            try:
                block = '<script data-viz-csv>\n' + embedded_csv(args.csv, args.columns) + '</script>\n'
            except ValueError as exc:
                parser.error(str(exc))
            # A retained --app fragment carries its own data. Refresh only our marked block.
            source = block + re.sub(r'<script data-viz-csv>\nconst csvRows=JSON\.parse\([^\n]*\);\n</script>\n', '', source, count=1)
    if args.lib:
        source = "<!-- visualize-libs " + " ".join(dict.fromkeys(args.lib)) + " -->\n" + source
    if app:
        source = APP_MARK + "\n" + source
        if len(source.encode("utf-8")) > MAX_FRAGMENT_BYTES:
            parser.error("expanded fragment exceeds 1 MB")
    errors, warnings = check_fragment(source)
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if args.check:
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"OK: {args.fragment}")
        return 0
    if errors:
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        return 1
    if not args.destination:
        parser.error("destination HTML path is required unless --check is used")
    title = args.title
    if not title:
        match = re.search(r"<h[1-3][^>]*>(.*?)</h[1-3]>", source, re.S)
        title = re.sub(r"<[^>]+>", "", match.group(1)).strip() if match else args.fragment.stem
    out = args.destination
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.is_symlink() or out.resolve() == args.fragment.resolve():
        parser.error("destination must be separate from source and not a symlink")
    try:
        rendered_source = embed_media(source, args.fragment.resolve().parent)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    html_out = render(rendered_source, title, args.lang)
    if piped:
        args.fragment.write_text(source, encoding="utf-8")
    out.write_text(html_out, encoding="utf-8")
    if args.series:
        print(f"OK: {args.fragment.resolve()} (static --check, data embedded)")
        for item in report:
            print(" ".join(item.split())[:180])
    print(f"rendered: {out.resolve()}", flush=True)
    page_bytes = len(html_out.encode("utf-8"))
    page_libs = re.findall(r'<script data-viz-lib="([a-z0-9]+)">', html_out)
    if "echarts" in page_libs:
        print(f"warning: page is {page_bytes/1024/1024:.2f} MB because ECharts (~1.1 MB) is embedded; "
              "prefer --kind line/bars/plot or Plot quick views unless ECharts features are needed", file=sys.stderr)
    elif page_bytes >= 450_000:
        print(f"note: page is {page_bytes/1024:.0f} KB; embedded libraries: {', '.join(page_libs) or 'none'}", file=sys.stderr)
    if args.verify:
        status = verify_page(out, args)
        if status:
            return status
    if not args.serve:
        return 0

    import http.server
    os.chdir(out.parent)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), http.server.SimpleHTTPRequestHandler)
    url = f"http://127.0.0.1:{server.server_address[1]}/{out.name}"
    print(f"preview: {url}")
    try:
        import webbrowser
        webbrowser.open(url)
    except Exception:
        pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
