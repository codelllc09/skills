"""Limited rectangular Word table operations retaining complete paragraph subtrees."""
from copy import deepcopy
from decimal import Decimal, InvalidOperation
import json
import re
import unicodedata
from lxml import etree as ET

from formatting import ALIGN, W, field_paragraphs, put
from table_style import format_table


def top_table(doc, index):
    tables = doc.findall(W+"body/"+W+"tbl")
    if not 1 <= index <= len(tables):
        raise ValueError("table index out of range")
    return tables[index-1]


def rectangle(table, top, left, bottom, right):
    rows = table.findall(W+"tr")
    width = len(table.findall(W+"tblGrid/"+W+"gridCol"))
    if not (1 <= top <= bottom <= len(rows) and 1 <= left <= right <= width):
        raise ValueError("cell range out of bounds")
    if any(c.tag not in (W+"tblPr", W+"tblGrid", W+"tr") for c in table):
        raise ValueError("expected an unwrapped table")
    for row in rows[top-1:bottom]:
        items = row.findall(W+"tc")
        if (len(items) != width or any(n.tag not in {W+"tc", W+"tblPrEx", W+"trPr"} for n in row)
                or next(row.iter(W+"gridSpan", W+"vMerge", W+"hMerge", W+"gridBefore", W+"gridAfter",
                                 W+"trPrChange", W+"tcPrChange", W+"cellIns", W+"cellDel", W+"cellMerge"), None)
                is not None or next(row.iterfind(W+"trPr/"+W+"del"), None) is not None
                or next(row.iterfind(W+"trPr/"+W+"ins"), None) is not None):
            raise ValueError("expected complete rows without merged cells or structural revisions")
        yield items[left-1:right]


DIRECTIONS = {"horizontal": "lrTb", "down": "tbRl", "up": "btLr"}


def vertical_row_height(row):
    """A fully rotated row with automatic height can collapse to zero on import."""
    cells = row.findall(W+"tc")
    for cell in cells:
        direction = cell.find(W+"tcPr/"+W+"textDirection")
        if direction is None or direction.get(W+"val") not in ("btLr", "tbRl"):
            return 0
    pr = row.find(W+"trPr")
    if pr is None:
        pr = ET.Element(W+"trPr")
        cells[0].addprevious(pr)
    height = pr.find(W+"trHeight")
    if height is not None and height.get(W+"hRule", "atLeast") != "auto":
        return 0
    # Estimate one line in 12 pt. Cap the minimum for long prose and allow wrapping.
    units = max((sum(2 if unicodedata.east_asian_width(c) in ("F", "W") else 1
                     for t in p.iter(W+"t") for c in t.text or "")
                 for cell in cells for p in cell.findall(W+"p")), default=0)
    if height is None:
        height = ET.SubElement(pr, W+"trHeight")
    height.set(W+"val", str(120*min(24, max(6, units+2))))
    height.set(W+"hRule", "atLeast")
    return 1


def cells(parts, args):
    if not (args.align or args.vertical or args.direction):
        raise ValueError("choose --align, --vertical or --direction")
    table = top_table(parts.doc, args.table)
    adjusted = 0
    for items in rectangle(table, args.top, args.left, args.bottom, args.right):
        for cell in items:
            if any(n.tag not in (W+"tcPr", W+"p") for n in cell) or next(cell.iter(W+"pPrChange"), None) is not None:
                raise ValueError("nested table, control or revised paragraph")
            if args.vertical:
                put(put(cell, "tcPr"), "vAlign", val="center" if args.vertical == "middle" else args.vertical)
            if args.direction:
                put(put(cell, "tcPr"), "textDirection", val=DIRECTIONS[args.direction])
            if args.align:
                for p in cell.findall(W+"p"):
                    put(put(p, "pPr"), "jc", val=ALIGN[args.align])
        if args.direction in ("up", "down"):
            adjusted += vertical_row_height(items[0].getparent())
    return {"table": args.table, "cells": (args.bottom-args.top+1)*(args.right-args.left+1),
            "minimum_heights_added": adjusted}


def page_width(section):
    """Width between page margins, including all columns, in twips."""
    margins = section.find(W+"pgMar")
    size = section.find(W+"pgSz")
    if margins is None or size is None:
        raise ValueError("expected explicit page size and margins")
    return int(size.get(W+"w", "0")) - sum(
        int(margins.get(W+side, "0")) for side in ("left", "right", "gutter"))


def table_width(section, width_mm):
    """Use the narrowest available column. A spanning table needs its own section."""
    available = page_width(section)
    cols = section.find(W+"cols")
    if cols is not None:
        widths = [int(c.get(W+"w", "0")) for c in cols.findall(W+"col")]
        if cols.get(W+"equalWidth", "1") in ("0", "off", "false"):
            if not widths or min(widths) <= 0 or sum(widths) > available:
                raise ValueError("expected explicit column widths within the page margins")
            available = min(widths)
        else:
            count = int(cols.get(W+"num", "1"))
            gap = int(cols.get(W+"space", "-1"))
            if count < 1 or count > 1 and gap < 0 or len(widths) > count:
                raise ValueError("expected an explicit column count and spacing")
            available = (available-(count-1)*gap)//count
    if width_mm is None:
        return available
    try:
        mm = Decimal(width_mm)
    except InvalidOperation:
        raise ValueError("expected a table width in millimetres") from None
    if not mm.is_finite() or not 0 < mm <= 1000:
        raise ValueError("invalid table width in millimetres")
    twips = round(mm * 1440 / Decimal("25.4"))
    if twips > available:
        raise ValueError("table exceeds the available column width")
    return twips


def following_section(anchor):
    section = next((n for el in anchor.itersiblings() for n in
                    ([el] if el.tag == W+"sectPr" else el.findall(W+"pPr/"+W+"sectPr"))), None)
    if section is None or section.find(W+"pgSz") is None or section.find(W+"pgMar") is None:
        raise ValueError("expected explicit page size and margins")
    return section


def fixed_width(table, total):
    """Rescale column boundaries, keeping the total exact after rounding to twips."""
    grid = table.findall(W+"tblGrid/"+W+"gridCol")
    widths = [int(g.get(W+"w", "0")) for g in grid]
    rows = table.findall(W+"tr")
    if not widths or min(widths) < 1 or not rows:
        raise ValueError("expected explicit column widths and data rows")
    props = put(table, "tblPr")
    if (props.find(W+"tblpPr") is not None or
            any(n.get(W+"w", "0") != "0" for n in table.iter(W+"tblCellSpacing", W+"tblInd")) or
            any(row.find(W+"tblPrEx/"+W+"tblW") is not None for row in rows)):
        raise ValueError("resolve floating, indented, spaced or row-specific widths first")
    sizes = []
    original, previous, full = 0, 0, sum(widths)
    for width in widths:
        original += width
        edge = (original * total + full//2)//full
        sizes.append(edge-previous)
        previous = edge
    if min(sizes) < 100:
        raise ValueError("insufficient width for this table")
    if any(c.tag not in (W+"tblPr", W+"tblGrid", W+"tr") for c in table):
        raise ValueError("expected an unwrapped table")
    previous_spans = set()
    for row in rows:
        if (any(n.tag not in {W+"tc", W+"tblPrEx", W+"trPr"} for n in row)
                or next(row.iter(W+"hMerge", W+"gridBefore", W+"gridAfter", W+"trPrChange", W+"tcPrChange",
                                 W+"cellIns", W+"cellDel", W+"cellMerge"), None) is not None
                or any(row.find(W+"trPr/"+W+k) is not None for k in ("ins", "del"))):
            raise ValueError("resolve omitted columns, old horizontal merges or table revisions first")
        x, spans = 0, set()
        for cell in row.findall(W+"tc"):
            cp = put(cell, "tcPr")
            span = cp.find(W+"gridSpan")
            width = int(span.get(W+"val", "0")) if span is not None else 1
            end = x+width
            if width < 1 or end > len(sizes):
                raise ValueError("cell span exceeds the grid")
            vertical = cp.find(W+"vMerge")
            if vertical is not None:
                state = vertical.get(W+"val", "continue")
                if state != "restart" and (state != "continue" or (x, end) not in previous_spans):
                    raise ValueError("inconsistent vertical merge")
                spans.add((x, end))
            put(cp, "tcW", type="dxa", w=sum(sizes[x:end]))
            x = end
        if x != len(sizes):
            raise ValueError("row does not cover the grid")
        previous_spans = spans
    for col, size in zip(grid, sizes):
        col.set(W+"w", str(size))
    put(props, "tblW", type="dxa", w=total)
    put(props, "tblLayout", type="fixed")


def insert(parts, anchor, args):
    """Use the section containing the insertion point. Leave the existing content intact."""
    from sections import require_untracked, settings
    require_untracked(settings(parts)[1])
    if not 1 <= args.columns <= 63 or not 1 <= args.rows <= 32767 or args.rows*args.columns > 100_000:
        raise ValueError("expected a table with 1–63 columns and at most 100000 cells")
    if anchor.find(W+"pPr/"+W+"sectPr") is not None:
        raise ValueError("cannot insert immediately after a section break")
    available = table_width(following_section(anchor), args.width_mm)
    if available < args.columns*100:
        raise ValueError("insufficient width for this table")
    table = ET.Element(W+"tbl")
    props = ET.SubElement(table, W+"tblPr")
    ET.SubElement(props, W+"tblW", {W+"w": str(available), W+"type": "dxa"})
    if args.width_mm is not None:
        put(props, "tblLayout", type="fixed")
    grid = ET.SubElement(table, W+"tblGrid")
    w, extra = divmod(available, args.columns)
    widths = [str(w + int(i < extra)) for i in range(args.columns)]
    for twips in widths:
        ET.SubElement(grid, W+"gridCol", {W+"w": twips})
    data = None
    if args.data:
        data = json.loads(args.data.read_text(encoding="utf-8-sig"))
        if (not isinstance(data, list) or len(data) != args.rows
                or any(not isinstance(row, list) or len(row) != args.columns for row in data)
                or any(not isinstance(v, str) or any(c in v for c in "\r\n\t") for row in data for v in row)):
            raise ValueError("expected a matching JSON array of rows of single-line strings")
    for i in range(args.rows):
        row = ET.SubElement(table, W+"tr")
        for j, twips in enumerate(widths):
            cell = ET.SubElement(row, W+"tc")
            ET.SubElement(ET.SubElement(cell, W+"tcPr"), W+"tcW", {W+"w": twips, W+"type": "dxa"})
            p = ET.SubElement(cell, W+"p")
            if data and data[i][j]:
                node = ET.SubElement(ET.SubElement(p, W+"r"), W+"t")
                node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                node.text = data[i][j]
    format_table(parts, table, args)
    if (len(anchor) == 0 and anchor.getprevious() is None
            and anchor.getnext() is not None and anchor.getnext().tag == W+"sectPr"):
        anchor.addprevious(table)
    else:
        anchor.addnext(table)
        if table.getnext() is None or table.getnext().tag in (W+"sectPr", W+"tbl"):
            table.addnext(ET.Element(W+"p"))
    return {"rows": args.rows, "columns": args.columns}


BORDERS = ("single", "double", "triple", "dotted", "dashed", "dashSmallGap", "dotDash", "dotDotDash")
OPERATIONS = ("insert-row", "insert-column", "delete-row", "delete-column", "split", "delete-table")


def blank_cell(source):
    """Retain local styling without copying text, media, ranges or revision identifiers."""
    cell = ET.Element(W+"tc")
    props = source.find(W+"tcPr")
    if props is not None:
        cell.append(deepcopy(props))
    p = ET.SubElement(cell, W+"p")
    pp = source.find(W+"p/"+W+"pPr")
    if pp is not None:
        p.append(deepcopy(pp))
    return cell


def is_header(row):
    flag = row.find(W+"trPr/"+W+"tblHeader")
    return flag is not None and flag.get(W+"val", "1") in ("1", "true", "on")


def simple_content(cell):
    for p in cell:
        if p.tag == W+"tcPr":
            continue
        if p.tag != W+"p":
            return False
        for r in p:
            if r.tag == W+"pPr":
                continue
            if r.tag != W+"r" or any(n.tag not in {W+"rPr", W+"t", W+"tab", W+"br"} for n in r):
                return False
    return True


def table_note(parts, args):
    """Place the note below its table, independently of page footnotes."""
    from native import element, text, words
    from sections import require_untracked, settings
    require_untracked(settings(parts)[1])
    table = top_table(parts.doc, args.table)
    if not args.message.strip() or any(c in args.message for c in "\t\r\n"):
        raise ValueError("expected a single-line table note")
    fields = set(field_paragraphs(parts.doc))
    if not fields.isdisjoint(table.iter(W+"p")):
        raise ValueError("choose a table outside calculated fields")
    para = ET.Element(W+"p")
    anchor = table
    if args.cell is not None or args.mark is not None or args.expect is not None:
        if not args.cell or not args.expect or not re.fullmatch(r"[a-z†‡]|\*{1,3}", args.mark or ""):
            raise ValueError("a marked table note needs --cell ROW COLUMN, --expect and --mark a, *, **, ***, † or ‡")
        row, col = args.cell
        (cell,), = rectangle(table, row, col, row, col)
        paragraphs = cell.findall(W+"p")
        if (not simple_content(cell) or len(paragraphs) != 1 or text(paragraphs[0]) != args.expect
                or next(cell.iter(W+"rPrChange", W+"pPrChange"), None) is not None):
            raise ValueError("expected one plain, unchanged paragraph matching --expect")
        def superscript(run):
            if run is not None and run.find(W+"rPr/"+W+"vertAlign[@"+W+"val='superscript']") is not None:
                return text(run)
            return ""

        marks = {mark for run in table.iter(W+"r") if (mark := superscript(run))}
        if args.mark in marks:
            raise ValueError("this superscript already occurs in the table")
        # Append after contiguous notes whose superscripts already occur in this table.
        for p in table.itersiblings():
            if p.tag != W+"p" or p in fields or p.find(W+"pPr/"+W+"sectPr") is not None:
                break
            mark = superscript(p.find(W+"r"))
            if mark not in marks or not text(p).startswith(mark+" "):
                break
            anchor = p
        for target in (paragraphs[0], para):
            run = element(target, "r")
            element(element(run, "rPr"), "vertAlign", val="superscript")
            element(run, "t").text = args.mark
    words(para, (" " if args.mark else "")+args.message)
    anchor.addnext(para)
    return {"table": args.table, "mark": args.mark}


def sort_rows(parts, args):
    """Stable sort. Move complete rows and keep the declared header in place."""
    from sections import require_untracked, settings
    require_untracked(settings(parts)[1])
    table = top_table(parts.doc, args.table)
    rows = table.findall(W+"tr")
    width = len(table.findall(W+"tblGrid/"+W+"gridCol"))
    first = args.header_rows
    if not 0 <= first <= len(rows)-2 or not 1 <= args.column <= width:
        raise ValueError("choose a valid column and at least two data rows")
    if next(table.iter(*(W+x for x in ("tblPrChange", "tblGridChange", "tblPrExChange", "tblpPr",
                                       "pPrChange", "rPrChange", "sectPr", "cnfStyle"))), None) is not None:
        raise ValueError("resolve table overrides or changes before sorting")
    grid = list(rectangle(table, 1, 1, len(rows), width))
    if any(not simple_content(cell) for row in grid for cell in row):
        raise ValueError("sort only plain tables without anchors, revisions, fields or objects")
    if any(is_header(r) for r in rows[first:]):
        raise ValueError("repeated header outside --header-rows")

    def value(cell):
        ps = cell.findall(W+"p")
        if len(ps) != 1 or next(cell.iter(W+"tab", W+"br", W+"vanish"), None) is not None:
            raise ValueError("choose a single-line key without hidden text")
        return "".join(t.text or "" for t in ps[0].iter(W+"t")).strip()

    if args.expect_header is not None and (not first or value(grid[first-1][args.column-1]) != args.expect_header):
        raise ValueError("selected column header does not match --expect-header")
    pairs = []
    for row, cells_in_row in zip(rows[first:], grid[first:]):
        key = value(cells_in_row[args.column-1])
        if not key:
            raise ValueError("empty sort key")
        if args.numeric:
            if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", key):
                raise ValueError("expected plain decimal numbers without units or grouping")
            key = Decimal(key)
        else:
            key = unicodedata.normalize("NFC", key).casefold()
        pairs.append((key, row))
    pairs.sort(key=lambda pair: pair[0], reverse=args.descending)
    table.extend([row for _, row in pairs])
    return {"table": args.table, "sorted_rows": len(pairs), "column": args.column}


def structure(parts, args):
    """Edit a top-level rectangular grid. Each index refers to the input copy."""
    from sections import require_untracked, settings
    require_untracked(settings(parts)[1])
    table = top_table(parts.doc, args.table)
    rows = table.findall(W+"tr")
    cols = table.findall(W+"tblGrid/"+W+"gridCol")
    height, width = len(rows), len(cols)
    op, at = args.operation, args.at
    if args.expect is not None and args.expect != f"{height}x{width}":
        raise ValueError("table dimensions no longer match --expect")
    if args.after and not op.startswith("insert"):
        raise ValueError("--after applies only to insertion")
    if op == "delete-table":
        if at is not None:
            raise ValueError("delete-table does not take --at")
    elif at is None or not 1 <= at <= (width if op.endswith("column") else height):
        raise ValueError("choose a valid one-based --at row or column")
    guarded = ("tblPrChange", "tblGridChange", "tblPrExChange", "pPrChange", "rPrChange",
               "ins", "del", "moveTo", "moveFrom", "sectPr", "tblpPr", "sdt", "fldChar", "fldSimple")
    if (next(table.iter(*(W+k for k in guarded)), None) is not None or
            next(table.iterdescendants(W+"tbl"), None) is not None):
        raise ValueError("resolve fields, floating or nested tables, controls and structural changes first")
    region = list(rectangle(table, 1, 1, height, width))
    if op == "split":
        if at == 1 or next(table.iter(W+"tblCaption", W+"tblDescription", W+"tblHeader"), None) is not None:
            raise ValueError("split after a row in a table without a caption or repeating header")
        if next(table.iter(W+"bookmarkStart", W+"bookmarkEnd", W+"commentRangeStart", W+"commentRangeEnd"), None) is not None:
            raise ValueError("resolve ranges before splitting a table")
        other = ET.Element(W+"tbl")
        for node in table:
            if node.tag in (W+"tblPr", W+"tblGrid"):
                other.append(deepcopy(node))
        other.extend(rows[at-1:])
        separator = ET.Element(W+"p")
        table.addnext(separator)
        separator.addnext(other)
        return {"tables": [args.table, args.table+1]}
    if op.startswith("delete"):
        removed = (region[at-1] if op == "delete-row" else [r[at-1] for r in region] if op == "delete-column"
                   else [cell for row in region for cell in row])
        if not all(simple_content(cell) for cell in removed):
            raise ValueError("refusing to discard ranges, references or objects")
        if op == "delete-table":
            parent = table.getparent()
            prev, following = table.getprevious(), table.getnext()
            if following is None or following.tag == W+"sectPr" or (
                    prev is not None and prev.tag == following.tag == W+"tbl"):
                table.addnext(ET.Element(W+"p"))
            parent.remove(table)
            return {"removed_table": args.table}
    insert = op.startswith("insert")
    change = 1 if insert else -1
    if op.endswith("row"):
        if not 1 <= height+change <= 32767:
            raise ValueError("invalid resulting row count")
        current = rows[at-1]
        if insert:
            new = ET.Element(W+"tr")
            # Inserting below the last header adds a data row, not a second divider.
            source = current
            if args.after and is_header(current) and at < height and not is_header(rows[at]):
                source = rows[at]
            for node in source:
                new.append(blank_cell(node) if node.tag == W+"tc" else deepcopy(node))
            if is_header(new) and not args.after:
                for cell in new.findall(W+"tc"):
                    borders = cell.find(W+"tcPr/"+W+"tcBorders")
                    if borders is not None and len(borders) == 1 and borders[0].tag == W+"bottom":
                        borders.getparent().remove(borders)
            (current.addnext if args.after else current.addprevious)(new)
        else:
            table.remove(current)
        height += change
    else:
        if not 1 <= width+change <= 63:
            raise ValueError("invalid resulting column count")
        sizes = [int(g.get(W+"w", "0")) for g in cols]
        pref = table.find(W+"tblPr/"+W+"tblW")
        if min(sizes) < 1 or pref is not None and pref.get(W+"type") not in {"dxa", "auto"}:
            raise ValueError("choose explicit grid widths and an automatic or fixed table width")
        fixed = False
        if pref is not None and pref.get(W+"type") == "dxa":
            if int(pref.get(W+"w", "0")) != sum(sizes):
                raise ValueError("table and grid widths disagree")
            mode = table.find(W+"tblPr/"+W+"tblLayout")
            fixed = mode is not None and mode.get(W+"type") == "fixed"
            if not fixed:
                pref.set(W+"w", str(sum(sizes)+change*sizes[at-1]))
        for node in [cols[at-1], *(r[at-1] for r in region)]:
            if insert:
                new = blank_cell(node) if node.tag == W+"tc" else deepcopy(node)
                (node.addnext if args.after else node.addprevious)(new)
            else:
                node.getparent().remove(node)
        width += change
        if fixed:
            fixed_width(table, sum(sizes))
    return {"table": args.table, "rows": height, "columns": width}


def merge(parts, args):
    """Retain all cell contents in reading order in the anchor, including inline objects."""
    table = top_table(parts.doc, args.table)
    bottom = args.through_row if args.through_row is not None else args.row
    group = list(rectangle(table, args.row, args.first, bottom, args.last))
    if len({is_header(row[0].getparent()) for row in group}) > 1:
        raise ValueError("a vertical merge cannot span the repeating header boundary")
    width = len(group[0])
    if len(group)*width < 2:
        raise ValueError("select at least two cells")
    origin = group[0][0]
    total = None
    for row in group:
        widths = [cell.find(W+"tcPr/"+W+"tcW") for cell in row]
        if not all(w is not None and w.get(W+"type") == "dxa" and int(w.get(W+"w", "0")) > 0 for w in widths):
            raise ValueError("expected fixed cell widths")
        current = sum(int(w.get(W+"w")) for w in widths)
        if total is not None and current != total:
            raise ValueError("selected rows have different total widths")
        total = current
        props = row[0].find(W+"tcPr")
        put(props, "tcW", w=total)
        if width > 1:
            put(props, "gridSpan", val=width)
        if len(group) > 1:
            put(props, "vMerge", val="restart" if row[0] is origin else "continue")
        for cell in row:
            if cell is not origin:
                origin.extend([n for n in cell if n.tag != W+"tcPr"])
            if cell is not row[0]:
                cell.getparent().remove(cell)
        if row[0] is not origin:
            ET.SubElement(row[0], W+"p")
    return {"merged": width*len(group)}


def unmerge(parts, args):
    """Restore individual grid cells. Keep the entire merged content in the top-left cell."""
    table = top_table(parts.doc, args.table)
    rows = table.findall(W+"tr")
    grid = table.findall(W+"tblGrid/"+W+"gridCol")
    if not (1 <= args.row <= len(rows) and 1 <= args.first <= len(grid)):
        raise ValueError("cell out of bounds")
    if any(n.tag not in {W+"tblPr", W+"tblGrid", W+"tr"} for n in table):
        raise ValueError("expected ordinary rows")
    group = []
    width = 0
    for row in rows[args.row-1:]:
        cells = row.findall(W+"tc")
        if (len(cells) < args.first or next(row.iter(W+"hMerge", W+"gridBefore", W+"gridAfter",
                W+"trPrChange", W+"tcPrChange", W+"cellIns", W+"cellDel", W+"cellMerge", W+"tbl"), None) is not None
                or any(n.tag not in {W+"trPr", W+"tc", W+"tblPrEx"} for n in row)
                or row.find(W+"trPr/"+W+"ins") is not None or row.find(W+"trPr/"+W+"del") is not None):
            raise ValueError("unexpected table structure")
        cell = cells[args.first-1]
        vertical = cell.find(W+"tcPr/"+W+"vMerge")
        state = vertical.get(W+"val", "continue") if vertical is not None else None
        span = cell.find(W+"tcPr/"+W+"gridSpan")
        columns = int(span.get(W+"val")) if span is not None else 1
        if not group:
            if state == "continue" or (state is None and columns == 1):
                raise ValueError("choose the origin of a merged region")
            width = columns
        elif state != "continue":
            break
        elif any(n.tag != W+"tcPr" and (n.tag != W+"p" or len(n)) for n in cell):
            raise ValueError("nonempty continuation cell")
        if (columns != width or len(cells)+width-1 != len(grid) or width < 1
                or any(other is not cell and other.find(W+"tcPr/"+W+"gridSpan") is not None for other in cells)):
            raise ValueError("expected a rectangular merge with no other horizontal spans in these rows")
        group.append(cell)
        if state is None:
            break
    columns = [int(g.get(W+"w", "0")) for g in grid[args.first-1:args.first-1+width]]
    if len(columns) != width or min(columns) < 1:
        raise ValueError("expected grid column widths")
    for cell in group:
        props = cell.find(W+"tcPr")
        for tag in ("gridSpan", "vMerge"):
            if (item := props.find(W+tag)) is not None:
                props.remove(item)
        put(props, "tcW", w=columns[0], type="dxa")
        prev = cell
        for twips in columns[1:]:
            new = ET.Element(W+"tc")
            new.append(deepcopy(props))
            put(new[0], "tcW", w=twips)
            ET.SubElement(new, W+"p")
            prev.addnext(new)
            prev = new
    return {"rows": len(group), "columns": width}


def divide(total, n):
    if total < n:
        raise ValueError("missing or invalid dimensions")
    q, r = divmod(total, n)
    return [q+int(i < r) for i in range(n)]


def outside_override(table):
    """Only direct borders on the perimeter can mask an outside rule."""
    rows = table.findall(W+"tr")
    for row in rows:
        if row.find(W+"tblPrEx/"+W+"tblBorders") is not None:
            return True
        cells = row.findall(W+"tc")
        for cell in cells:
            border = cell.find(W+"tcPr/"+W+"tcBorders")
            if border is None:
                continue
            if ((cell is cells[0] or cell is cells[-1]) and
                    any(border.find(W+s) is not None for s in ("left", "start", "right", "end"))):
                return True
            if ((row is rows[0] and border.find(W+"top") is not None) or
                    (row is rows[-1] and border.find(W+"bottom") is not None)):
                return True
    return False


def layout(parts, args):
    from sections import require_untracked, settings
    require_untracked(settings(parts)[1])
    if not (args.outside or args.distribute or args.clear_style or args.clear_formatting or args.fit or args.style or args.preset
            or args.reset_borders or args.clear_shading or args.width_mm is not None):
        raise ValueError("choose a table layout option")
    table = top_table(parts.doc, args.table)
    if next(table.iter(W+"tblPrChange", W+"tblGridChange", W+"tblPrExChange"), None) is not None:
        raise ValueError("resolve table changes first")
    props = put(table, "tblPr")
    format_table(parts, table, args)
    if args.clear_style:
        style = props.find(W+"tblStyle")
        if style is None:
            raise ValueError("no explicit table style")
        props.remove(style)
    if args.outside:
        if outside_override(table):
            raise ValueError("cell or row overrides may mask the table border")
        borders = put(props, "tblBorders")
        for side in ("top", "left", "bottom", "right"):
            edge = put(borders, side, val=args.outside)
            if not edge.get(W+"sz"):
                edge.set(W+"sz", "4")
    if args.width_mm is not None:
        fixed_width(table, table_width(following_section(table), args.width_mm))
    elif args.distribute or args.fit:
        grid = table.findall(W+"tblGrid/"+W+"gridCol")
        rows = table.findall(W+"tr")
        region = list(rectangle(table, 1, 1, len(rows), len(grid)))
        if args.distribute == "rows":
            height = [r.find(W+"trPr/"+W+"trHeight") for r in rows]
            if any(e is None or int(e.get(W+"val", "0")) < 1 for e in height):
                raise ValueError("need explicit heights on every row")
            sizes = divide(sum(int(e.get(W+"val")) for e in height), len(rows))
            for node, n in zip(height, sizes):
                node.set(W+"val", str(n))
        elif args.distribute == "columns":
            widths = [int(g.get(W+"w", "0")) for g in grid]
            if min(widths) < 1:
                raise ValueError("expected explicit grid widths")
            sizes = divide(sum(widths), len(grid))
            for col, n in zip(grid, sizes):
                col.set(W+"w", str(n))
            preferred = props.find(W+"tblW")
            pct = preferred is not None and preferred.get(W+"type") == "pct"
            cell_widths = divide(5000, len(grid)) if pct else sizes
            for row in region:
                for cell, n in zip(row, cell_widths):
                    put(put(cell, "tcPr"), "tcW", type="pct" if pct else "dxa", w=n)
        else:
            window = args.fit == "window"
            put(props, "tblLayout", type="autofit")
            put(props, "tblW", type="pct" if window else "auto", w=5000 if window else 0)
            for row in region:
                for cell in row:
                    put(put(cell, "tcPr"), "tcW", type="auto", w=0)
    return {"table": args.table}
