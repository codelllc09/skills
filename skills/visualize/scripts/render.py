#!/usr/bin/env python3
"""Render an HTML fragment as a standalone visualization page (runtime CSS/JS inlined).

Usage: render.py <fragment.html|-> [destination.html] [--kind KIND] [--title T] [--verify]
       render.py output.html (--trend | --matrix | --points | --lookup | --rates) <input.csv|-> [--columns NAME ...] [--verify]
Contract: fragment is not a full document; see SKILL.md.
"""
from __future__ import annotations

import argparse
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

if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8")
            except Exception:
                pass

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
FIGURE_MODULES = {"analytics": ("box", "interval", "funnel", "dots"), "geo": ("geo",), "linked": ("linked",), "procedures": ("process", "clocks", "requests"), "operations": ("queue", "order")}
KINDS = tuple(k for group in FIGURE_MODULES.values() for k in group) + ("compare", "draws", "stacked", "border", "rates", "seating", "slots", "projection", "angles", "route", "share", "folds", "field", "blend", "walk", "plane", "lineage", "breakdown", "layers", "threshold", "scene", "matchups", "ring", "viewport", "pivot", "sets", "gantt", "line", "sequence", "matrix", "bars", "paired", "bridge", "histogram", "timeline",
         "graph", "flow", "scatter", "regions", "steps", "calendar", "waterfall", "flame", "stack", "form", "pick")
MAX_FRAGMENT_BYTES = 1_000_000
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
    "img-src data: blob: https:; font-src data: https://cdn.jsdelivr.net https://unpkg.com "
    "https://fonts.gstatic.com https://fonts.googleapis.com https://fonts.bunny.net; "
    "connect-src https://cdn.jsdelivr.net https://unpkg.com https://cdnjs.cloudflare.com https://esm.sh; "
    "frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"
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
        raise SystemExit("fragment must not contain doctype/html/head/body")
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


def csv_view(path: Path, columns: list[str] | None, title: str, trend: bool, lang: str | None,
             *, long_fields=None, matrix=False, points_only=False, indexed=False, unit="", source="",
             gap=None, above=None, below=None, rates=False, where=None, agg=None, summary="") -> str:
    """Map CSV fields directly to existing views. No implicit fill, aggregation or rebasing."""
    import math
    def tr(hant, hans, en):
        return en if lang == "en" else hans if lang in ("zh-CN", "zh-Hans") else hant

    if long_fields and (columns or len(long_fields)!=3 or len(set(long_fields))!=3):
        raise ValueError("--long needs three distinct fields, without --columns")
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
    if not (trend or matrix) and (unit or long_fields):
        raise ValueError("--long and --unit require --trend or --matrix")
    if agg and (not long_fields or agg not in ("sum","mean","min","max","count")):
        raise ValueError("--agg needs --long and one of sum, mean, min, max, count")
    if rates and (long_fields or trend or matrix or points_only or (columns and len(columns)!=4)):
        raise ValueError("--rates needs four fields: row column part total")
    fields, rows = csv_records(path, long_fields or columns, allow_stdin=True, where=where)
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
        return prefix + embedded_data("source", spec) + js + '\n</script>\n'

    if not (trend or matrix or points_only or rates):
        data = {"title": title, "fields": fields, "rows": [[r[k] for k in fields] for r in rows]}
        return emit(data, 'Viz.scene({title:source.title,note:source.note,takeaway:source.takeaway,draw(_,ui){ui.table(source.fields,source.rows,'
                          '{search:true,filters:true,sort:true,pageSize:30})}},"#fig");')

    pattern = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
    def number(text):
        if not pattern.fullmatch(text):
            raise ValueError("select numeric series with --columns or --long (empty cells mean missing)")
        value = float(text)
        if not math.isfinite(value):
            raise ValueError("invalid numeric range")
        return value

    if rates:
        if len(fields)!=4:
            raise ValueError("--rates expects four fields. Use --columns ROW COLUMN PART TOTAL")
        row, col, part, total = fields
        # Keep only aggregate counts in the page. Never average per-row percentages.
        cells = {}
        for rec in rows:
            k = rec[row].strip(), rec[col].strip()
            if not all(k):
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
        a, b, val = fields
        cells, row_keys, col_keys = {}, {}, {}
        for r in rows:
            i,j = r[a].strip(), r[b].strip()
            if not i or not j:
                raise ValueError("--long expects nonempty axis and series labels")
            if agg:
                entries=cells.setdefault((i,j),[])
                text=r[val].strip()
                if text:
                    entries.append(1 if agg=="count" else number(text))
            else:
                if (i,j) in cells:
                    raise ValueError("--long: duplicate position and series. Pick --agg explicitly")
                cells[i,j] = r[val].strip()
            row_keys[i] = col_keys[j] = None
        if agg:
            import statistics
            f={"sum":math.fsum,"mean":statistics.mean,"min":min,"max":max,"count":len}[agg]
            try:
                cells={k:str(f(v)) if v or agg=="count" else "" for k,v in cells.items()}
            except OverflowError as err:
                raise ValueError("aggregate exceeds numeric range") from err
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
    if not names or (trend and len(raw)<2):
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
    options["labels"] = [raw[i] for i in order]
    for k,name in enumerate(names):
        points = [reading(i,k) for i in order]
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
    elif len(names)>1:
        note.append(tr("各圖縱軸獨立", "各图纵轴独立", "Each panel has its own vertical scale"))
    if gap is not None:
        note.append(tr("斷線間隔","断线间隔","Breaks for gaps")+" > "+str(gap).removesuffix(".0")+options['durationUnit'])
    if any(None in p['data'] for p in options['panels']):
        note.append(tr("空缺處斷線", "缺测处断线", "Gaps indicate missing readings"))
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
                  geo_fields: list[str] | None = None, source: str = "") -> str:
    """Accept one authored JS configuration expression. Never evaluate it in Python."""
    code = code.strip().removesuffix(";").strip()
    if not code or re.search(r"</?script\b", code, re.I):
        raise ValueError("--kind expects one JS object expression, without script tags")
    prefix = embedded_csv(csv_path, columns) if csv_path else ""
    if source:
        prefix += embedded_data("sourceCaption", source)
        code = ("(spec=>({...spec,note:[spec.note,sourceCaption].filter(Boolean).join(' · ')}))(" + code + ")")
    if geo_path:
        prefix += embedded_geo(geo_path, geo_fields)
        if kind == "geo":
            code = "({...(" + code + "),geojson:geoData})"
    return (f'<div id="fig"></div>\n<script type="module">\n{prefix}'
            f'Viz.{kind}(\n{code}\n,"#fig");\n</script>\n')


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


def render(source: str, title: str, lang: str | None = None) -> str:
    css = (ASSETS / "runtime.css").read_text(encoding="utf-8")
    js = (ASSETS / "runtime.js").read_text(encoding="utf-8").replace("</script", "<\\/script")
    if re.search(r"\bViz\s*[.\[]", source):
        css += "\n" + (ASSETS / "figures.css").read_text(encoding="utf-8")
        figures = (ASSETS / "figures.js").read_text(encoding="utf-8")
        modules = []
        used = set(re.findall(r"\bViz\s*\.\s*(\w+)", source))
        dynamic = re.search(r"\bViz\s*\[", source)
        for name, exports in FIGURE_MODULES.items():
            if dynamic or used.intersection(exports):
                modules.append((ASSETS / f"{name}.js").read_text(encoding="utf-8"))
                css += "\n" + (ASSETS / f"{name}.css").read_text(encoding="utf-8")
        js += "\n" + figures.replace("/* bundled modules */", ",\n".join(modules)).replace("</script", "<\\/script")
    if not lang:
        hint = re.search(r'data-viz-lang="(zh-Hant|zh-TW|zh-Hans|zh-CN|en)"', source)
        if hint:
            lang = hint.group(1)
    if not lang:
        lang = ("zh-Hant" if re.search("[與圖趨線數據價較選擇時開關顯檔階動標註詢區體樣點單種務總級節備錄戶組見範寬調資]", source)
                else "zh-CN" if re.search(r"[\u4e00-\u9fff]", source) else "en")
    return f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{html.escape(CSP, quote=True)}">
<title>{html.escape(title)}</title>
<style>
{css}
</style></head>
<body>
<script>
{js}
</script>
{source}
</body></html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("fragment", type=Path, help="HTML fragment, - for stdin, or output.html with --kind")
    parser.add_argument("destination", type=Path, nargs="?", help="output standalone HTML file")
    parser.add_argument("--auto-dir", action="store_true", help="choose a new project or Pi session path for a bare filename")
    parser.add_argument("--title", help="document title; defaults to first heading or file name")
    parser.add_argument("--csv", type=Path, help="embed a UTF-8 CSV as csvRows (strings) for use with --kind")
    quick = parser.add_mutually_exclusive_group()
    quick.add_argument("--trend",type=Path,help="CSV to linked plots. First field is the axis, remaining fields are numbers")
    quick.add_argument("--lookup",type=Path,help="CSV to a searchable, sortable table with category filters")
    quick.add_argument("--points", type=Path, help="numeric CSV pairs as a measured point chart with no interpolated lines")
    quick.add_argument("--matrix", type=Path, help="CSV heatmap. Row labels in the first column, or use --long")
    quick.add_argument("--rates",type=Path,help="pooled count ratios by category. Use --columns ROW COLUMN PART TOTAL")
    parser.add_argument("--where", action="append", nargs=2, metavar=("FIELD","VALUE"), help="CSV views only: exact match, repeat for AND")
    parser.add_argument("--agg", choices=("sum","mean","min","max","count"), help="combine --long entries by group, ignoring blanks. count counts present cells")
    parser.add_argument("--columns", nargs="+", help="only embed these CSV columns")
    parser.add_argument("--long", nargs=3, metavar=("ROW", "SERIES", "VALUE"), help="map three fields to a trend or heatmap")
    parser.add_argument("--index", action="store_true", help="compare trends from a common base of 100 and keep raw values")
    parser.add_argument("--gap", type=float, help="break a trend across gaps longer than this many minutes, days, months or axis units")
    threshold = parser.add_mutually_exclusive_group()
    threshold.add_argument("--above", type=float, help="mark readings strictly above this limit and report the longest runs")
    threshold.add_argument("--below", type=float, help="mark readings strictly below this limit and report the longest runs")
    parser.add_argument("--unit", default="", help="unit of raw trend or matrix values")
    parser.add_argument("--source", default="", help="short source caption for a CSV view or figure")
    parser.add_argument("--summary", default="", help="show the main finding or recommendation as plain text above a CSV view")
    parser.add_argument("--geojson", type=Path, help="embed GeoJSON as geoData, automatically used by --kind geo")
    parser.add_argument("--geo-fields", nargs="+", help="GeoJSON properties to keep (default: name value)")
    parser.add_argument("--kind", choices=KINDS, help="stdin contains a figure configuration instead of HTML")
    parser.add_argument("--serve", action="store_true", help="serve the rendered page locally and open a browser")
    parser.add_argument("--port", type=int, default=0, help="--serve port, 0 picks a free port")
    parser.add_argument("--check", action="store_true", help="validate the fragment offline without rendering")
    parser.add_argument("--verify", action="store_true", help="open the result in a fresh headless browser for layout and JS checks")
    parser.add_argument("--shots", type=Path, help="save viewport images while verifying (implies --verify)")
    parser.add_argument("--lang", choices=("zh-Hant","zh-TW","zh-Hans","zh-CN","en"), help="document language")
    args = parser.parse_args()
    quick_input = args.trend or args.lookup or args.matrix or args.points or args.rates
    if (args.where or args.agg or args.summary) and not quick_input:
        parser.error("--where, --agg and --summary require a CSV view")
    if not quick_input and (args.long or args.index or args.unit or any(z is not None for z in (args.gap,args.above,args.below))):
        parser.error("--long, --index, --unit, --gap, --above and --below are for CSV views")
    if args.source and not (args.kind or quick_input):
        parser.error("--source needs a CSV view or --kind")
    if quick_input:
        if (args.csv or args.kind or args.geojson or args.check or args.destination or
                args.fragment.suffix.lower() not in (".html",".htm") or args.fragment.name.lower().endswith(".fragment.html")):
            parser.error("use render.py output.html with --trend, --points, --matrix, --rates or --lookup and one CSV")
        args.title = args.title or (args.fragment.stem if quick_input == Path("-") else quick_input.stem)
        args.destination, args.fragment = args.fragment, Path("-")
        args.csv = quick_input
    elif args.csv and not args.kind:
        parser.error("--csv requires --kind")
    if args.columns and not args.csv:
        parser.error("--columns requires --csv")
    if args.geojson and not args.kind:
        parser.error("--geojson requires --kind")
    if args.geo_fields and not args.geojson:
        parser.error("--geo-fields requires --geojson")
    if args.shots:
        args.verify = True
    if args.check and args.verify:
        parser.error("--check and --verify are mutually exclusive")
    if args.kind and args.fragment != Path("-"):
        if (args.destination or args.check or sys.stdin.isatty()
            or args.fragment.suffix.lower() not in (".html", ".htm")
            or args.fragment.name.lower().endswith(".fragment.html")):
            parser.error("--kind expects stdin. Use: render.py - output.html --kind KIND")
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
                                   gap=args.gap, above=args.above, below=args.below, rates=bool(args.rates), where=args.where, agg=args.agg,
                                   summary=args.summary)
            elif args.kind:
                if args.csv and args.csv.resolve() in (args.destination.resolve(), args.destination.with_suffix(".fragment.html").resolve()):
                    raise ValueError("--csv input must be different from the output")
                if args.geojson and args.geojson.resolve() in (args.destination.resolve(), args.destination.with_suffix(".fragment.html").resolve()):
                    raise ValueError("--geojson input must be different from the output")
                content = figure_source(args.kind, content, args.csv, columns=args.columns,
                                        geo_path=args.geojson, geo_fields=args.geo_fields, source=args.source)
            if len(content.encode("utf-8")) > MAX_FRAGMENT_BYTES:
                parser.error("expanded fragment exceeds 1 MB")
        except ValueError as exc:
            parser.error(str(exc))
        args.fragment = args.destination.with_suffix(".fragment.html")
        if args.fragment.is_symlink() or args.destination.is_symlink() or args.fragment == args.destination:
            parser.error("invalid fragment target")
        if DOC_RE.search(content):
            parser.error("fragment must not contain doctype/html/head/body")
        source = content
    else:
        source = read_fragment(args.fragment)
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
    html_out = render(source, title, args.lang)
    if piped:
        args.fragment.write_text(source, encoding="utf-8")
    out.write_text(html_out, encoding="utf-8")
    print(f"rendered: {out.resolve()}", flush=True)
    if args.verify:
        cmd = [sys.executable, str(ROOT / "scripts/run.py"), "check", str(out)]
        if args.shots:
            cmd.extend(["--shots", str(args.shots)])
        proc = subprocess.run(cmd)
        if proc.returncode:
            return proc.returncode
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
