"""Independently check a bounded subset of spill formulas on literal data."""
from decimal import Decimal, InvalidOperation
import operator
import re

from openpyxl.utils.cell import get_column_letter

from format_checks import X, bounds
from package_io import xml
from spills import check_ids, metadata, spill_cells
from text_runs import decode_text, describe_text, shared_item

CELL = r"\$?[A-Z]{1,3}\$?[1-9][0-9]{0,6}"
AREA = rf"{CELL}:{CELL}"
INTEGER = r"-?[0-9]{1,15}"
STATUS = r"[A-Za-z0-9\u4e00-\u9fff .-]{1,255}"
FILTER = re.compile(rf'_xlfn\._xlws\.FILTER\(({AREA}),({AREA})'
                    rf'(?:(<>|<=|>=|=|<|>)({INTEGER}|{CELL}|"{STATUS}"))?(,"")?\)', re.I | re.ASCII)
UNIQUE = re.compile(rf"_xlfn\.UNIQUE\(({AREA})\)", re.I)
SORT = re.compile(rf"_xlfn\._xlws\.SORT\(({AREA})(?:,1(?:,(-?1))?)?\)", re.I)
SEQUENCE = re.compile(rf"_xlfn\.SEQUENCE\(((?:{INTEGER}|{CELL})(?:,(?:{INTEGER}|{CELL})){{0,3}})\)", re.I)
AGGREGATE = re.compile(rf"(SUM|COUNT|ROWS|COLUMNS)\(_xlfn\.ANCHORARRAY\(({CELL})\)\)", re.I)
OPS = {"=": operator.eq, "<>": operator.ne, "<=": operator.le, ">=": operator.ge,
       "<": operator.lt, ">": operator.gt}
LIMIT = 10**15


class Unsupported(Exception):
    """No independent result for this expression. Never substitute the saved cache."""


def address(x, y):
    return get_column_letter(x)+str(y)


def extent(key, rows):
    x, y, _, _ = bounds(key)
    return x, y, x+len(rows[0])-1, y+len(rows)-1


def points(key, rows):
    x, y, _, _ = bounds(key)
    for i, row in enumerate(rows, y):
        for j, value in enumerate(row, x):
            yield address(j, i), value


class Values:
    def __init__(self, book, root, spills):
        self.book, self.spills = book, spills
        self.cells, self.strings = {}, None
        self.remaining = 400_000
        for cell in root.iter(X+"c"):
            key = cell.get("r")
            if not key or key in self.cells:
                raise ValueError(f"{key}: ambiguous cell in spill worksheet")
            self.cells[key] = cell

    def read(self, cell):
        kind = cell.get("t", "n")
        raw = cell.findtext(X+"v")
        if kind == "n" and raw:
            try:
                value = Decimal(raw)
            except InvalidOperation:
                return None
            if value.is_finite() and value.copy_abs() < LIMIT and value == value.to_integral_value():
                return int(value)
        elif kind == "str" and raw is not None:
            return decode_text(raw)
        elif kind == "s":
            if self.strings is None:
                self.strings = xml(self.book, "xl/sharedStrings.xml")
            return describe_text(shared_item(self.strings, raw))["value"]
        elif kind == "inlineStr" and cell.find(X+"is") is not None:
            return describe_text(cell.find(X+"is"))["value"]

    def literal(self, key):
        cell = self.cells.get(key)
        if (cell is None or key in self.spills or cell.find(X+"f") is not None
                or cell.get("cm") or cell.get("vm")):
            raise Unsupported
        value = self.read(cell)
        if value is None:
            raise Unsupported
        return value

    def reserve(self, count):
        if count > self.remaining or count > 100_000:
            raise Unsupported
        self.remaining -= count

    def area(self, span):
        left, top, right, bottom = bounds(span)
        self.reserve((right-left+1)*(bottom-top+1))
        return [[self.literal(address(x, y)) for x in range(left, right+1)] for y in range(top, bottom+1)]

    def scalar(self, token):
        if re.fullmatch(INTEGER, token):
            return int(token)
        if token.startswith('"'):
            return token[1:-1]
        return self.literal(token.replace("$", "").upper())

    def select(self, rows, flags, op, compare):
        if len(rows) != len(flags) or len(flags[0]) != 1:
            raise Unsupported
        test, target = (OPS[op], self.scalar(compare)) if op else (operator.ne, 0)
        keys = [row[0] for row in flags]
        if any(type(key) is not type(target) for key in keys):
            raise Unsupported
        if isinstance(target, str):
            # Avoid implicit conversions and locale-dependent text ordering.
            if op not in ("=", "<>") or not all(re.fullmatch(STATUS, s) for s in [target, *keys]):
                raise Unsupported
            target = target.lower()
            keys = [key.lower() for key in keys]
        return [row for row, key in zip(rows, keys) if test(key, target)]

    def evaluate(self, text):
        if match := FILTER.fullmatch(text):
            source, include, op, compare, empty = match.groups()
            results = self.select(self.area(source), self.area(include), op, compare)
            if not results and not empty:
                raise ValueError("empty FILTER without a fallback")
            return results or [[""]]
        if match := UNIQUE.fullmatch(text) or SORT.fullmatch(text):
            rows = self.area(match[1])
            if len(rows[0]) != 1 or not all(isinstance(row[0], int) for row in rows):
                raise Unsupported
            data = [row[0] for row in rows]
            values = dict.fromkeys(data) if match.re is UNIQUE else sorted(data, reverse=match[2] == "-1")
            return [[v] for v in values]
        if match := SEQUENCE.fullmatch(text):
            args = [self.scalar(value) for value in match[1].split(",")]
            if not all(isinstance(v, int) for v in args):
                raise Unsupported
            height, width, start, step = (args+[1]*4)[:4]
            if height < 1 or width < 1 or abs(start+step*(width*height-1)) >= LIMIT:
                raise Unsupported
            self.reserve(height*width)
            return [[start+step*(r*width+c) for c in range(width)] for r in range(height)]
        raise Unsupported


def aggregate(function, rows):
    if function == "ROWS":
        return len(rows)
    if function == "COLUMNS":
        return len(rows[0])
    numbers = [v for row in rows for v in row if isinstance(v, int)]
    if function == "COUNT":
        return len(numbers)
    if sum(map(abs, numbers)) >= LIMIT:
        raise Unsupported
    return sum(numbers)


def project(values, anchors):
    results, summaries = {}, {}
    for key in anchors:
        text = values.cells[key].findtext(X+"f")
        if match := AGGREGATE.fullmatch(text):
            summaries[key] = match[1].upper(), match[2].replace("$", "").upper()
            continue
        try:
            results[key] = values.evaluate(text)
        except Unsupported:
            continue
    for key, (function, source) in summaries.items():
        if source in results:
            try:
                rows = results[source]
                values.reserve(len(rows)*len(rows[0]))
                results[key] = [[aggregate(function, rows)]]
            except Unsupported:
                continue
    return results


def stale_cells(values, results):
    for key, rows in results.items():
        node = values.cells[key].find(X+"f")
        if bounds(node.get("ref")) != extent(key, rows):
            yield key
            continue
        for address_, expected in points(key, rows):
            if values.read(values.spills[address_]) != expected:
                yield address_


def inspect_spills(book, root):
    anchors, spilled = spill_cells(root)
    check_ids(anchors, metadata(book)[1])
    values = Values(book, root, spilled)
    results = project(values, anchors)
    stats = dict(spills=len(anchors), checked_spills=len(results))
    unchecked = anchors.keys()-results.keys()
    if unchecked:
        stats["unchecked_spills"] = sorted(unchecked)[:10]
    stale = list(stale_cells(values, results))
    if stale:
        stats["stale_spills"] = stale[:10]
    return stats
