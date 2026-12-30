"""Check the presentation package and its embedded Excel workbooks together."""
import argparse
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET
from openpyxl.utils.cell import range_boundaries

from format_checks import A, C, P, slide_id, slide_index
from package_io import REL, RID, relpath, target, xml
from presentation_types import audit_presentation
from validate import STRICT_R, Schemas, audit

X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
STRICT_X = "{http://purl.oclc.org/ooxml/spreadsheetml/main}"


def rectangle(ref):
    if not re.fullmatch(r"\$?[A-Za-z]{1,3}\$?[1-9]\d{0,6}(?::\$?[A-Za-z]{1,3}\$?[1-9]\d{0,6})?", ref):
        return None
    left, top, right, bottom = range_boundaries(ref)
    if left <= right <= 16384 and top <= bottom <= 1048576:
        return left, top, right, bottom


def relationships(book, names, part):
    path = relpath(part)
    if path not in names:
        return {}
    return {r.get("Id"): (r.get("Type", "").rsplit("/", 1)[-1], target(part, r.get("Target")))
            for r in xml(book, path).findall(REL+"Relationship")
            if r.get("TargetMode") != "External" and r.get("Target")}


def table_issues(book, name, malformed):
    names = set(book.namelist())
    tables = {n for n in names if re.fullmatch(r"xl/tables/[^/]+\.xml", n)}
    sheets = {}
    for role, main in relationships(book, names, "").values():
        if role != "officeDocument" or main in malformed or main not in names:
            continue  # The package audit reports missing or malformed targets.
        root = xml(book, main)
        if root.tag not in (X+"workbook", STRICT_X+"workbook"):
            yield main, "invalid workbook root"
            continue
        ns = root.tag.removesuffix("workbook")
        refs = relationships(book, names, main)
        entries = root.findall(ns+"sheets/"+ns+"sheet")
        if not entries:
            yield main, "empty sheet list"
        for row in entries:
            rid = row.get(RID+"id") or row.get(STRICT_R+"id")
            kind, part = refs.get(rid, (None, None))
            if kind not in ("worksheet", "chartsheet", "dialogsheet") or part not in names:
                yield main, "invalid sheet link", rid
            elif part in sheets:
                yield main, "duplicate sheet target", rid
            else:
                sheets[part] = ns+kind
    generated = re.fullmatch(r"Microsoft_Excel_Worksheet\d+\.xlsx", Path(name).name)
    expected = {}
    for part, tag in sheets.items():
        if part in malformed:
            continue
        sheet = xml(book, part)
        if sheet.tag != tag:
            yield part, "invalid sheet root"
            continue
        if tag not in (X+"worksheet", STRICT_X+"worksheet"):
            continue
        ns = tag.removesuffix("worksheet")
        links = {rid: dest for rid, (role, dest) in relationships(book, names, part).items() if role == "table"}
        tables.update(dest for dest in links.values() if dest in names)
        for entry in sheet.findall(ns+"tableParts/"+ns+"tablePart"):
            if links.get(entry.get(RID+"id") or entry.get(STRICT_R+"id")) not in tables:
                yield part, "invalid worksheet table link"
        # Only the generator's dormant, single Table1 spans all chart data.
        # A real Excel table may cover an arbitrary subset of a worksheet.
        if (generated and len(sheets) == len(links) == len(tables) == 1
                and sheet.find(ns+"tableParts") is None and set(links.values()) == tables):
            dim = sheet.find(ns+"dimension")
            if dim is not None:
                expected[next(iter(tables))] = rectangle(dim.get("ref", ""))
    for part in sorted(tables - malformed):
        table = xml(book, part)
        bounds = rectangle(table.get("ref", ""))
        if table.tag not in (X+"table", STRICT_X+"table") or not bounds:
            yield part, "invalid table range"
            continue
        ns = table.tag.removesuffix("table")
        columns = table.find(ns+"tableColumns")
        width = bounds[2] - bounds[0] + 1
        if (columns is None or len(columns.findall(ns+"tableColumn")) != width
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
            if hasattr(schemas, "check_package"):
                schemas.check_package(book, checked, issues)
            issues.extend(table_issues(book, name, malformed))
    except (BadZipFile, KeyError, ValueError, OSError, RuntimeError, ET.LxmlError):
        return [(name, "unreadable embedded workbook")], 0, []
    return ([(name+"!"+part, *issue) for part, *issue in issues], len(checked),
            [name+"!"+part for part in skipped])


def chart_owners(deck):
    """Resolve a chart by slide ID and placement, independently of editor-assigned file names."""
    main = "ppt/presentation.xml"
    rows, slides = slide_index(xml(deck, main), xml(deck, relpath(main)))
    owners, links = {}, {}

    def resolve(part, node, kind):
        rid = node.get(RID+"id")
        if part not in links:
            rels = xml(deck, relpath(part)).findall(REL+"Relationship")
            links[part] = {r.get("Id"): r for r in rels}
            if len(links[part]) != len(rels):
                raise ValueError("duplicate relationship")
        link = links[part][rid]
        if not rid or link.get("Type") != RID[1:-1]+"/"+kind or link.get("TargetMode") == "External":
            raise ValueError("ambiguous chart binding")
        return target(part, link.attrib["Target"])

    for number, row in enumerate(rows, 1):
        slide = target(main, slides[row.get(RID+"id")].attrib["Target"])
        root = xml(deck, slide)
        for pos, ref in enumerate(root.iter(C+"chart"), 1):
            chart = resolve(slide, ref, "chart")
            data = xml(deck, chart).findall(C+"externalData")
            if not data:
                continue
            node, = data
            book = resolve(chart, node, "package")
            if not book.lower().endswith(".xlsx"):
                continue
            frame = next(ref.iterancestors(P+"graphicFrame"), None)
            if book in owners or frame is None or frame.getparent().tag != P+"spTree":
                owners[book] = None
                continue
            off = frame.find(P+"xfrm/"+A+"off")
            ext = frame.find(P+"xfrm/"+A+"ext")
            if off is None or ext is None:
                owners[book] = None
                continue
            bounds = off.attrib["x"], off.attrib["y"], ext.attrib["cx"], ext.attrib["cy"]
            owners[book] = (slide_id(row), pos, bounds), dict(slide=number, chart=pos)
    return owners


def problem_keys(deck, digests):
    if not digests:
        return {}
    try:
        owners = chart_owners(deck)
    except (KeyError, ValueError, ET.LxmlError):
        # Incomplete relationships cannot justify matching renamed workbooks.
        owners = {}
    keys = {}
    for name, digest in digests.items():
        binding, location = owners.get(name) or (name, None)
        keys[name] = (digest, binding), location
    return keys


def inspect(path, schemas, keys=None):
    if path.suffix.lower() not in (".pptx", ".potx"):
        raise ValueError("expected PPTX or POTX input")
    issues, checked, skipped = audit_presentation(path, schemas)
    count = inner = 0
    with ZipFile(path) as deck:
        digests = {}
        if hasattr(schemas, "check_package"):
            schemas.check_package(deck, checked, issues)
        for name in deck.namelist():
            if name.lower().endswith(".xlsx"):
                data = deck.read(name)
                problems, n, omitted = workbook(name, data, schemas)
                if problems and keys is not None:
                    digests[name] = sha256(data).digest()
                issues.extend(problems)
                skipped.extend(omitted)
                count += 1
                inner += n
        if keys is not None:
            keys.update(problem_keys(deck, digests))
    return dict(issues=issues, workbooks=count, xsd_requested=schemas is not None,
                schema_checked=len(checked), embedded_schema_checked=inner, schema_skipped=skipped)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--original", type=Path, help="separate pre-existing findings")
    parser.add_argument("--final", action="store_true", help="fail on all findings")
    parser.add_argument("--schemas", type=Path, help="local ECMA-376 Part 4 ZIP, its XSD ZIP or a prepared OPC directory")
    args = parser.parse_args()
    expanded = args.schemas and args.schemas.is_dir()
    if expanded:
        from opc_schemas import PackageSchemas
        schemas = PackageSchemas(args.schemas)
    else:
        schemas = Schemas(args.schemas) if args.schemas else None
    old, new = {}, {}
    report = inspect(args.source, schemas, new if args.original else None)
    report["schema_set"] = "part4+opc" if expanded else "part4" if schemas else "none"
    inherited = []
    if args.original:
        baseline = Counter(inspect(args.original, schemas, old)["issues"])
        if any(reason in ("content type does not match extension", "expected one main part")
               for _, reason, *_ in baseline):
            raise ValueError("expected a matching PPTX or POTX original")
        sources = {key: name for name, (key, _) in old.items()}
        added, renamed = [], set()
        locations = {}
        for item in report["issues"]:
            part, sep, inner = item[0].partition("!")
            path = sources.get(new[part][0]) if part in new else part
            key = (path+sep+inner, *item[1:]) if path else None
            if key and baseline[key]:
                baseline[key] -= 1
                inherited.append(item)
                if path != part:
                    renamed.add(part)
            else:
                added.append(item)
                if part in new and new[part][1] is not None:
                    locations[part] = new[part][1]
        report["issues"] = added
        report["renamed_workbooks"] = len(renamed)
        if locations:
            report["workbook_locations"] = locations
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
