"""Patch a numeric chart source and every matching cached point without rebuilding the workbook."""
import argparse
from decimal import Decimal, InvalidOperation
from collections import defaultdict
from io import BytesIO
import json
from pathlib import Path
import posixpath
import re
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET
from package_io import RID, editable, relpath, save, target, xml

C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
CHART = re.compile(r"(?:word|ppt)/charts/[^/]+\.xml")
CELL = r"\$?([A-Za-z]{1,3})\$?([1-9][0-9]{0,6})"


def coord(col, row):
    n = 0
    for letter in col.upper():
        n = n*26+ord(letter)-64
    if n > 16384 or int(row) > 1048576:
        raise ValueError("cell out of bounds")
    return n, int(row)


def parse_range(ref):
    m = re.fullmatch(r"('(?:[^']|'')+'|[^'!\[\]:]+)!"+CELL+"(?::"+CELL+")?", ref)
    if not m:
        raise ValueError("use simple local A1 references")
    name = m[1][1:-1].replace("''", "'") if m[1].startswith("'") else m[1]
    a, b = coord(m[2], m[3])
    c, d = coord(m[4], m[5]) if m[4] else (a, b)
    if (c != a and b != d) or c < a or d < b:
        raise ValueError("chart must reference one row or column")
    return name, a, b, c, d


def embedded(package, part, root):
    data = root.find(C+"externalData")
    if data is None or relpath(part) not in package.namelist():
        return None
    for link in xml(package, relpath(part)):
        if (link.get("Id") == data.get(RID+"id") and link.get("Type", "").endswith("/package")
                and link.get("TargetMode") != "External"):
            return target(part, link.get("Target"))
    return None


def owners(package):
    parts = defaultdict(list)
    def relations(part, kind):
        if relpath(part) not in package.namelist():
            return {}
        return {r.get("Id"): target(part, r.get("Target")) for r in xml(package, relpath(part))
                if r.get("Type", "").endswith("/"+kind) and r.get("TargetMode") != "External"}

    main = "ppt/presentation.xml"
    if main in package.namelist():
        slides = relations(main, "slide")
        for number, slide in enumerate(xml(package, main).findall("{*}sldIdLst/{*}sldId"), 1):
            part = slides[slide.get(RID+"id")]
            charts = relations(part, "chart")
            if charts:
                for frame in xml(package, part).iterfind(".//{*}graphicFrame"):
                    props = frame.find("{*}nvGraphicFramePr/{*}cNvPr")
                    for item in frame.iter(C+"chart"):
                        shape = int(props.get("id")) if props is not None else None
                        parts[charts[item.get(RID+"id")]].append(dict(slide=number, shape=shape))
    else:
        main = "word/document.xml"
        charts = relations(main, "chart")
        w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        root = xml(package, main)
        paragraphs = {p: n for n, p in enumerate(root.iter(w+"p"), 1)}
        for item in root.iter(C+"chart"):
            p = next(item.iterancestors(w+"p"), None)
            parts[charts[item.get(RID+"id")]].append(dict(paragraph=paragraphs.get(p)))
    return parts


def inspect(package):
    attached = owners(package)
    for name in package.namelist():
        if not CHART.fullmatch(name):
            continue
        root = xml(package, name)
        if root.tag == C+"chartSpace":
            yield dict(chart=name, workbook=embedded(package, name, root), owners=attached.get(name, []),
                       ranges=[node.text for node in root.iter(C+"f")])


def unique_links(package, names):
    counts = dict.fromkeys(names, 0)
    for link in package.namelist():
        if not link.endswith(".rels"):
            continue
        folder, short = posixpath.split(link)
        owner = posixpath.join(posixpath.dirname(folder), short[:-5])
        for r in xml(package, link):
            if r.get("TargetMode") == "External" or not r.get("Target"):
                continue
            dest = target(owner, r.get("Target"))
            if dest in counts:
                counts[dest] += 1
    if any(value != 1 for value in counts.values()):
        raise ValueError("shared or unlinked chart/workbook: separate it before editing")


def update_chart(root, cell, value):
    sheet, col, row, right, bottom = parse_range(cell)
    if col != right or row != bottom:
        raise ValueError("edit one input cell")
    matches = 0
    if root.find(C+"pivotSource") is not None:
        raise ValueError("pivot chart requires native editing")
    for formula in root.iter(C+"f"):
        name, a, b, c, d = parse_range(formula.text or "")
        if name != sheet or not (a <= col <= c and b <= row <= d):
            continue
        ref = formula.getparent()
        if ref.tag != C+"numRef":
            raise ValueError("cell also supplies nonnumeric categories or labels")
        index = str(col-a+row-b)
        points = [p for p in ref.findall(C+"numCache/"+C+"pt") if p.get("idx") == index]
        if len(points) != 1 or points[0].find(C+"v") is None:
            raise ValueError("missing or ambiguous numeric cache point")
        points[0].find(C+"v").text = value
        matches += 1
    if not matches:
        raise ValueError("input cell is not a chart value")
    return sheet, matches


def update_book(data, sheet, cell, value):
    with ZipFile(BytesIO(data)) as book, TemporaryDirectory() as tmp:
        editable(book)
        if any(p.lower().startswith(("xl/externallinks/", "xl/vbaproject", "xl/pivotcache/",
                                     "xl/connections.", "xl/charts/")) for p in book.namelist()):
            raise ValueError("linked, macro, pivot or nested chart workbook requires native editing")
        main = "xl/workbook.xml"
        rels = {r.get("Id"): target(main, r.get("Target")) for r in xml(book, relpath(main))
                if r.get("Type", "").endswith("/worksheet") and r.get("TargetMode") != "External"}
        parts = [rels[n.get(RID+"id")] for n in xml(book, main).iter(X+"sheet") if n.get("name") == sheet]
        if len(parts) != 1:
            raise ValueError("missing or ambiguous worksheet")
        part = parts[0]
        for path in rels.values():
            if xml(book, path).find(".//"+X+"f") is not None:
                raise ValueError("formula dependencies require native recalculation")
        root = xml(book, part)
        if root.find(X+"sheetProtection") is not None:
            raise ValueError("protected worksheet")
        key = cell.rsplit("!", 1)[1].split(":")[0].replace("$", "").upper()
        rows = [n for n in root.iter(X+"c") if n.get("r") == key]
        if len(rows) != 1 or rows[0].get("t", "n") != "n" or rows[0].find(X+"v") is None:
            raise ValueError("expected one existing numeric source")
        rows[0].find(X+"v").text = value
        out = Path(tmp)/"data.xlsx"
        save(book, out, {part: root})
        return out.read_bytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("list").add_argument("source", type=Path)
    cmd = actions.add_parser("set")
    cmd.add_argument("source", type=Path)
    cmd.add_argument("output", type=Path)
    cmd.add_argument("chart")
    cmd.add_argument("cell")
    cmd.add_argument("value", type=Decimal)
    args = parser.parse_args()
    with ZipFile(args.source) as z:
        if args.action == "list":
            for row in inspect(z):
                print(json.dumps(row, ensure_ascii=False))
            return
        if (not args.value.is_finite() or not -307 <= args.value.adjusted() <= 307
                or len(args.value.as_tuple().digits) > 15):
            raise ValueError("use a finite Excel number of at most 15 significant digits")
        if not CHART.fullmatch(args.chart) or args.source.suffix.lower() != args.output.suffix.lower():
            raise ValueError("select a listed chart and preserve file type")
        root = xml(z, args.chart)
        if len(owners(z).get(args.chart, [])) != 1:
            raise ValueError("choose a chart with a single owner in the body or slides")
        book = embedded(z, args.chart, root)
        if not book or not book.lower().endswith(".xlsx"):
            raise ValueError("expected an embedded XLSX")
        unique_links(z, [args.chart, book])
        value = str(args.value)
        name, count = update_chart(root, args.cell, value)
        data = update_book(z.read(book), name, args.cell, value)
        save(z, args.output, {args.chart: root, book: data})
        print(json.dumps(dict(chart=args.chart, cell=args.cell, cache_points=count), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, InvalidOperation, KeyError, ValueError, OSError, ET.XMLSyntaxError) as exc:
        raise SystemExit(str(exc)) from None
