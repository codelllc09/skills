"""Compare/refresh chart caches without replacing the chart, drawing or theme."""
import re
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook

from chart_data import C, compare, values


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
        parts = [p for p in archive.namelist() if re.fullmatch(r"xl/charts/[^/]+\.xml", p)]
        if not parts:
            return findings
        book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
        try:
            for part in parts:
                root = ET.fromstring(archive.read(part), ET.XMLParser(resolve_entities=False, no_network=True))
                if root.tag != C+"chartSpace":
                    if "chartEx" in part:
                        findings.append(dict(part=part, issue="unsupported extended chart"))
                    continue
                for ref in root.iter(C+"numRef", C+"strRef", C+"multiLvlStrRef"):
                    formula = ref.findtext(C+"f") or ""
                    numeric = ref.tag == C+"numRef"
                    key = C+("numCache" if numeric else "strCache")
                    cache = ref.find(key)
                    try:
                        if ref.tag == C+"multiLvlStrRef" or root.find(C+"pivotSource") is not None:
                            raise ValueError("hierarchical or pivot chart")
                        data = values(book, formula, numeric)
                        if compare(cache, data, numeric):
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
            with ZipFile(refreshed, "x") as out:
                for info in archive.infolist():
                    root = changes.get(info.filename)
                    data = archive.read(info) if root is None else ET.tostring(
                        root, encoding="UTF-8", xml_declaration=True, standalone=True)
                    out.writestr(info, data)
    return findings
