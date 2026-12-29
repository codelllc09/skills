"""Inspect saved Excel spill ranges without trusting Calc to infer spill sizes."""
import re

from format_checks import X, array_cells, bounds
from package_io import relpath, target, xml

MAIN = "xl/workbook.xml"
DA = "{http://schemas.microsoft.com/office/spreadsheetml/2017/dynamicarray}"
DYNAMIC = re.compile(r"_xlfn\.(?:_xlws\.)?(?:FILTER|SEQUENCE|UNIQUE|SORT|SORTBY|ANCHORARRAY)\(", re.I)


def dynamic_ids(root):
    """cm and metadata type numbers start at one. The future-data index starts at zero."""
    types = [n.get("name") for n in root.findall(X+"metadataTypes/"+X+"metadataType")]
    groups = root.findall(X+"futureMetadata[@name='XLDAPR']")
    if len(groups) != 1:
        return set()
    records = groups[0].findall(X+"bk")
    ids = set()
    for i, block in enumerate(root.findall(X+"cellMetadata/"+X+"bk"), 1):
        for record in block.findall(X+"rc"):
            kind, index = int(record.get("t", "0")), int(record.get("v", "-1"))
            if not (1 <= kind <= len(types) and types[kind-1] == "XLDAPR" and 0 <= index < len(records)):
                continue
            props = records[index].find(".//"+DA+"dynamicArrayProperties")
            if props is not None and props.get("fDynamic") in ("1", "true"):
                ids.add(str(i))
    return ids


def metadata(book):
    links = [r for r in xml(book, relpath(MAIN)) if r.get("Type", "").endswith("/sheetMetadata")]
    if not links:
        return None, set()
    if len(links) != 1 or not links[0].get("Target") or links[0].get("TargetMode") == "External":
        raise ValueError("invalid sheet metadata relationship")
    path = target(MAIN, links[0].get("Target"))
    if path not in book.namelist():
        raise ValueError("missing sheet metadata")
    return path, dynamic_ids(xml(book, path))


def dynamic(node):
    return node.get("t") == "array" and (node.getparent().get("cm") is not None
                                         or DYNAMIC.search(node.text or "") is not None)


def check_ids(anchors, ids):
    for key, index in anchors.items():
        if index not in ids:
            raise ValueError(f"{key}: invalid dynamic array metadata")


def unpaired_markers(root):
    return {c.get("r"): c.get("cm") for c in root.iterfind(".//"+X+"c[@cm]")
            if c.find(X+"f[@t='array']") is None}


def check_markers(markers, ids):
    for key, index in markers.items():
        if index in ids:
            raise ValueError(f"{key}: dynamic metadata without an array formula")


def spill_cells(root):
    anchors = {f.getparent().get("r"): f.getparent().get("cm") for f in root.iter(X+"f") if dynamic(f)}
    if not anchors:
        return {}, {}
    owners = array_cells(root, spills=anchors)
    cells = {}
    for cell in root.iter(X+"c"):
        addr = cell.get("r")
        if owners.get(addr) not in anchors:
            continue
        kind, cache = cell.get("t", "n"), cell.find(X+"v")
        if addr in cells or len(cell.findall(X+"f")) > 1 or (addr not in anchors and cell.get("cm")):
            raise ValueError(f"{addr}: conflicting spill cell")
        if kind not in ("n", "str", "b", "s") or cache is None or (not cache.text and kind != "str"):
            raise ValueError(f"{addr}: invalid spill cache")
        cells[addr] = cell
    for merge in root.findall(X+"mergeCells/"+X+"mergeCell"):
        x, y, right, bottom = bounds(merge.get("ref", ""))
        for key in anchors:
            a, b, c, d = bounds(cells[key].find(X+"f").get("ref"))
            if x <= c and y <= d and a <= right and b <= bottom:
                raise ValueError(f"{key}: spill intersects merged cells")
    return anchors, cells


class SpillChecks:
    def __init__(self):
        self.anchors, self.ids, self.markers = {}, {}, {}

    def scan(self, name, root):
        if root.tag == X+"metadata":
            self.ids[name] = dynamic_ids(root)
        elif root.tag == X+"worksheet":
            self.markers[name] = unpaired_markers(root)
            anchors, _ = spill_cells(root)
            if anchors:
                self.anchors[name] = anchors

    def finish(self, links):
        parts = [p for kind, p in links.get(MAIN, {}).values() if kind == "sheetMetadata"]
        ids = self.ids.get(parts[0], set()) if len(parts) == 1 else set()
        for name, markers in self.markers.items():
            try:
                check_markers(markers, ids)
                check_ids(self.anchors.get(name, {}), ids)
            except ValueError as exc:
                yield (name, str(exc))
