"""Compare/refresh chart caches without replacing the chart, drawing or theme."""
import json
import re
import shutil
from urllib.parse import unquote
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook

from chart_data import C, compare, values
from package_io import CT, TYPES, save, xml


def chart_parts(archive):
    """Chart names and folders vary. Resolve the declared type of each part."""
    types = xml(archive, TYPES)
    overrides = {unquote(e.get("PartName", "").lstrip("/")): e.get("ContentType", "")
                 for e in types.findall(CT+"Override")}
    defaults = {e.get("Extension", "").lower(): e.get("ContentType", "")
                for e in types.findall(CT+"Default")}
    parts = set()
    for path in archive.namelist():
        kind = overrides.get(path, defaults.get(path.rsplit(".", 1)[-1].lower(), ""))
        if (kind.lower().endswith((".drawingml.chart+xml", ".chartex+xml"))
                or re.fullmatch(r"xl/charts/chart(?:Ex)?\d+\.xml", path)):
            parts.add(path)
    return parts


def source(book, ref, formula, numeric):
    try:
        return values(book, formula, numeric), numeric
    except ValueError:
        if not numeric or ref.getparent().tag != C+"cat":
            raise
        # Some writers store digit-only text categories such as "002" in
        # numRef. Compare their labels literally, never as series numbers.
        labels = values(book, formula, False)
        if any(label is not None and not re.fullmatch("[0-9]+", label) for label in labels):
            raise
        return labels, False


def update(cache, data):
    # Preserve point-specific formats and extension nodes for surviving points.
    old = {int(pt.get("idx")): pt for pt in cache.findall(C+"pt")}
    for child in list(cache):
        if child.tag in (C+"ptCount", C+"pt"):
            cache.remove(child)
    index = 1 if cache.find(C+"formatCode") is not None else 0
    cache.insert(index, ET.Element(C+"ptCount", val=str(len(data))))
    for i, val in enumerate(data):
        if val is None:
            continue
        point = old.get(i)
        if point is None:
            point = ET.Element(C+"pt", idx=str(i))
            ET.SubElement(point, C+"v")
        node = point.find(C+"v")
        if node is None:
            raise ValueError("malformed cache point")
        node.text = val
        index += 1
        cache.insert(index, point)


def audit_charts(path, refreshed=None):
    findings = []
    changes = {}
    with ZipFile(path) as archive:
        parts = chart_parts(archive)
        if not parts:
            return findings
        book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
        try:
            for part in sorted(parts):
                root = xml(archive, part)
                if root.tag != C+"chartSpace":
                    findings.append(dict(part=part, issue="unsupported chart format"))
                    continue
                for ref in root.iter(C+"numRef", C+"strRef", C+"multiLvlStrRef"):
                    formula = ref.findtext(C+"f") or ""
                    numeric = ref.tag == C+"numRef"
                    key = C+("numCache" if numeric else "strCache")
                    cache = ref.find(key)
                    try:
                        if ref.tag == C+"multiLvlStrRef" or root.find(C+"pivotSource") is not None:
                            raise ValueError("hierarchical or pivot chart")
                        data, numeric_compare = source(book, ref, formula, numeric)
                        if compare(cache, data, numeric_compare):
                            continue
                        if refreshed is None:
                            raise ValueError("chart cache differs from cells")
                        if cache is None:
                            cache = ET.Element(key)
                            ref.find(C+"f").addnext(cache)
                        update(cache, data)
                        changes[part] = root
                    except ValueError as exc:
                        findings.append(dict(part=part, reference=formula, issue=str(exc)))
        finally:
            book.close()
        if refreshed is not None and not findings and changes:
            save(archive, refreshed, changes)
    return findings


def save_with_charts(draft, output):
    """Refresh chart caches in the private draft directory before publishing a new copy."""
    updated = draft.with_name("charts.xlsx")
    issues = audit_charts(draft, updated)
    if issues:
        raise ValueError(json.dumps(issues, ensure_ascii=False))
    if updated.exists():
        draft = updated
        if audit_charts(draft):
            raise ValueError("chart cache failed round-trip verification")
    with draft.open("rb") as src, output.open("xb") as dst:
        try:
            shutil.copyfileobj(src, dst)
            dst.flush()
        except BaseException:
            dst.close()
            output.unlink(missing_ok=True)
            raise
