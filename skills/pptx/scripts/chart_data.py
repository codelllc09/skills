"""Read chart source ranges and compare indexed points. Keep standalone copies identical."""
from datetime import date, time, timedelta
from decimal import Decimal, InvalidOperation
import math
import re

from openpyxl.utils.cell import range_to_tuple
from openpyxl.utils.datetime import to_excel

C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


def values(book, ref, numeric):
    # Structured references, 3-D formulas and non-contiguous areas need Excel.
    if not re.fullmatch(r"(?:'([^']|'')+'|[^'!]+)!\$?[A-Za-z]{1,3}\$?[1-9]\d*(?::\$?[A-Za-z]{1,3}\$?[1-9]\d*)?", ref):
        raise ValueError("requires a local A1 range")
    name, (left, top, right, bottom) = range_to_tuple(ref)
    name = name.replace("''", "'")
    if name not in book.sheetnames or (top != bottom and left != right) or left > right or top > bottom:
        raise ValueError("unknown sheet or non-vector range")
    if right > 16384 or bottom > 1048576 or (right-left+1)*(bottom-top+1) > 100000:
        raise ValueError("oversized chart range")
    sheet = book[name]
    data = []
    for row in sheet.iter_rows(min_col=left, min_row=top, max_col=right, max_row=bottom):
        for cell in row:
            val = cell.value
            if cell.data_type == "e":
                raise ValueError("chart source contains an error")
            if isinstance(val, (date, time, timedelta)):
                val = to_excel(val, book.epoch)
            if numeric and val is not None:
                if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
                    raise ValueError("non-numeric chart input")
            data.append(None if val is None else str(val))
    if len(data) != (right-left+1)*(bottom-top+1):
        raise ValueError("incomplete chart range")
    return data


def compare(cache, data, numeric):
    if cache is None:
        return False
    count = cache.find(C+"ptCount")
    if count is None or count.get("val") != str(len(data)):
        return False
    if cache.tag == C+"multiLvlStrCache":
        levels = cache.findall(C+"lvl")
        if len(levels) != 1:
            raise ValueError("hierarchical categories")
        cache = levels[0]
    pts = cache.findall(C+"pt")
    actual = {int(pt.get("idx", "-1")): pt.findtext(C+"v") for pt in pts}
    if len(pts) != len(actual) or any(i < 0 or i >= len(data) for i in actual):
        return False
    for i, value in enumerate(data):
        got = actual.get(i)
        if value == got:
            continue
        if not numeric or value is None or got is None:
            return False
        try:
            if Decimal(got) != Decimal(value):
                return False
        except InvalidOperation:
            return False
    return True
