"""Bind Excel tables to worksheets by relationship, including hidden header rows."""
import re

from openpyxl.formula.tokenizer import Tokenizer, TokenizerError
from openpyxl.utils.cell import get_column_letter

from format_checks import R, X, bounds
from package_io import relpath, target, xml
from text_runs import decode_text, describe_text, shared_item


def label_column(column):
    return column.get("totalsRowFunction", "none") == "none" and column.find(X+"totalsRowFormula") is None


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
        self.total_cells = {get_column_letter(i)+str(self.bottom): col
                            for i, col in enumerate(self.columns, self.left)} if self.totals else {}
        self.labels = {key: decode_text(col.get("totalsRowLabel"))
                       for key, col in self.total_cells.items() if col.get("totalsRowLabel")}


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
        for addr, label in (table.headers | table.labels).items():
            value = cells.get(addr)
            if isinstance(value, tuple):
                value = describe_text(shared_item(strings, value[1]))["value"]
            if addr in seen or value != label:
                if addr in table.labels:
                    raise ValueError(f"{table.name}!{addr}: table totals label differs from its cell")
                raise ValueError(f"{table.name}!{addr}: table header does not match column name")
            seen.add(addr)


class SheetTables:
    """Collect only headers and totals labels when streaming a worksheet."""
    def __init__(self, book, path):
        self.tables = related_tables(book, path)
        self.label_slots = {k for t in self.tables.values() for k, c in t.total_cells.items() if label_column(c)}
        self.watched = self.label_slots | {k for t in self.tables.values() for k in t.headers.keys() | t.labels.keys()}
        self.invalid_label = None
        self.cells = {}

    def read(self, cell):
        address = cell.get("r")
        if address not in self.watched:
            return
        if (address in self.label_slots and cell.find(X+"f") is None
                and cell.get("t", "n") not in ("s", "str", "inlineStr") and cell.findtext(X+"v")):
            self.invalid_label = address
        self.cells[address] = None if address in self.cells else header_value(cell)

    def check(self, book, parts):
        if self.invalid_label:
            raise ValueError(f"{self.invalid_label}: expected a table totals label as text")
        shared = any(isinstance(v, tuple) for v in self.cells.values())
        strings = xml(book, "xl/sharedStrings.xml") if shared and "xl/sharedStrings.xml" in book.namelist() else ()
        check_headers(self.tables, part_ids(parts), self.cells, strings)
        return list(self.tables.values())


def sheet_tables(book, path, root):
    sheet = SheetTables(book, path)
    if sheet.watched:
        for cell in root.iter(X+"c"):
            sheet.read(cell)
    return sheet.check(book, root.find(X+"tableParts"))


def containing(tables, address):
    x, y, _, _ = bounds(address)
    found = [t for t in tables if t.left <= x <= t.right and t.top <= y <= t.bottom]
    if len(found) > 1:
        raise ValueError(f"{address}: overlapping Excel tables")
    return found[0] if found else None


def map_references(text, transform, *, renaming=False):
    """Change range tokens only. Preserve literals, escapes and the original spacing."""
    if not text or ("[" not in text and not (renaming and re.search(r"INDIRECT|EVALUATE", text, re.I))):
        return text
    try:
        tokens = Tokenizer("="+text).items
    except (TokenizerError, IndexError) as exc:
        raise ValueError("cannot parse table references") from exc
    pieces, start = [], 0
    for token in tokens:
        if token.type == "WHITE-SPACE":
            continue
        pos = text.find(token.value, start)
        if pos < 0 or text[start:pos].strip():
            raise ValueError("ambiguous table reference")
        pieces.append(text[start:pos])
        value = token.value
        if renaming and token.type == "FUNC" and value[:-1].upper().split(".")[-1] in ("INDIRECT", "EVALUATE"):
            raise ValueError("indirect table references need the original spreadsheet engine")
        if token.type == "OPERAND" and token.subtype == "RANGE" and "[" in value:
            value = transform(value)
        pieces.append(value)
        start = pos+len(token.value)
    if text[start:].strip():
        raise ValueError("incomplete table reference")
    return "".join(pieces)+text[start:]


def calc_reference(table, ref):
    """Calc needs the table name and full brackets for a current-row reference."""
    name, _, rest = ref.partition("[")
    if name and name.casefold() != table.name.casefold():
        return ref
    if not re.fullmatch(r"[^\W\d][\w.]*", table.name):
        raise ValueError(f"{table.name}: unsupported table identifier")
    selector = "["+rest
    current = re.fullmatch(r"\[(?:\[#This Row\],|@)(?:\[([^\[\]]+)\]|([^\[\]]+))\]", selector, re.I)
    if current:
        label = current[1] or current[2]
        selector = "[[#This Row],["+label+"]]"
    return (name or table.name)+selector


def prepare_tables(book, path, root):
    tables = sheet_tables(book, path, root)
    changed = False
    if tables:
        for node in root.iter(X+"f"):
            if not node.text or "[" not in node.text:
                continue
            table = containing(tables, node.getparent().get("r", ""))
            if table is not None:
                result = map_references(node.text, lambda ref: calc_reference(table, ref))
                if result != node.text:
                    node.text = result
                    changed = True
    return changed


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
