"""Audit a workbook or populate formula caches from a disposable Calc export."""
import argparse
from copy import copy
from decimal import Decimal, InvalidOperation
from functools import cache
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET
from calc_text import CalcText, escaped_results, excel_result
from charts import audit_charts, save_with_charts
from package_io import check_conversion, editable, target, xml
from format_checks import array_cells, qualified_shared
from spills import check_markers, dynamic, metadata, unpaired_markers
from spill_values import inspect_spills
from table_columns import check_definitions, check_references
from table_refs import SheetTables, prepare_tables
from text_runs import decode_text

X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def worksheets(book):
    rels = {rel.get("Id"): rel for rel in xml(book, "xl/_rels/workbook.xml.rels")}
    for sheet in xml(book, "xl/workbook.xml").iter(X+"sheet"):
        rel = rels[sheet.get(RID)]
        if rel is None or rel.get("TargetMode") == "External":
            raise ValueError("invalid worksheet relationship")
        if rel.get("Type", "").endswith("/worksheet"):
            path = target("xl/workbook.xml", rel.get("Target"))
            yield path, sheet.get("name"), sheet.get("state", "visible")


def audit(book):
    summary = []
    sheets = list(worksheets(book))
    managed, columns, problems = {}, {}, {}
    for path, _, _ in sheets:
        try:
            managed[path] = SheetTables(book, path)
            for table in managed[path].tables.values():
                name = table.name.casefold()
                if name in columns:
                    raise ValueError(f"duplicate table name: {table.name}")
                columns[name] = {label.casefold() for label in table.names}
        except ValueError as exc:
            problems[path] = str(exc)
    for path, name, state in sheets:
        stats = dict(sheet=name, state=state, cells=0, formulas=0, missing=0, errors=0, examples=[])
        tables, parts = managed.get(path), None
        has_spills, markers = False, {}
        if path in problems:
            stats["invalid_tables"] = problems[path]
        with book.open(path) as stream:
            for _, cell in ET.iterparse(stream, tag=(X+"c", X+"tableParts"), events=("end",),
                                        resolve_entities=False, no_network=True):
                if cell.tag == X+"tableParts":
                    parts = cell
                    continue
                if tables and tables.watched:
                    tables.read(cell)
                stats["cells"] += 1
                value = cell.find(X+"v")
                kind = cell.get("t", "n")
                formula = cell.find(X+"f")
                error = None
                if formula is not None:
                    stats["formulas"] += 1
                    if dynamic(formula):
                        has_spills = True
                    if columns and tables and "[" in (formula.text or "") and "invalid_tables" not in stats:
                        try:
                            check_references(formula.text, columns, tables.tables.values(), cell.get("r", ""))
                        except ValueError as exc:
                            stats["invalid_tables"] = str(exc)
                    if qualified_shared(formula):
                        stats["incompatible_shared"] = stats.get("incompatible_shared", 0)+1
                        error = "sheet-qualified shared formula, see repair-shared"
                    if value is None or (not value.text and kind != "str"):
                        stats["missing"] += 1
                        error = error or "no cached result"
                if cell.get("cm") is not None and (formula is None or formula.get("t") != "array"):
                    markers[cell.get("r")] = cell.get("cm")
                if kind == "e":
                    stats["errors"] += 1
                    error = cell.findtext(X+"v", "error")
                if error and len(stats["examples"]) < 10:
                    stats["examples"].append([cell.get("r"), error])
                row = cell.getparent()
                row.remove(cell)
                while row.getprevious() is not None:
                    del row.getparent()[0]
        if tables:
            try:
                tables.check(book, parts)
                check_definitions(tables, columns)
            except ValueError as exc:
                stats["invalid_tables"] = str(exc)
        if has_spills or markers:
            try:
                if markers:
                    check_markers(markers, metadata(book)[1])
                if has_spills:
                    stats.update(inspect_spills(book, xml(book, path)))
            except ValueError as exc:
                stats["invalid_spills"] = str(exc)
        summary.append(stats)
    if not summary:
        raise ValueError("no supported worksheets")
    return summary


def has_faults(stats):
    faults = ("errors", "missing", "incompatible_shared", "invalid_tables", "invalid_spills", "stale_spills")
    return any(row.get(key) for row in stats for key in faults)


def transfer(sheet, original, calculated, stale=None, text_lookup=None):
    # Excel and Calc can disagree on part names and order. Match only by sheet name and cell.
    arrays = array_cells(original)
    if arrays and arrays != array_cells(calculated):
        raise ValueError(f"{sheet}: changed array result range after conversion")
    cache = {c.get("r"): c for c in calculated.iter(X+"c")
             if c.find(X+"f") is not None or c.get("r") in arrays}
    for cell in original.iter(X+"c"):
        address = cell.get("r")
        formula = cell.find(X+"f")
        if formula is None and address not in arrays:
            continue
        result = cache.get(address)
        if result is None:
            raise ValueError(f"{sheet}!{address}: formula not present after conversion")
        kind = result.get("t", "n")
        value = result.find(X+"v")
        if kind not in {"n", "str", "b"} or value is None or (not value.text and kind != "str"):
            raise ValueError(f"{sheet}!{address}: invalid formula result {result.findtext(X+'v')!r}")
        if kind == "str" and value.text and text_lookup:
            value.text = excel_result(value.text, sheet, address, text_lookup)
        old = cell.find(X+"v")
        if stale is not None:
            same = old is not None and cell.get("t", "n") == kind
            if same and kind == "n":
                try:
                    same = Decimal(old.text or "") == Decimal(value.text)
                except InvalidOperation:
                    same = False
            elif same and kind == "str":
                same = decode_text(old.text or "") == decode_text(value.text or "")
            elif same:
                same = old.text == value.text
            if not same:
                stale.append(f"{sheet}!{address}")
        cell.set("t", kind)
        if old is not None:
            cell.remove(old)
        if formula is None:
            cell.insert(0, copy(value))
        else:
            formula.addnext(copy(value))


def copy_book(book, dest, calculated=None, stale=None, text_lookup=None):
    sheets = {path: name for path, name, _ in worksheets(book)}
    results = {} if calculated is None else {name: path for path, name, _ in worksheets(calculated)}
    inputs = CalcText(book) if calculated is None else None
    qualified = False
    with ZipFile(dest, "x") as out:
        for info in book.infolist():
            path = info.filename
            if path not in sheets:
                out.writestr(copy(info), book.read(info))
                continue
            root = xml(book, path)
            if inputs is not None:
                markers = unpaired_markers(root)
                if markers:
                    check_markers(markers, metadata(book)[1])
                qualified |= prepare_tables(book, path, root)
                inputs.prepare(root)
                if qualified and inputs.inspects:
                    raise ValueError("formulas inspecting table expressions need the original spreadsheet engine")
            if root.find(".//"+X+"f") is None:
                out.writestr(copy(info), book.read(info))
                continue
            if calculated is None:
                arrays = array_cells(root)
                for cell in root.iter(X+"c"):
                    if cell.find(X+"f") is None and cell.get("r") not in arrays:
                        continue
                    cell.attrib.pop("t", None)
                    for v in cell.findall(X+"v"):
                        cell.remove(v)
            else:
                name = sheets[path]
                if name not in results:
                    raise ValueError(f"missing worksheet {name} after conversion")
                transfer(name, root, xml(calculated, results[name]), stale, text_lookup)
            data = ET.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)
            out.writestr(copy(info), data)


def recalc(book, output, timeout, stale=None):
    editable(book)
    check_conversion(book)
    blocked = ("_xmlsignatures/", "xl/vbaproject", "xl/externallinks/", "xl/connections.xml",
               "xl/macrosheets/", "xl/querytables/", "xl/pivotcache/")
    if any(name.lower().startswith(blocked) for name in book.namelist()):
        raise ValueError("signed, macro-enabled, pivot or linked workbook: use the original spreadsheet engine")
    if output.exists():
        raise ValueError("choose a new output path")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        source = folder / "input.xlsx"
        exported = folder / "out"
        exported.mkdir()
        copy_book(book, source)
        office = shutil.which("libreoffice") or shutil.which("soffice")
        if not office:
            raise ValueError("LibreOffice is required for recalc")
        deadline = monotonic()+timeout

        def convert(fmt):
            subprocess.run([office, "-env:UserInstallation=" + (folder / "profile").as_uri(),
                            "--headless", "--convert-to", fmt, "--outdir", str(exported), str(source)],
                           stdout=subprocess.DEVNULL, check=True, timeout=deadline-monotonic())
            path = exported / source.with_suffix("."+fmt).name
            if not path.is_file():
                raise ValueError("LibreOffice did not export a workbook")
            return path

        @cache
        def text_lookup():
            return escaped_results(convert("fods"))

        draft = folder / "result.xlsx"
        with ZipFile(convert("xlsx")) as calc:
            copy_book(book, draft, calc, stale, text_lookup)
        with ZipFile(draft) as result:
            stats = audit(result)
        if has_faults(stats):
            raise ValueError(json.dumps(stats, ensure_ascii=False))
        save_with_charts(draft, output)
        return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("inspect", "check", "verify", "recalc", "trial", "edit", "formula", "repair-shared"):
        cmd = commands.add_parser(action)
        cmd.add_argument("source", type=Path)
        if action in ("trial", "edit", "formula"):
            cmd.add_argument("data", type=Path, help="trial cases, input values or explicit formulas in JSON")
        if action == "formula":
            cmd.add_argument("--replace-values", action="store_true", help="also allow replacing existing constants")
            cmd.add_argument("--fill-missing", action="store_true", help="fill omitted cells inside existing template rows")
        if action in ("recalc", "edit", "formula", "repair-shared"):
            cmd.add_argument("output", type=Path)
        if action not in ("inspect", "check"):
            cmd.add_argument("--timeout", type=int, default=90)
    args = parser.parse_args()
    with ZipFile(args.source) as book:
        if args.action in ("trial", "edit", "formula", "repair-shared"):
            from scenarios import run
            raise SystemExit(run(book, args, worksheets, recalc))
        if args.action == "verify":
            if args.source.suffix.lower() != ".xlsx" or args.timeout <= 0:
                parser.error("verify needs .xlsx and a positive timeout")
            stale = []
            with TemporaryDirectory() as tmp:
                stats = recalc(book, Path(tmp)/"fresh.xlsx", args.timeout, stale)
            issues = audit_charts(args.source)
            print(json.dumps(dict(sheets=stats, stale_cells=stale, charts=issues), ensure_ascii=False))
            if stale or issues:
                raise SystemExit(1)
            return
        elif args.action == "recalc":
            if any(p.suffix.lower() != ".xlsx" for p in (args.source, args.output)) or args.timeout <= 0:
                parser.error("recalc needs two .xlsx paths and a positive timeout")
            stats = recalc(book, args.output, args.timeout)
        else:
            stats = audit(book)
    print(json.dumps(stats, ensure_ascii=False))
    if args.action == "check":
        issues = audit_charts(args.source)
        if issues:
            print(json.dumps(dict(charts=issues), ensure_ascii=False))
        if issues or has_faults(stats):
            raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, KeyError, OSError, ValueError, ET.XMLSyntaxError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from None
