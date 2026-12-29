"""Recognize Excel column selectors without matching strings or unrelated tables."""
import re

from openpyxl.utils.cell import absolute_coordinate, quote_sheetname

from format_checks import X
from package_io import xml
from table_refs import Table, containing, label_column, map_references, related_tables
from text_runs import ENCODED, encode_text

# A column token can be plain, current-row, a section of a table, or an
# endpoint of a column range. Unsupported escapes are never edited by guess.
SECTION = r"#(?:This Row|All|Headers|Data|Totals)"
LABEL = r"[^\[\]#'@]+"
COLUMNS = re.compile(
    rf"\[(?:@?(?P<simple>{LABEL})|\[#This Row\],(?P<short>{LABEL})"
    rf"|(?:@|(?:\[{SECTION}\],)*)\[(?P<left>{LABEL})\](?::\[(?P<right>{LABEL})\])?)\]", re.I)


def selectors(text):
    if re.fullmatch(rf"\[{SECTION}\]", text, re.I):
        return []
    match = COLUMNS.fullmatch(text)
    if not match:
        raise ValueError(f"unsupported structured reference: {text}")
    return [(match.start(key), match.end(key)) for key, value in match.groupdict().items() if value]


def split_reference(ref, owner):
    prefix, _, selector = ref.partition("[")
    if prefix and not re.fullmatch(r"[^\W\d][\w.]*", prefix):
        raise ValueError(f"unsupported table qualifier: {prefix}")
    if not prefix and owner is None:
        raise ValueError(f"unresolved table owner: {ref}")
    return (prefix or owner.name).casefold(), "["+selector


def check_references(text, tables, local, address, *, table=None):
    """Audit known selectors only. Unknown grammar does not prove a broken link."""
    errors = []

    def check(ref):
        try:
            owner = table or (containing(local, address) if ref.startswith("[") else None)
            key, body = split_reference(ref, owner)
            spans = selectors(body)
        except ValueError:
            return ref
        if key in tables:
            for left, right in spans:
                label = body[left:right]
                if label.casefold() not in tables[key]:
                    errors.append(f"{address}: unknown table column in {ref}")
                elif body[:left].casefold() in ("[@", "[[#this row],") and re.search(r"[%()+/\-]", label):
                    errors.append(f"{address}: current-row column needs inner brackets in {ref}")
        return ref

    try:
        map_references(text, check)
    except ValueError:
        return
    if errors:
        raise ValueError(errors[0])


def check_definitions(sheet, columns):
    for table in sheet.tables.values():
        for node in table.root.iter(X+"calculatedColumnFormula", X+"totalsRowFormula"):
            label = node.getparent().get("name", "")
            check_references(node.text, columns, (), f"{table.name}[{label}]", table=table)


class TableInputs:
    """Bound structured inputs for a proof only. Never emit these A1 ranges."""
    def __init__(self, book, sheets, current, tables):
        self.local, self.by_name, self.parts = {}, {}, set()
        for name, (part, _) in sheets.items():
            items = tables if name == current else list(related_tables(book, part).values())
            self.local[name] = items
            for table in items:
                key = table.name.casefold()
                if (key in self.by_name or table.root.get("tableType", "worksheet") != "worksheet"
                        or table.root.get("connectionId")):
                    raise ValueError("ambiguous or connected table")
                self.parts.add(table.path)
                self.by_name[key] = name, table

    def inputs(self, text, sheet, address):
        def expand(ref):
            owner = containing(self.local[sheet], address) if ref.startswith("[") else None
            key, body = split_reference(ref, owner)
            if key not in self.by_name:
                raise ValueError("unknown table")
            name, table = self.by_name[key]
            names = {label.casefold() for label in table.names}
            if any(body[a:b].casefold() not in names for a, b in selectors(body)):
                raise ValueError("unknown table column")
            # The full rectangle conservatively includes headers, totals and
            # all current-row references, regardless of filter visibility.
            return quote_sheetname(name)+"!"+absolute_coordinate(table.root.get("ref"))
        return map_references(text, expand)


def update_totals(tables, values, formulas, parts):
    for table in tables:
        for key in table.total_cells.keys() & values.keys():
            column, value = table.total_cells[key], values[key]
            if formulas or not label_column(column):
                raise ValueError(f"{key}: table totals formula needs the original spreadsheet engine")
            if value is not None and not isinstance(value, str):
                raise ValueError(f"{key}: supply a table totals label as text or null")
            if value:
                column.set("totalsRowLabel", encode_text(value))
            else:
                column.attrib.pop("totalsRowLabel", None)
            parts[table.path] = table.root


def plan_headers(tables, values, formulas, changes):
    """Resolve old names first so multiple edits never cascade into one another."""
    for table in tables:
        targets = table.headers.keys() & values.keys()
        if not targets:
            continue
        if formulas or table.root.get("tableType", "worksheet") != "worksheet" or table.root.get("connectionId"):
            raise ValueError(f"{table.name}: expected an ordinary table header")
        mapping = {}
        for key in targets:
            old, new = table.headers[key], values[key]
            if (not isinstance(new, str) or new != new.strip() or not new or len(new.encode("utf-16-le")) > 510
                    or not all(re.fullmatch(r"[\w .%()（）/、+\-]+", name) and not ENCODED.search(name)
                               for name in (old, new))):
                raise ValueError(f"{table.name}!{key}: unsupported table header")
            if old != new:
                mapping[old.casefold()] = new
        if not mapping:
            continue
        final = [mapping.get(name.casefold(), name).casefold() for name in table.names]
        if len(set(final)) != len(final):
            raise ValueError(f"{table.name}: duplicate table header")
        changes[table.name.casefold()] = mapping


def rename_reference(ref, owner, changes):
    key, body = split_reference(ref, owner)
    if key not in changes:
        return ref
    mapping = changes[key]
    prefix = ref[:-len(body)]
    for start, end in reversed(selectors(body)):
        label = mapping.get(body[start:end].casefold())
        if label:
            # In particular, Excel can reject the entire workbook if a
            # calculated-column template contains e.g. [[#This Row],Rate%].
            if body[:start].casefold() in ("[@", "[[#this row],"):
                label = "["+label+"]"
            body = body[:start]+label+body[end:]
    return prefix+body


def update_nodes(nodes, changes, *, table=None, tables=()):
    changed = False
    for node in nodes:
        text = node.text
        if not text:
            continue
        owner = table
        parent = node.getparent()
        if parent.tag == X+"c" and "[" in text:
            owner = containing(tables, parent.get("r", ""))
        new = map_references(text, lambda ref: rename_reference(ref, owner, changes), renaming=True)
        if new != text:
            if len(new.encode("utf-16-le")) > 16384:
                raise ValueError("table rename would exceed the formula limit")
            node.text = new
            changed = True
    return changed


def rename_headers(book, sheets, parts, changes):
    if not changes:
        return
    if any(p.lower().startswith(("xl/slicer", "xl/pivot", "xl/querytables/", "xl/connections.")) for p in book.namelist()):
        raise ValueError("linked table headers need the original spreadsheet engine")
    main = "xl/workbook.xml"
    workbook = xml(book, main)
    if update_nodes(workbook.iter(X+"definedName"), changes):
        parts[main] = workbook
    seen = set()
    for sheet, (path, _) in sheets.items():
        tables = list(related_tables(book, path).values())
        root = parts[path] if path in parts else xml(book, path)
        nodes = root.iter("{*}f", "{*}formula", "{*}formula1", "{*}formula2")
        touched = update_nodes(nodes, changes, tables=tables)
        if touched:
            parts[path] = root
        for table in tables:
            if table.path in parts:
                table = Table(table.path, parts[table.path])
            key = table.name.casefold()
            if key in seen:
                raise ValueError(f"duplicate table name: {table.name}")
            seen.add(key)
            mapping = changes.get(key, {})
            for col, old in zip(table.columns, table.names):
                if old.casefold() in mapping:
                    col.set("name", mapping[old.casefold()])
            nodes = table.root.iter(X+"calculatedColumnFormula", X+"totalsRowFormula")
            if update_nodes(nodes, changes, table=table) or mapping:
                parts[table.path] = table.root
                touched = True
        if touched and root.find(X+"sheetProtection") is not None:
            raise ValueError(f"{sheet}: protected worksheet")
