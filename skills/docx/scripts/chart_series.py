"""Switch a simple Word chart between worksheet rows and columns, retaining its source table."""
from copy import deepcopy
from decimal import Decimal
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

from lxml import etree as ET
from xlsxwriter.utility import xl_rowcol_to_cell

from chart_edit import C, X, parse_range
from package_io import RID, editable, relpath, target, xml

UID = "{http://schemas.microsoft.com/office/drawing/2014/chart}uniqueId"


def address(pos):
    col, row = pos
    if not 1 <= col <= 16384 or not 1 <= row <= 1048576:
        raise ValueError("source cell outside worksheet")
    return xl_rowcol_to_cell(row-1, col-1, True, True)


def cell_values(blob, sheet, needed):
    """Read the referenced constants only. Do not infer missing numbers from cache or blanks."""
    with ZipFile(BytesIO(blob)) as book:
        editable(book)
        main = "xl/workbook.xml"
        links = {r.get("Id"): target(main, r.get("Target")) for r in xml(book, relpath(main))
                 if r.get("Type", "").endswith("/worksheet") and r.get("TargetMode") != "External"}
        paths = [links[s.get(RID+"id")] for s in xml(book, main).iter(X+"sheet") if s.get("name") == sheet]
        if len(paths) != 1:
            raise ValueError("choose one embedded worksheet")
        table = xml(book, paths[0])
        if any(i.get("hidden") in ("1", "true") for i in table.iter(X+"row", X+"col")):
            raise ValueError("review hidden rows and columns before switching")

        def literal(node):
            return "".join(t.text or "" for t in node.iter(X+"t") if t.getparent().tag in (X+"r", X+"si", X+"is"))

        shared = []
        if "xl/sharedStrings.xml" in book.namelist():
            shared = [literal(s) for s in xml(book, "xl/sharedStrings.xml").findall(X+"si")]
        positions = {address(p).replace("$", ""): p for p in needed}
        found = {}
        for c in table.iter(X+"c"):
            pos = positions.get(c.get("r"))
            if pos is None:
                continue
            if pos in found or c.find(X+"f") is not None:
                raise ValueError("duplicate or calculated source cell")
            kind = c.get("t", "n")
            v = c.findtext(X+"v", "")
            if kind == "s" and v.isdigit() and int(v) < len(shared):
                v = shared[int(v)]
            elif kind == "inlineStr":
                v = literal(c)
            elif kind != "n" or not Decimal(v).is_finite():
                raise ValueError("expected literal string or finite number")
            if not v.strip() or (needed[pos] == "val") != (kind == "n"):
                raise ValueError("use text headings and numeric data")
            found[pos] = v
        if found.keys() != needed.keys():
            raise ValueError("incomplete worksheet rectangle")
        return found


def reference(item, kind):
    ref = item.find(C+kind)
    formulas = [] if ref is None else list(ref.iter(C+"f"))
    if len(formulas) != 1 or formulas[0].getparent().tag != C+("numRef" if kind == "val" else "strRef"):
        raise ValueError("choose linked text headings and numeric values")
    return formulas[0].text or ""


def style(item):
    copy = deepcopy(item)
    for node in list(copy):
        if node.tag in (C+"tx", C+"cat", C+"val", C+"idx", C+"order"):
            if next(node.iter(C+"extLst", C+"ext"), None) is not None:
                raise ValueError("custom data extensions require review")
            copy.remove(node)
        elif node.tag == C+"extLst":
            if len(node) != 1 or len(node[0]) != 1 or node[0][0].tag != UID:
                raise ValueError("unknown series extension")
            node[0][0].set("val", "")
        elif node.tag not in (C+"invertIfNegative", C+"smooth", C+"spPr", C+"marker", C+"dLbls"):
            raise ValueError("series contains custom points, error bars or a trendline")
    return ET.tostring(copy)


def write_range(item, kind, prefix, positions, values, fmt):
    name = "num" if kind == "val" else "str"
    part = item.find(C+kind)
    part.clear()
    ref = ET.SubElement(part, C+name+"Ref")
    formula = prefix+address(positions[0])
    if len(positions) > 1:
        formula += ":"+address(positions[-1])
    ET.SubElement(ref, C+"f").text = formula
    cache = ET.SubElement(ref, C+name+"Cache")
    if name == "num":
        ET.SubElement(cache, C+"formatCode").text = fmt
    ET.SubElement(cache, C+"ptCount", val=str(len(positions)))
    for i, pos in enumerate(positions):
        ET.SubElement(ET.SubElement(cache, C+"pt", idx=str(i)), C+"v").text = values[pos]


def switch(root, workbook):
    chart = root.find(C+"chart")
    plot = chart.find(C+"plotArea")
    groups = [g for g in plot if g.find(C+"ser") is not None]
    if (len(groups) != 1 or groups[0].tag not in (C+"barChart", C+"lineChart")
            or next(root.iter(C+"pivotSource", C+"legendEntry", C+"dLbl", C+"dateAx", C+"view3D"), None) is not None):
        raise ValueError("choose a single standard 2D column, bar or line chart")
    group = groups[0]
    old = group.findall(C+"ser")
    if len({style(s) for s in old}) != 1:
        raise ValueError("series have different formatting")
    formats = {s.findtext(C+"val//"+C+"formatCode", "General") for s in old}
    if len(formats) != 1:
        raise ValueError("series use different number formats")
    fmt = formats.pop()
    cat = reference(old[0], "cat")
    prefix = cat.rsplit("!", 1)[0]+"!"
    sheet, left, top, right, bottom = parse_range(cat)
    count = right-left+bottom-top+1
    if max(len(old), count) > 255:
        raise ValueError("switch supports up to 255 rows and columns")
    _, x, y, _, _ = parse_range(reference(old[0], "tx"))
    by_column = (x, y) == (left+1, top-1)

    def position(i, j):
        return (left+i+1, top+j) if by_column else (left+j, top+i+1)

    names = [position(i, -1) for i in range(len(old))]
    labels = [position(-1, j) for j in range(count)]
    needed = {p: "label" for p in names+labels}
    for i, item in enumerate(old):
        cells = [position(i, j) for j in range(count)]
        for kind, points in (("tx", [names[i]]), ("cat", labels), ("val", cells)):
            if parse_range(reference(item, kind)) != (sheet, *points[0], *points[-1]):
                raise ValueError("series are not one contiguous rectangle with headings")
        needed.update(dict.fromkeys(cells, "val"))
    values = cell_values(workbook, sheet, needed)
    start = group.index(old[0])
    for item in old:
        group.remove(item)
    for j, label in enumerate(labels):
        item = deepcopy(old[0])
        for name in ("idx", "order"):
            item.find(C+name).set("val", str(j))
        for uid in item.iter(UID):
            uid.set("val", "{"+str(uuid4()).upper()+"}")
        write_range(item, "tx", prefix, [label], values, fmt)
        write_range(item, "cat", prefix, names, values, fmt)
        write_range(item, "val", prefix, [position(i, j) for i in range(len(old))], values, fmt)
        group.insert(start+j, item)
