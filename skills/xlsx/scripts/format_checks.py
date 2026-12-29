"""Validate worksheet identities, shared formula groups and fixed-size results."""
from collections import Counter
from openpyxl.utils.cell import get_column_letter, range_boundaries

X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def bounds(span):
    left, top, right, bottom = range_boundaries(span)
    if None in (left, top, right, bottom) or not (1 <= left <= right <= 16384 and 1 <= top <= bottom <= 1048576):
        raise ValueError("invalid formula range: "+span)
    return left, top, right, bottom


def formula_groups(sheet):
    groups, members = {}, []
    for node in sheet.iter(X+"f"):
        if node.get("t") != "shared":
            continue
        cell = node.getparent().get("r")
        key = node.get("si")
        if key is None:
            raise ValueError(f"{cell}: shared formula has no group ID")
        if node.text:
            if key in groups:
                raise ValueError(f"{cell}: duplicate shared formula leader")
            groups[key] = bounds(node.get("ref", ""))
        members.append((cell, key))
    for cell, key in members:
        if key not in groups:
            raise ValueError(f"{cell}: missing shared formula leader")
        col, row, _, _ = bounds(cell)
        x, y, end_x, end_y = groups[key]
        if not (x <= col <= end_x and y <= row <= end_y):
            raise ValueError(f"{cell}: shared formula outside its range")


def array_cells(sheet):
    """Map every fixed result cell to its anchor. Never infer dynamic spill sizes."""
    formula_groups(sheet)
    owners = {}
    for formula in sheet.iter(X+"f"):
        mode = formula.get("t", "normal")
        if mode in ("normal", "shared"):
            continue
        cell = formula.getparent()
        origin = cell.get("r")
        if mode != "array":
            raise ValueError(f"{origin}: {mode} formulas need the original spreadsheet engine")
        if cell.get("cm") is not None or "_xlfn." in (formula.text or "").lower():
            raise ValueError(f"{origin}: dynamic or engine-specific array formula")
        left, top, right, bottom = bounds(formula.get("ref", ""))
        if origin != get_column_letter(left)+str(top) or not formula.text:
            raise ValueError(f"{origin}: invalid array anchor")
        if len(owners)+(right-left+1)*(bottom-top+1) > 100000:
            raise ValueError("large array formula: use the native engine")
        for col in range(left, right+1):
            for row in range(top, bottom+1):
                key = get_column_letter(col)+str(row)
                if key in owners:
                    raise ValueError(f"{key}: overlapping arrays")
                owners[key] = origin
    if owners:
        remaining = set(owners)
        for cell in sheet.iter(X+"c"):
            address = cell.get("r")
            if address not in owners:
                continue
            if address != owners[address] and cell.find(X+"f") is not None:
                raise ValueError(f"{address}: formula inside an array result")
            remaining.discard(address)
        if remaining:
            raise ValueError("sparse array results need the native engine")
    return owners


class Checks:
    def __init__(self):
        self.sheets = []

    def scan(self, name, root):
        if root.tag == X+"workbook":
            sheets = root.findall(X+"sheets/"+X+"sheet")
            for attr in ("name", "sheetId", R+"id"):
                values = Counter(s.get(attr, "").casefold() for s in sheets)
                for key, count in values.items():
                    if not key or count > 1:
                        yield (name, "missing or duplicate sheet "+attr, key)
            self.sheets = [(name, s.get(R+"id")) for s in sheets]
        if root.tag == X+"worksheet":
            try:
                formula_groups(root)
            except ValueError as exc:
                yield (name, str(exc))

    def finish(self, links):
        for name, rid in self.sheets:
            if not links.get(name, {}).get(rid, (None, None))[1]:
                yield (name, "missing worksheet", rid)
