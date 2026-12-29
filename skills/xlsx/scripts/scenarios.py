"""Change typed input cells in a copy, then verify user-defined results on disposable workbooks."""
from collections import defaultdict
from datetime import date, datetime, time
import json
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook
from openpyxl.styles.numbers import BUILTIN_FORMATS, is_datetime
from openpyxl.utils.cell import get_column_letter, range_to_tuple
from openpyxl.utils.datetime import CALENDAR_MAC_1904, CALENDAR_WINDOWS_1900, to_excel

from cells import describe, get_style
from charts import affected_series, chart_parts, save_with_charts
from format_checks import X, array_cells, bounds
from formulas import drop_chain, fill_blanks, repair_shared, replace, reusable_formula_count
from package_io import check_conversion, relpath, save, xml
from spills import check_ids, check_markers, metadata, spill_cells, unpaired_markers
from spill_edit import refresh
from spill_values import inspect_spills
from table_columns import TableInputs, plan_headers, rename_headers, update_totals
from table_refs import sheet_tables
from text_runs import edit_run, encode_text, shared_item


def unique_mapping(pairs):
    mapping = {}
    for key, value in pairs:
        if key in mapping:
            raise ValueError("duplicate JSON key: "+key)
        mapping[key] = value
    return mapping


def address(ref):
    if not isinstance(ref, str) or not re.fullmatch(r"(?:'(?:[^']|'')+'|[^'!]+)!\$?[A-Za-z]{1,3}\$?[1-9][0-9]*", ref):
        raise ValueError("use one sheet-qualified cell, e.g. Sales!B3")
    name, (x, y, _, _) = range_to_tuple(ref)
    if x > 16384 or y > 1048576:
        raise ValueError("address out of range")
    return name.replace("''", "'"), ref.rsplit("!", 1)[1].replace("$", "").upper()


def calendar_day(value):
    text = value.get("date")
    if set(value) != {"date"} or not isinstance(text, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        raise ValueError('use {"date":"YYYY-MM-DD"} for a calendar date')
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ValueError("invalid calendar date: "+text) from None


def date_settings(book):
    props = xml(book, "xl/workbook.xml").find(X+"workbookPr")
    mac = props is not None and props.get("date1904") in ("1", "true")
    styles = xml(book, "xl/styles.xml")
    codes = dict(BUILTIN_FORMATS)
    for item in styles.findall(X+"numFmts/"+X+"numFmt"):
        codes[int(item.get("numFmtId"))] = item.get("formatCode")
    return CALENDAR_MAC_1904 if mac else CALENDAR_WINDOWS_1900, styles, codes


def date_serial(value, cell, root, settings):
    epoch, styles, codes = settings
    fmt = int(get_style(cell, root, styles).get("numFmtId", "0"))
    if is_datetime(codes.get(fmt, "")) not in ("date", "datetime"):
        raise ValueError(f"{cell.get('r')}: choose a date-formatted cell")
    serial = to_excel(calendar_day(value), epoch)
    if serial < 1:
        raise ValueError("date precedes the first supported day of this workbook")
    return int(serial)


def literal(cell, value, rich=None):
    if cell.find(X+"f") is not None:
        raise ValueError("cannot overwrite formula "+cell.get("r"))
    if cell.get("vm") or cell.get("cm"):
        raise ValueError("unsupported metadata-bearing input")
    inline = edit_run(rich, value) if rich is not None else None
    for node in cell.findall(X+"v")+cell.findall(X+"is"):
        cell.remove(node)
    cell.attrib.pop("t", None)
    if value is None:
        return
    if isinstance(value, str):
        if len(value) > 32767:
            raise ValueError("string exceeds cell limit")
        cell.set("t", "inlineStr")
        if inline is None:
            inline = ET.Element(X+"is")
            ET.SubElement(inline, X+"t", {"{http://www.w3.org/XML/1998/namespace}space": "preserve"}).text = encode_text(value)
        cell.insert(0, inline)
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


def check_ranges(root, values):
    merges = root.findall(X+"mergeCells/"+X+"mergeCell")
    shared = root.findall(".//"+X+"f[@t='shared'][@ref]")
    if not merges and not shared:
        return
    positions = {key: bounds(key)[:2] for key in values}
    for merge in merges:
        left, top, right, bottom = bounds(merge.get("ref", ""))
        for key, (x, y) in positions.items():
            if left <= x <= right and top <= y <= bottom and (x, y) != (left, top):
                raise ValueError(f"{key}: merged cell, edit {get_column_letter(left)}{top} instead")
    for group in shared:
        left, top, right, bottom = bounds(group.get("ref"))
        for key, (x, y) in positions.items():
            if left <= x <= right and top <= y <= bottom:
                raise ValueError(f"{key}: cannot edit inside shared formula range {group.get('ref')}")


def other_formulas(stream):
    """Scan references on other sheets one row at a time."""
    for _, row in ET.iterparse(stream, tag=X+"row", events=("end",), resolve_entities=False, no_network=True):
        yield from row.iter(X+"f")
        row.clear()
        while row.getprevious() is not None:
            del row.getparent()[0]


def simple_parts(book, sheets, extras):
    plain = {"[Content_Types].xml", "_rels/.rels", "xl/_rels/workbook.xml.rels", "xl/workbook.xml",
             "xl/styles.xml", "xl/sharedStrings.xml", "xl/theme/theme1.xml", "xl/calcChain.xml",
             "docProps/core.xml", "docProps/app.xml", "docProps/custom.xml"}
    for part, _ in sheets.values():
        plain.update((part, relpath(part)))
    other = set(book.namelist())-plain-extras
    charts = chart_parts(book) if other else set()
    if any(not re.fullmatch(r"xl/(?:drawings/(?:drawing\d+\.xml|_rels/drawing\d+\.xml\.rels)"
                            r"|printerSettings/printerSettings\d+\.bin)", path) for path in other-charts):
        return None
    return charts


def note_parts(book):
    """Allow legacy cell comments but keep controls out of the local path."""
    notes = set()
    for path in book.namelist():
        if re.fullmatch(r"xl/comments\d+\.xml", path):
            notes.add(path)
        elif re.fullmatch(r"xl/drawings/vmlDrawing\d+\.vml", path):
            root = xml(book, path)
            shapes = set(root.iter("{urn:schemas-microsoft-com:vml}shape"))
            clients = list(root.iter("{urn:schemas-microsoft-com:office:excel}ClientData"))
            if (shapes and len(shapes) == len(clients) and {c.getparent() for c in clients} == shapes
                    and all(c.get("ObjectType") == "Note" for c in clients)
                    and root.find(".//{*}FmlaLink") is None):
                notes.add(path)
    return notes


def local_validation(book, name, root, sheets, values, tables, anchors):
    # Direct chart references still need fresh points even if no formula changes.
    point = None
    if len(values) == 1:
        (key, value), = values.items()
        if isinstance(value, str):
            point = (name, *bounds(key)[:2])
    if (len(sheets) > 1 or anchors) and not point:
        return None, 0
    scope = None
    extras = note_parts(book) if point else set()
    if tables or (point and len(sheets) > 1):
        try:
            scope = TableInputs(book, sheets, name, tables)
        except ValueError:
            return None, 0
        extras.update(scope.parts)
    ids = set()
    if point and (anchors or len(sheets) > 1):
        path, ids = metadata(book)
        if ids:
            extras.add(path)
    check_ids(anchors, ids)
    charts = simple_parts(book, sheets, extras)
    if charts is None:
        return None, 0
    count = reusable_formula_count(root.iter(X+"f"), sheets, name, point, anchors, scope)
    if count is None:
        return None, 0
    for owner, (part, _) in sheets.items():
        if owner != name:
            if ids:
                sheet = xml(book, part)
                check_markers(unpaired_markers(sheet), ids)
                groups, _ = spill_cells(sheet)
                check_ids(groups, ids)
                if reusable_formula_count(sheet.iter(X+"f"), sheets, owner, point, groups, scope) is None:
                    return None, 0
                continue
            with book.open(part) as stream:
                if reusable_formula_count(other_formulas(stream), sheets, owner, point, tables=scope) is None:
                    return None, 0
    check_conversion(book)
    return ("charts" if charts else "local"), count


def edit(book, sheets, changes, *, allow_local=False, formulas=False, replace_values=False, fill_missing=False):
    if not isinstance(changes, dict) or not changes:
        raise ValueError("supply a nonempty input mapping")
    by_sheet = defaultdict(dict)
    for ref, value in changes.items():
        sheet, cell = address(ref)
        if sheet not in sheets or cell in by_sheet[sheet]:
            raise ValueError("unknown or duplicate input: "+ref)
        by_sheet[sheet][cell] = value
    parts, strings, summary, calendar = {}, None, None, None
    renames = {}
    for name, values in by_sheet.items():
        part, state = sheets[name]
        root = xml(book, part)
        if root.find(X+"sheetProtection") is not None:
            raise ValueError(f"{name}: protected worksheet")
        check_ranges(root, values)
        tables = sheet_tables(book, part, root)
        update_totals(tables, values, formulas, parts)
        plan_headers(tables, values, formulas, renames)
        anchors, spilled = spill_cells(root)
        markers = unpaired_markers(root)
        if markers:
            check_markers(markers, metadata(book)[1])
        for key in values.keys() & spilled.keys():
            raise ValueError(f"{name}!{key}: cannot edit a dynamic spill result")
        local, cached = None, 0
        if allow_local and len(by_sheet) == 1:
            local, cached = local_validation(book, name, root, sheets, values, tables, anchors)
        arrays = {} if local or anchors else array_cells(root)
        seen = set()
        count = 0
        for count, cell in enumerate(root.iter(X+"c"), 1):
            if local and cell.get("t") == "e":
                local = None
            key = cell.get("r")
            if key not in values:
                continue
            if key in seen or key in arrays:
                raise ValueError(f"{name}!{key}: duplicate address or array formula")
            if (cached or len(sheets) > 1) and cell.get("t") not in ("s", "inlineStr"):
                local = None
            item = cell.find(X+"is")
            if cell.get("t") == "s":
                if strings is None:
                    strings = xml(book, "xl/sharedStrings.xml")
                item = shared_item(strings, cell.findtext(X+"v"))
            if item is not None and (item.find(X+"rPh") is not None or item.find(X+"phoneticPr") is not None):
                raise ValueError(f"{name}!{key}: cannot overwrite phonetic text")
            rich = item if item is not None and item.find(X+"r") is not None else None
            if formulas:
                if rich is not None:
                    raise ValueError(f"{name}!{key}: cannot overwrite rich text")
                replace(cell, values[key], sheets, replace_values)
            else:
                value = values[key]
                if isinstance(value, dict):
                    if calendar is None:
                        calendar = date_settings(book)
                    value = date_serial(value, cell, root, calendar)
                literal(cell, value, rich)
            seen.add(key)
        if seen != values.keys():
            missing = {k: v for k, v in values.items() if k not in seen}
            if not (formulas and fill_missing):
                raise ValueError(f"{name}: edit existing cells only, missing {sorted(missing)}")
            fill_blanks(root, missing, sheets)
        if anchors and not local:
            path, ids = metadata(book)
            check_ids(anchors, ids)
            if formulas or len(sheets) != 1 or simple_parts(book, sheets, {path}) is None:
                raise ValueError("complex dynamic workbook needs the original spreadsheet engine")
            check_conversion(book)
            resized = refresh(book, part, root, anchors, spilled, values)
            local, cached = "spills", len(anchors)
            count = sum(1 for _ in root.iter(X+"c"))
        parts[part] = root
        if local:
            summary = [dict(sheet=name, state=state, cells=count, formulas=cached, missing=0, errors=0,
                            examples=[], validation=local, changed=sorted(seen))]
            if local == "spills":
                summary[0]["resized"] = resized
    rename_headers(book, sheets, parts, renames)
    return parts, summary


def compare(path, expected, tolerance):
    if not isinstance(expected, dict) or not expected:
        raise ValueError("supply nonempty expected outputs")
    book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    actual, mismatched, texts = {}, [], {}
    try:
        for ref, wanted in expected.items():
            name, key = address(ref)
            if name not in book.sheetnames:
                raise ValueError("unknown output: "+ref)
            cell = book[name][key]
            value = cell.value
            # The reader normalizes shared strings differently from inline
            # strings and formula caches. Decode the original XML exactly once.
            if isinstance(value, str) and "_" in value:
                if name not in texts:
                    targets = [k for owner, k in map(address, expected) if owner == name]
                    with ZipFile(path) as archive:
                        rows = describe(archive, SimpleNamespace(sheet=name, cells=targets))
                        texts[name] = {row["cell"]: row["value"] for row in rows}
                value = texts[name][key]
            # recalc has already rejected missing caches. openpyxl reads
            # t="str" with an empty <v/> as None, just like a blank cell.
            if value is None and cell.data_type == "str":
                value = ""
            if isinstance(wanted, dict):
                calendar_day(wanted)
            if isinstance(value, datetime):
                if value.time() != time.min:
                    raise ValueError(f"{ref}: non-midnight timestamps need a separate check")
                value = value.date()
            if isinstance(value, date):
                value = {"date": value.isoformat()}
            elif not isinstance(value, (int, float, str, type(None))):
                raise ValueError(f"{ref}: use a date, text, boolean or numeric output")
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
    entries = list(worksheets(book))
    sheets = {name: (path, state) for path, name, state in entries}
    if (any(not name for name in sheets) or len({name.casefold() for name in sheets}) != len(entries)
            or len({row[0] for row in entries}) != len(entries)):
        raise ValueError("ambiguous worksheet names or parts")
    testing = args.action == "trial"
    if not testing and (args.output.suffix.lower() != ".xlsx" or args.output.exists()):
        raise ValueError("choose a new XLSX output path")
    repairing = args.action == "repair-shared"
    data = None if repairing else json.loads(args.data.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_mapping)
    if testing and (not isinstance(data, list) or not data):
        raise ValueError("expected a nonempty list of trial cases")
    results = []
    for n, case in enumerate(data if testing else [{"set": data}], 1):
        if not isinstance(case, dict) or set(case)-{"set", "expect", "tolerance"} or "set" not in case:
            raise ValueError("expected set and expect mappings")
        tolerance = case.get("tolerance", 0)
        if type(tolerance) not in (int, float) or not math.isfinite(tolerance) or tolerance < 0:
            raise ValueError("expected nonnegative numeric tolerance")
        if testing and not case.get("expect"):
            raise ValueError("supply expected results")
        patch = args.action == "formula"
        if repairing:
            parts, local = repair_shared(book, sheets), None
        else:
            parts, local = edit(book, sheets, case["set"], allow_local=args.action == "edit",
                                formulas=patch, replace_values=patch and args.replace_values,
                                fill_missing=patch and args.fill_missing)
        selected = None
        if local is not None and local[0]["validation"] == "charts":
            selected = affected_series(book, sheets, local[0]["sheet"], local[0]["changed"])
            if not selected:
                local[0]["validation"] = "local"
        if local is not None and local[0]["validation"] == "local":
            # save reopens and compares the changed part byte-for-byte.
            save(book, args.output, parts)
            print(json.dumps(local, ensure_ascii=False))
            return 0
        with TemporaryDirectory() as tmp:
            draft = Path(tmp)/"edited.xlsx"
            keep = drop_chain(book, parts) if patch or repairing else None
            save(book, draft, parts, keep=keep)
            del parts
            output = Path(tmp)/"result.xlsx" if testing else args.output
            if local is not None:
                if local[0]["validation"] == "spills":
                    with ZipFile(draft) as source:
                        report = inspect_spills(source, xml(source, sheets[local[0]["sheet"]][0]))
                    if report["checked_spills"] != local[0]["formulas"] or report.get("stale_spills"):
                        raise ValueError("dynamic spill failed round-trip verification")
                    local[0].update(report)
                save_with_charts(draft, output, selected=selected)
                stats = local
            else:
                with ZipFile(draft) as source:
                    stats = recalc(source, output, args.timeout)
            if testing:
                results.append(dict(case=n, **compare(output, case["expect"], tolerance)))
            else:
                print(json.dumps(stats, ensure_ascii=False))
                return 0
    print(json.dumps(results, ensure_ascii=False))
    return int(any(not row["passed"] for row in results))
