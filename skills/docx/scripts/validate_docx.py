"""Validate a Word package and its embedded XLSX data without opening Office."""
import argparse
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import re
from urllib.parse import unquote
from zipfile import BadZipFile, ZipFile
from zlib import error as CompressionError

from lxml import etree as ET

from chart_edit import CELL, X, coord
from format_checks import W
from package_io import CT, REL, RID, TYPES, relpath, target, xml
from opc_schemas import Schemas
from validate import STRICT_R, audit as audit_package

WORKBOOK = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TABLE = "application/vnd.openxmlformats-officedocument.spreadsheetml.table+xml"
PARTS = {WORKBOOK+".main+xml": "workbook", TABLE: "table",
         "application/vnd.openxmlformats-officedocument.spreadsheetml.chartsheet+xml": "chartsheet",
         "application/vnd.openxmlformats-officedocument.spreadsheetml.dialogsheet+xml": "dialogsheet",
         "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml": "worksheet"}
STRICT_X = "{http://purl.oclc.org/ooxml/spreadsheetml/main}"
DOCUMENT_ROOTS = {W+"document", "{http://purl.oclc.org/ooxml/wordprocessingml/main}document"}
UNCHECKED_MAIN = "main part not checked by Transitional schemas"
MAX_BOOK = 32 * 1024 * 1024
MAX_UNPACKED = 64 * 1024 * 1024


class Workbook(BytesIO):
    suffix = ".xlsx"


def rectangle(ref):
    """Tables span rectangles, unlike chart series which span a single row or column."""
    match = re.fullmatch(CELL+"(?::"+CELL+")?", ref, re.ASCII)
    if match:
        left, top = coord(match[1], match[2])
        right, bottom = coord(match[3], match[4]) if match[3] else (left, top)
        if left <= right and top <= bottom:
            return left, top, right, bottom
    raise ValueError("invalid table range")


def table_issues(part, root):
    ns = X if root.tag == X+"table" else STRICT_X
    try:
        left, top, right, bottom = rectangle(root.get("ref", ""))
    except ValueError:
        yield (part, "invalid table range", root.get("ref"))
        return
    width = right-left+1
    columns = root.find(ns+"tableColumns")
    count = columns.get("count", str(width)) if columns is not None else ""
    if (not re.fullmatch(r"\+?[0-9]+", count.strip()) or int(count) != width
            or len(columns.findall(ns+"tableColumn")) != width):
        yield (part, "table columns disagree with range", width)
    for auto in root.findall(ns+"autoFilter"):
        if "ref" not in auto.attrib:
            continue
        try:
            a, b, c, d = rectangle(auto.get("ref"))
            if (a, b, c) == (left, top, right) and d <= bottom:
                continue
        except ValueError:
            pass
        yield (part, "invalid table filter range", auto.get("ref"))


def part_types(package):
    types = {}
    for entry in xml(package, TYPES).findall(CT+"Override"):
        if not entry.get("ContentType"):
            raise ValueError("missing ContentType in "+TYPES)
        types[unquote(entry.get("PartName", "").lstrip("/"))] = entry.get("ContentType")
    return types


def sheet_issues(book, part, root, kinds):
    """A relationship may resolve to an existing part of the wrong kind."""
    ns = STRICT_X if root.tag.startswith(STRICT_X) else X
    if root.tag == ns+"workbook" and root.find(ns+"sheets/"+ns+"sheet") is None:
        yield (part, "missing workbook sheets")
    refs = {}
    path = relpath(part)
    if path in book.NameToInfo:
        for link in xml(book, path).findall(REL+"Relationship"):
            role = link.get("Type", "").rsplit("/", 1)[-1]
            if role not in ("worksheet", "table", "chartsheet", "dialogsheet", "xlMacrosheet", "xlIntlMacrosheet"):
                continue
            destination = target(part, link.get("Target", "")) if link.get("TargetMode") != "External" else None
            if not destination or role in ("worksheet", "table", "chartsheet", "dialogsheet") and kinds.get(destination) != role:
                yield (path, "wrong "+role+" target", link.get("Id"))
            else:
                refs[link.get("Id")] = role
    for node in root.iter(X+"sheet", STRICT_X+"sheet", X+"tablePart", STRICT_X+"tablePart"):
        key = node.get(RID+"id") or node.get(STRICT_R+"id")
        if not key or key not in refs or (refs[key] == "table") != node.tag.endswith("}tablePart"):
            yield (part, "invalid sheet or table link", key)


def structure(book, types, bad_xml):
    kinds = {n: PARTS[mime] for n, mime in types.items() if mime in PARTS}
    for n in book.namelist():
        if re.fullmatch(r"xl/tables/[^/]+\.xml", n, re.I):
            kinds.setdefault(n, "table")
    for part, kind in kinds.items():
        if part not in book.NameToInfo or part in bad_xml:
            continue
        root = xml(book, part)
        if root.tag not in (X+kind, STRICT_X+kind):
            yield (part, "invalid "+kind+" root")
        elif kind == "table":
            yield from table_issues(part, root)
        else:
            yield from sheet_issues(book, part, root, kinds)


def workbook(name, data, schemas=None):
    """Reuse package checks on a bounded in-memory copy. Never resolve external data or recurse."""
    if len(data) > MAX_BOOK:
        return [(name, "embedded XLSX exceeds review limit")], [], []
    inner = Workbook(data)
    try:
        with ZipFile(inner) as book:
            if sum(item.file_size for item in book.infolist()) > MAX_UNPACKED:
                return [(name, "uncompressed XLSX exceeds review limit")], [], []
            types = part_types(book)
            problems, checked, skipped = audit_parts(inner, book, schemas, document=False)
            malformed = {p[0] for p in problems if p[1] == "XML syntax"}
            problems.extend(structure(book, types, malformed))
    except (BadZipFile, CompressionError, ValueError, KeyError, OSError, RuntimeError, ET.LxmlError) as exc:
        return [(name, "unreadable embedded XLSX", type(exc).__name__)], [], []
    return ([(name+"!"+part, *details) for part, *details in problems],
            [name+"!"+part for part in checked], [name+"!"+part for part in skipped])


def require_valid(name, data):
    issues, _, _ = workbook(name, data)
    if issues:
        raise ValueError(f"{issues[0][0]}: {issues[0][1]}")
    return data


def audit_parts(path, package, schemas, *, document):
    """Check the main part before counting metadata or embedded parts as validated."""
    issues, checked, skipped = audit_package(path, schemas)
    links = xml(package, "_rels/.rels").findall(REL+"Relationship") if "_rels/.rels" in package.NameToInfo else ()
    targets = [target("", link.get("Target")) for link in links
               if link.get("Type", "").endswith("/officeDocument") and link.get("TargetMode") != "External"
               and link.get("Id") and link.get("Target")]
    main = targets[0] if len(targets) == 1 else None
    if schemas and main not in checked:
        issues.append((main or "_rels/.rels", UNCHECKED_MAIN))
    if document and main in package.NameToInfo and not any(p[:2] == (main, "XML syntax") for p in issues):
        # The namespace schema also accepts unrelated roots such as w:styles.
        with package.open(main) as stream:
            _, root = next(ET.iterparse(stream, events=("start",), no_network=True, resolve_entities=False))
            if root.tag not in DOCUMENT_ROOTS:
                issues.append((main, "invalid Word document root"))
    if getattr(schemas, "expanded", False):
        schemas.check_package(package, issues, checked, skipped)
    return issues, checked, skipped


def audit(path, schemas=None, *, only=None, baseline=False):
    with ZipFile(path) as package:
        books = {name for name, mime in part_types(package).items() if mime == WORKBOOK}
        problems, checked, skipped = audit_parts(path, package, schemas, document=True) if only is None else ([], [], [])
        books.update(n for n in package.namelist() if n.lower().endswith(".xlsx"))
        if only is not None:
            if baseline and only not in package.NameToInfo:
                return [], [], []
            if only not in books or only not in package.NameToInfo:
                raise ValueError("select an embedded XLSX part in this document")
            books = {only}
        for name in sorted(books):
            if name not in package.NameToInfo:
                continue  # Missing overrides are already reported by the outer package audit.
            if package.getinfo(name).file_size > MAX_BOOK:
                problems.append((name, "embedded XLSX exceeds review limit"))
                continue
            issues, validated, unknown = workbook(name, package.read(name), schemas)
            problems.extend(issues)
            checked.extend(validated)
            skipped.extend(unknown)
    return problems, checked, skipped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--original", type=Path, help="separate inherited findings")
    parser.add_argument("--final", action="store_true", help="also fail on inherited findings")
    parser.add_argument("--schemas", type=Path, help="local Part 4 ZIP, Transitional XSD ZIP or prepared OPC directory")
    parser.add_argument("--workbook", help="check only the named embedded XLSX part")
    args = parser.parse_args()
    if args.workbook is not None and args.final:
        parser.error("--final requires checking the entire document")
    schemas = Schemas(args.schemas) if args.schemas else None
    issues, checked, skipped = audit(args.source, schemas, only=args.workbook)
    inherited = []
    if args.original:
        old, _, _ = audit(args.original, schemas, only=args.workbook, baseline=True)
        # Unavailable validation is not an inherited markup finding.
        baseline = Counter(item for item in old if item[1] != UNCHECKED_MAIN)
        current = Counter(issues)
        inherited = list((current & baseline).elements())
        issues = list((current - baseline).elements())
    if schemas and not checked:
        issues.append(("schema", "no supported parts"))
    schema_set = "none" if schemas is None else "part4+opc" if schemas.expanded else "part4"
    print(json.dumps(dict(issues=issues, preexisting=len(inherited), inherited=inherited, workbook=args.workbook,
                          schema_set=schema_set, schema_checked=len(checked), schema_skipped=skipped), ensure_ascii=False))
    return int(bool(issues or args.final and inherited))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BadZipFile, CompressionError, KeyError, ValueError, OSError, RuntimeError, ET.LxmlError) as exc:
        raise SystemExit(str(exc)) from None
