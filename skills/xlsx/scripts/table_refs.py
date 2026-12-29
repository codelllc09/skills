"""Bind Excel tables to worksheets by relationship, including hidden header rows."""
from openpyxl.utils.cell import get_column_letter

from format_checks import R, X, bounds
from package_io import relpath, target, xml
from text_runs import decode_text, describe_text, shared_item


class Table:
    def __init__(self, path, root):
        self.path, self.root = path, root
        self.name = root.get("displayName", "")
        if root.tag != X+"table" or not self.name:
            raise ValueError(f"{path}: invalid table")
        self.left, self.top, self.right, self.bottom = bounds(root.get("ref", ""))
        self.header = int(root.get("headerRowCount", "1"))
        self.totals = int(root.get("totalsRowCount", "0"))
        if self.header not in (0, 1) or self.totals not in (0, 1) or self.bottom-self.top+1 < self.header+self.totals:
            raise ValueError(f"{self.name}: invalid table rows")
        group = root.find(X+"tableColumns")
        self.columns = [] if group is None else group.findall(X+"tableColumn")
        if (group is None or len(self.columns) != self.right-self.left+1
                or int(group.get("count", len(self.columns))) != len(self.columns)):
            raise ValueError(f"{self.name}: table width differs from columns")
        self.names = [decode_text(c.get("name", "")) for c in self.columns]
        ids = {c.get("id") for c in self.columns}
        if (not all(self.names) or len(set(s.casefold() for s in self.names)) != len(self.names)
                or None in ids or len(ids) != len(self.columns)):
            raise ValueError(f"{self.name}: missing or duplicate table column")
        self.headers = {get_column_letter(i)+str(self.top): label
                        for i, label in enumerate(self.names, self.left)} if self.header else {}


def part_ids(node):
    if node is None:
        return []
    ids = [part.get(R+"id") for part in node.findall(X+"tablePart")]
    if None in ids or len(set(ids)) != len(ids) or len(ids) != int(node.get("count", len(ids))):
        raise ValueError("invalid table relationship list")
    return ids


def related_tables(book, part):
    links = relpath(part)
    tables = {}
    if links in book.namelist():
        for link in xml(book, links):
            if not link.get("Type", "").endswith("/table"):
                continue
            rid = link.get("Id")
            if not rid or rid in tables or link.get("TargetMode") == "External" or not link.get("Target"):
                raise ValueError("invalid table relationship")
            path = target(part, link.get("Target"))
            if path not in book.namelist():
                raise ValueError(f"{path}: missing table part")
            tables[rid] = Table(path, xml(book, path))
    return tables


def header_value(cell):
    if cell.find(X+"f") is not None:
        return None
    if cell.get("t") == "s":
        return ("s", cell.findtext(X+"v"))
    if cell.get("t") == "inlineStr" and cell.find(X+"is") is not None:
        return describe_text(cell.find(X+"is"))["value"]
    if cell.get("t") == "str":
        return decode_text(cell.findtext(X+"v", ""))


def check_headers(tables, ids, cells, strings):
    if set(tables) != set(ids) or len({t.path for t in tables.values()}) != len(ids):
        raise ValueError("table relationship does not match tableParts")
    seen = set()
    for table in tables.values():
        for addr, label in table.headers.items():
            value = cells.get(addr)
            if isinstance(value, tuple):
                value = describe_text(shared_item(strings, value[1]))["value"]
            if addr in seen or value != label:
                raise ValueError(f"{table.name}!{addr}: table header does not match column name")
            seen.add(addr)


class SheetTables:
    """Collect only header cells when inspecting a worksheet as a stream."""
    def __init__(self, book, path):
        self.tables = related_tables(book, path)
        self.headers = {key for t in self.tables.values() for key in t.headers}
        self.cells = {}

    def read(self, cell):
        address = cell.get("r")
        if address in self.headers:
            self.cells[address] = None if address in self.cells else header_value(cell)

    def check(self, book, parts):
        shared = any(isinstance(v, tuple) for v in self.cells.values())
        strings = xml(book, "xl/sharedStrings.xml") if shared and "xl/sharedStrings.xml" in book.namelist() else ()
        check_headers(self.tables, part_ids(parts), self.cells, strings)
        return list(self.tables.values())


def sheet_tables(book, path, root):
    sheet = SheetTables(book, path)
    if sheet.headers:
        for cell in root.iter(X+"c"):
            sheet.read(cell)
    return sheet.check(book, root.find(X+"tableParts"))


class TableChecks:
    """validate.py visits parts in ZIP order, before relationships are available."""
    def __init__(self):
        self.sheets, self.tables, self.strings = {}, {}, ()

    def scan(self, path, root):
        if root.tag == X+"sst":
            self.strings = root
        elif root.tag == X+"table":
            self.tables[path] = Table(path, root)
        elif root.tag == X+"worksheet":
            ids = part_ids(root.find(X+"tableParts"))
            cells = {c.get("r"): header_value(c) for c in root.iter(X+"c")
                     if c.get("t") in ("s", "str", "inlineStr")} if ids else {}
            self.sheets[path] = ids, cells

    def finish(self, links):
        for path, (ids, cells) in self.sheets.items():
            paths = {rid: dest for rid, (kind, dest) in links.get(path, {}).items() if kind == "table"}
            if not paths and not ids:
                continue
            try:
                if any(dest not in self.tables for dest in paths.values()):
                    raise ValueError("invalid table relationship target")
                check_headers({rid: self.tables[dest] for rid, dest in paths.items()}, ids, cells, self.strings)
            except ValueError as exc:
                yield (path, str(exc))
