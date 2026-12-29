"""Resize verified dynamic ranges in existing template rows, preserving formulas and styles."""
from collections import defaultdict

from lxml import etree as ET

from format_checks import X, bounds
from package_io import xml
from spill_values import Values, address, extent, points, project, stale_cells
from text_runs import encode_text


def complete(book, root, anchors, cells):
    values = Values(book, root, cells)
    results = project(values, anchors)
    missing = anchors.keys()-results.keys()
    if missing:
        raise ValueError(f"{min(missing)}: dynamic array needs the original spreadsheet engine")
    return values, results


def layout(results):
    occupied = {}
    for key, rows in results.items():
        for addr, value in points(key, rows):
            if addr in occupied:
                raise ValueError(f"{addr}: overlapping dynamic spills")
            occupied[addr] = (key, value)
    return occupied


def preflight(root, values, before, after, changed):
    region = root.find(X+"dimension")
    if region is None:
        raise ValueError("dynamic worksheet needs a declared range")
    left, top, right, bottom = bounds(region.get("ref", ""))
    merges = [bounds(n.get("ref", "")) for n in root.findall(X+"mergeCells/"+X+"mergeCell")]
    for key in before.keys() | after.keys():
        cell = values.cells.get(key)
        anchor = key in before and key == before[key][0]
        if cell is not None:
            allowed = {"r", "s", "t", "cm"} if anchor else {"r", "s", "t"}
            if set(cell.attrib)-allowed or any(child.tag not in (X+"v", X+"f") for child in cell):
                raise ValueError(f"{key}: unsupported dynamic cell metadata")
        if key not in after:
            continue
        if key in before and before[key][0] == after[key][0]:
            continue
        x, y, _, _ = bounds(key)
        if not (left <= x <= right and top <= y <= bottom):
            raise ValueError(f"{key}: dynamic spill outside the template")
        if (key in before or key in changed or (cell is not None and (len(cell) or cell.get("t", "n") != "n"))
                or any(a <= x <= c and b <= y <= d for a, b, c, d in merges)):
            raise ValueError(f"{key}: dynamic spill blocked")


def add_cells(root, pending):
    for row in root.findall(X+"sheetData/"+X+"row"):
        y = int(row.get("r", "0"))
        if y not in pending:
            continue
        columns = pending.pop(y)
        for cell in row.findall(X+"c"):
            x, index, _, _ = bounds(cell.get("r", ""))
            if index != y or x in columns:
                raise ValueError(f"{y}: ambiguous dynamic row")
            columns[x] = cell
        row[:] = [columns[x] for x in sorted(columns)] + [n for n in row if n.tag != X+"c"]
        row.attrib.pop("spans", None)
    if pending:
        raise ValueError("dynamic spill would require new rows")


def refresh(book, part, root, anchors, cells, changed):
    """Never clear a follower unless the original result was independently verified."""
    if sum(1 for _ in root.iter(X+"f")) != len(anchors) or any(c.get("t") == "e" for c in root.iter(X+"c")):
        raise ValueError("mixed formulas or errors in a dynamic workbook need the original spreadsheet engine")
    old, prior = complete(book, xml(book, part), anchors, cells)
    stale = next(stale_cells(old, prior), None)
    if stale:
        raise ValueError(f"{stale}: stale dynamic spill, refresh in the original spreadsheet engine")
    values, results = complete(book, root, anchors, cells)
    before, after = layout(prior), layout(results)
    preflight(root, values, before, after, changed)
    pending = defaultdict(dict)
    for key in before.keys() | after.keys():
        if before.get(key) == after.get(key):
            continue
        cell = values.cells.get(key)
        if cell is None:
            x, y, _, _ = bounds(key)
            cell = pending[y][x] = ET.Element(X+"c", r=key)
        for node in cell.findall(X+"v"):
            cell.remove(node)
        cell.attrib.pop("t", None)
        if key not in after:
            if cell.get("s") is None:
                cell.getparent().remove(cell)
            continue
        _, value = after[key]
        if isinstance(value, str):
            cell.set("t", "str")
            value = encode_text(value)
        ET.SubElement(cell, X+"v").text = str(value)
    add_cells(root, pending)
    resized = {}
    for key, rows in results.items():
        formula = values.cells[key].find(X+"f")
        new = extent(key, rows)
        if bounds(formula.get("ref")) != new:
            last = address(new[2], new[3])
            resized[key] = key if last == key else f"{key}:{last}"
            formula.set("ref", resized[key])
    return resized
