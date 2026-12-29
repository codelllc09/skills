"""Transfer table values or compare two revisions. Only these workflows need the exchange group."""
import argparse
import csv
from difflib import unified_diff
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

from package_io import xml
from review import MAIN, TEXT, W, stories, text
from tables import top_table


def values(path, sheet, cell_range):
    from openpyxl import load_workbook
    from openpyxl.utils.cell import range_boundaries
    # Consume only a bounded rectangle. Do not recalculate or follow workbook links.
    book = load_workbook(path, read_only=True, data_only=False, keep_links=False)
    cached = None
    try:
        if sheet is None and len(book.sheetnames) != 1:
            raise ValueError("choose a worksheet with --sheet")
        page = book[sheet or book.sheetnames[0]]
        if not cell_range:
            raise ValueError("specify --range so an inaccurate worksheet dimension cannot truncate input")
        left, top, right, bottom = range_boundaries(cell_range)
        if (None in (left, top, right, bottom) or not 1 <= left <= right <= 16384 or not 1 <= top <= bottom <= 1048576
                or right-left >= 63 or bottom-top >= 32767 or (right-left+1)*(bottom-top+1) > 100000):
            raise ValueError("choose a smaller rectangular range suitable for a Word table")
        bounds = dict(min_col=left, min_row=top, max_col=right, max_row=bottom)
        rows = list(page.iter_rows(**bounds))
        if len(rows) != bottom-top+1 or any(len(row) != right-left+1 for row in rows):
            raise ValueError("the selected rectangle extends past the saved worksheet rows")
        formulas = any(c.data_type == "f" for row in rows for c in row)
        if formulas:
            cached = load_workbook(path, read_only=True, data_only=True, keep_links=False)
            saved = list(cached[page.title].iter_rows(**bounds))
            if len(saved) != len(rows) or any(len(row) != right-left+1 for row in saved):
                raise ValueError("incomplete cached worksheet values")
        data = []
        for i, row in enumerate(rows):
            line = []
            for j, c in enumerate(row):
                v = saved[i][j] if c.data_type == "f" else c
                if v.data_type == "e" or c.data_type == "f" and v.value is None:
                    raise ValueError(f"missing or error value at {c.coordinate}; recalculate the source first")
                line.append("" if v.value is None else str(v.value))
            data.append(line)
        if not any(any(row) for row in data):
            raise ValueError("no spreadsheet values")
        return data, formulas
    finally:
        if cached is not None:
            cached.close()
        book.close()


def final(p):
    math = "{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath"
    line = []
    for n in p.iter(*TEXT, math):
        if (next(n.iterancestors(W+"p"), None) is not p
                or next(n.iterancestors(W+"del", W+"moveFrom", math), None) is not None):
            continue
        if n.tag == math:
            line.append(ET.tostring(n, method="c14n", exclusive=True).decode())
        else:
            line.append(text(n))
    return "".join(line)


def export_table(path, number):
    with ZipFile(path) as package:
        table = top_table(xml(package, MAIN), number)
    if next(table.iter("{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath"), None) is not None:
        raise ValueError("convert the equations to explicit text before exporting a CSV")
    if (next(table.iter(W+"gridBefore", W+"gridAfter", W+"hMerge", W+"cellMerge", W+"cellDel",
                        W+"cellIns", W+"trPrChange", W+"tcPrChange"), None) is not None
            or any(n.tag not in (W+"tblPr", W+"tblGrid", W+"tr") for n in table)
            or any(n.tag in (W+"ins", W+"del") for n in table.iterfind(W+"tr/"+W+"trPr/*"))
            or any(n.tag not in (W+"tc", W+"trPr", W+"tblPrEx") for n in table.iterfind(W+"tr/*"))
            or len(list(table.iter(W+"tbl"))) != 1):
        raise ValueError("choose a single complete table without nested or revised cells")
    width = len(table.findall(W+"tblGrid/"+W+"gridCol"))
    rows = []
    for tr in table.findall(W+"tr"):
        row = []
        for cell in tr.findall(W+"tc"):
            span = cell.find(W+"tcPr/"+W+"gridSpan")
            n = int(span.get(W+"val", "0")) if span is not None else 1
            if not 1 <= n <= width or any(t.tag not in {W+"p", W+"tcPr"} for t in cell):
                raise ValueError("unsupported cell structure")
            row.extend(["\n".join(final(p) for p in cell.findall(W+"p"))]+[""]*(n-1))
        if not width or len(row) != width:
            raise ValueError("unexpected row width")
        rows.append(row)
    if not rows:
        raise ValueError("no table rows")
    return rows


def lines(path):
    with ZipFile(path) as package:
        for name in sorted(stories(package)):
            yield "["+name+"]\n"
            for p in xml(package, name).iter(W+"p"):
                yield final(p)+"\n"


def compare(a, b, output, text_only):
    if output.exists():
        raise ValueError("choose a new comparison directory")
    with TemporaryDirectory(dir=output.parent) as work:
        folder = Path(work)
        result = folder/"comparison"
        result.mkdir()
        diff = unified_diff(list(lines(a)), list(lines(b)), fromfile=a.name, tofile=b.name)
        (result/"text.diff").write_text("".join(diff), encoding="utf-8")
        pages = []
        if not text_only:
            from PIL import Image, ImageChops
            def render(path, name):
                dest = result/name
                # Separate folders avoid filename collisions even for two revisions of the same name.
                cp = subprocess.run([sys.executable, str(Path(__file__).with_name("preview.py")), str(path), str(dest)],
                                    stdout=subprocess.PIPE, check=True, text=True, timeout=420)
                return [dest/f"page-{i+1}.png" for i in range(json.loads(cp.stdout)["pages"])]
            left, right = render(a, "before"), render(b, "after")
            for i in range(max(len(left), len(right))):
                row = {"page": i+1}
                if i >= min(len(left), len(right)):
                    row["status"] = "added" if i >= len(left) else "removed"
                else:
                    with Image.open(left[i]) as x, Image.open(right[i]) as y:
                        if x.size != y.size:
                            row["status"] = "resized"
                        else:
                            delta = ImageChops.difference(x.convert("RGB"), y.convert("RGB"))
                            box = delta.getbbox()
                            row["status"] = "changed" if box else "same"
                            if box:
                                row["box"] = list(box)
                                delta.save(result/f"difference-{i+1}.png")
                pages.append(row)
            (result/"pages.json").write_text(json.dumps(pages), encoding="utf-8")
        output.mkdir()
        for path in result.iterdir():
            shutil.move(str(path), str(output/path.name))
    return {"text_changed": bool((output/"text.diff").stat().st_size), "pages": pages}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    actions = p.add_subparsers(dest="action", required=True)
    for action in ("sheet", "csv", "compare"):
        cmd = actions.add_parser(action)
        cmd.add_argument("source", type=Path)
        if action == "compare":
            cmd.add_argument("after", type=Path)
            cmd.add_argument("--text-only", action="store_true")
        elif action == "sheet":
            cmd.add_argument("--sheet")
            cmd.add_argument("--range", required=True, help="for example B2:E9")
        else:
            cmd.add_argument("--table", type=int, required=True)
        cmd.add_argument("output", type=Path)
    args = p.parse_args()
    if args.action == "compare":
        result = compare(args.source, args.after, args.output, args.text_only)
    else:
        if args.action == "sheet":
            data, cached = values(args.source, args.sheet, args.range)
            with args.output.open("x", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        else:
            data = export_table(args.source, args.table)
            with args.output.open("x", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerows(data)
        result = {"rows": len(data), "columns": len(data[0])}
        if args.action == "sheet":
            result["uses_cached_values"] = cached
    print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, OSError, ValueError, KeyError, ET.LxmlError, subprocess.SubprocessError, ImportError) as exc:
        raise SystemExit(str(exc)) from None
