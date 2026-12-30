"""Check the presentation package and its embedded Excel workbooks together."""
import argparse
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET
from openpyxl.utils.cell import range_boundaries

from package_io import REL, RID, relpath, target, xml
from validate import Schemas, audit

X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def rectangle(ref):
    if not re.fullmatch(r"\$?[A-Za-z]{1,3}\$?[1-9]\d{0,6}(?::\$?[A-Za-z]{1,3}\$?[1-9]\d{0,6})?", ref):
        return None
    left, top, right, bottom = range_boundaries(ref)
    if left <= right <= 16384 and top <= bottom <= 1048576:
        return left, top, right, bottom


def table_issues(book, name, malformed):
    tables = {n for n in book.namelist() if re.fullmatch(r"xl/tables/[^/]+\.xml", n)}
    sheets = [n for n in book.namelist() if re.fullmatch(r"xl/worksheets/[^/]+\.xml", n)]
    generated = re.fullmatch(r"Microsoft_Excel_Worksheet\d+\.xlsx", Path(name).name)
    expected = {}
    for part in sheets:
        if part in malformed:
            continue
        sheet = xml(book, part)
        relations = relpath(part)
        links = {}
        if relations in book.namelist():
            for rel in xml(book, relations).findall(REL+"Relationship"):
                if rel.get("Type", "").endswith("/table") and rel.get("TargetMode") != "External":
                    links[rel.get("Id")] = target(part, rel.get("Target", ""))
        for entry in sheet.findall(X+"tableParts/"+X+"tablePart"):
            if links.get(entry.get(RID+"id")) not in tables:
                yield part, "invalid worksheet table link"
        # Only the generator's dormant, single Table1 spans all chart data.
        # A real Excel table may cover an arbitrary subset of a worksheet.
        if (generated and len(sheets) == len(links) == len(tables) == 1
                and sheet.find(X+"tableParts") is None and set(links.values()) == tables):
            dim = sheet.find(X+"dimension")
            if dim is not None:
                expected[next(iter(tables))] = rectangle(dim.get("ref", ""))
    for part in sorted(tables - malformed):
        table = xml(book, part)
        bounds = rectangle(table.get("ref", ""))
        if table.tag != X+"table" or not bounds:
            yield part, "invalid table range"
            continue
        columns = table.find(X+"tableColumns")
        width = bounds[2] - bounds[0] + 1
        if (columns is None or len(columns.findall(X+"tableColumn")) != width
                or columns.get("count", str(width)) != str(width)):
            yield part, "table column count"
        if table.get("name") == "Table1" and expected.get(part) and bounds != expected[part]:
            yield part, "incomplete generated table range"


class Workbook(BytesIO):
    """Let the common package audit check the spreadsheet's main content type."""
    suffix = ".xlsx"


def workbook(name, data, schemas=None):
    stream = Workbook(data)
    try:
        issues, checked, skipped = audit(stream, schemas)
        malformed = {part for part, reason, *_ in issues if reason == "XML syntax"}
        with ZipFile(stream) as book:
            issues.extend(table_issues(book, name, malformed))
    except (BadZipFile, KeyError, ValueError, OSError, RuntimeError, ET.LxmlError):
        return [(name, "unreadable embedded workbook")], 0, []
    return ([(name+"!"+part, *issue) for part, *issue in issues], len(checked),
            [name+"!"+part for part in skipped])


def inspect(path, schemas):
    if path.suffix.lower() not in (".pptx", ".potx"):
        raise ValueError("expected PPTX or POTX input")
    issues, checked, skipped = audit(path, schemas)
    count = inner = 0
    with ZipFile(path) as deck:
        for name in deck.namelist():
            if name.lower().endswith(".xlsx"):
                problems, n, omitted = workbook(name, deck.read(name), schemas)
                issues.extend(problems)
                skipped.extend(omitted)
                count += 1
                inner += n
    return dict(issues=issues, workbooks=count, xsd_requested=schemas is not None,
                schema_checked=len(checked), embedded_schema_checked=inner, schema_skipped=skipped)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--original", type=Path, help="separate pre-existing findings")
    parser.add_argument("--final", action="store_true", help="fail on all findings")
    parser.add_argument("--schemas", type=Path, help="local ECMA-376 Part 4 fifth edition ZIP or its XSD ZIP")
    args = parser.parse_args()
    schemas = Schemas(args.schemas) if args.schemas else None
    report = inspect(args.source, schemas)
    inherited = []
    if args.original:
        baseline = Counter(inspect(args.original, schemas)["issues"])
        if any(reason in ("content type does not match extension", "expected one main part")
               for _, reason, *_ in baseline):
            raise ValueError("expected a matching PPTX or POTX original")
        current = Counter(report["issues"])
        inherited = list((current & baseline).elements())
        report["issues"] = list((current - baseline).elements())
    if schemas and not report["schema_checked"]:
        report["issues"].append(("schema", "no supported presentation parts"))
    report.update(inherited=inherited, preexisting=len(inherited))
    print(json.dumps(report, ensure_ascii=False))
    return int(bool(report["issues"] or args.final and inherited))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BadZipFile, KeyError, OSError, ValueError, ET.LxmlError) as exc:
        raise SystemExit(str(exc)) from None
