"""Change typed input cells in a copy, then verify user-defined results on disposable workbooks."""
from collections import defaultdict
import json
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook
from openpyxl.utils.cell import range_to_tuple

from format_checks import X, array_cells
from package_io import save, xml


def address(ref):
    if not isinstance(ref, str) or not re.fullmatch(r"(?:'(?:[^']|'')+'|[^'!]+)!\$?[A-Za-z]{1,3}\$?[1-9][0-9]*", ref):
        raise ValueError("use one sheet-qualified cell, e.g. Sales!B3")
    name, (x, y, _, _) = range_to_tuple(ref)
    if x > 16384 or y > 1048576:
        raise ValueError("address out of range")
    return name.replace("''", "'"), ref.rsplit("!", 1)[1].replace("$", "").upper()


def literal(cell, value):
    if cell.find(X+"f") is not None:
        raise ValueError("cannot overwrite formula "+cell.get("r"))
    if cell.find(X+"is/"+X+"r") is not None or cell.get("vm") or cell.get("cm"):
        raise ValueError("unsupported rich or metadata-bearing input")
    for node in cell.findall(X+"v")+cell.findall(X+"is"):
        cell.remove(node)
    cell.attrib.pop("t", None)
    if value is None:
        return
    if isinstance(value, str):
        if len(value) > 32767:
            raise ValueError("string exceeds cell limit")
        cell.set("t", "inlineStr")
        inline = ET.Element(X+"is")
        cell.insert(0, inline)
        ET.SubElement(inline, X+"t", {"{http://www.w3.org/XML/1998/namespace}space": "preserve"}).text = value
        return
    if type(value) not in (int, float, bool) or not math.isfinite(value):
        raise ValueError("expected a finite literal or null")
    if isinstance(value, bool):
        cell.set("t", "b")
        value = int(value)
    elif type(value) is int and len(str(abs(value))) > 15:
        raise ValueError("store long identifiers as strings")
    node = ET.Element(X+"v")
    node.text = str(value)
    cell.insert(0, node)


def edit(book, sheets, changes, dest):
    if not isinstance(changes, dict) or not changes:
        raise ValueError("supply a nonempty input mapping")
    by_sheet = defaultdict(dict)
    for ref, value in changes.items():
        sheet, cell = address(ref)
        if sheet not in sheets or cell in by_sheet[sheet]:
            raise ValueError("unknown or duplicate input: "+ref)
        by_sheet[sheet][cell] = value
    parts = {}
    for name, values in by_sheet.items():
        part = sheets[name]
        root = xml(book, part)
        if root.find(X+"sheetProtection") is not None:
            raise ValueError(f"{name}: protected worksheet")
        arrays = array_cells(root)
        seen = set()
        for cell in root.iter(X+"c"):
            key = cell.get("r")
            if key not in values:
                continue
            if key in seen or key in arrays:
                raise ValueError(f"{name}!{key}: duplicate address or array formula")
            if cell.get("t") == "s":
                strings = xml(book, "xl/sharedStrings.xml")
                item = strings[int(cell.findtext(X+"v"))]
                if item.find(X+"r") is not None:
                    raise ValueError(f"{name}!{key}: rich text requires a run-level edit")
            literal(cell, values[key])
            seen.add(key)
        if seen != values.keys():
            raise ValueError(f"{name}: edit existing inputs only, missing {sorted(values.keys()-seen)}")
        parts[part] = root
    save(book, dest, parts)


def compare(path, expected, tolerance):
    if not isinstance(expected, dict) or not expected:
        raise ValueError("supply nonempty expected outputs")
    book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    actual, mismatched = {}, []
    try:
        for ref, wanted in expected.items():
            name, key = address(ref)
            if name not in book.sheetnames:
                raise ValueError("unknown output: "+ref)
            cell = book[name][key]
            value = cell.value
            # recalc has already rejected missing caches. openpyxl reads
            # t="str" with an empty <v/> as None, just like a blank cell.
            if value is None and cell.data_type == "str":
                value = ""
            if not isinstance(value, (int, float, str, type(None))):
                raise ValueError(f"{ref}: use a text, boolean or numeric output")
            actual[ref] = value
            if type(value) in (int, float) and type(wanted) in (int, float):
                same = abs(value-wanted) <= tolerance
            else:
                same = type(value) is type(wanted) and value == wanted
            if not same:
                mismatched.append(ref)
    finally:
        book.close()
    return dict(actual=actual, mismatched=mismatched, passed=not mismatched)


def run(book, args, worksheets, recalc):
    if args.source.suffix.lower() != ".xlsx" or args.timeout < 1:
        raise ValueError("use trusted XLSX and a positive timeout")
    data = json.loads(args.data.read_text(encoding="utf-8-sig"))
    sheets = {name: path for path, name, _ in worksheets(book)}
    testing = args.action == "trial"
    if testing and (not isinstance(data, list) or not data):
        raise ValueError("expected a nonempty list of trial cases")
    if not testing and (args.output.suffix.lower() != ".xlsx" or args.output.exists()):
        raise ValueError("choose a new XLSX output path")
    results = []
    for n, case in enumerate(data if testing else [{"set": data}], 1):
        if not isinstance(case, dict) or set(case)-{"set", "expect", "tolerance"} or "set" not in case:
            raise ValueError("expected set and expect mappings")
        tolerance = case.get("tolerance", 0)
        if type(tolerance) not in (int, float) or not math.isfinite(tolerance) or tolerance < 0:
            raise ValueError("expected nonnegative numeric tolerance")
        if testing and not case.get("expect"):
            raise ValueError("supply expected results")
        with TemporaryDirectory() as tmp:
            draft = Path(tmp)/"edited.xlsx"
            edit(book, sheets, case["set"], draft)
            output = Path(tmp)/"result.xlsx" if testing else args.output
            with ZipFile(draft) as source:
                stats = recalc(source, output, args.timeout)
            if testing:
                results.append(dict(case=n, **compare(output, case["expect"], tolerance)))
            else:
                print(json.dumps(stats, ensure_ascii=False))
                return 0
    print(json.dumps(results, ensure_ascii=False))
    return int(any(not row["passed"] for row in results))
