"""Read or format cells and column widths without recalculation or drawing changes."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET
from package_io import RID, relpath, save, target, xml
from text_runs import X, decode_text, describe_text, shared_item

MAIN = "xl/workbook.xml"


def worksheet(book, sheet):
    matches = [s for s in xml(book, MAIN).iter(X+"sheet") if s.get("name") == sheet]
    if len(matches) != 1:
        raise ValueError("expected an existing worksheet name")
    match = matches[0]
    rels = xml(book, relpath(MAIN))
    parts = {r.get("Type", "").rsplit("/", 1)[-1]: target(MAIN, r.get("Target")) for r in rels
             if r.get("TargetMode") != "External" and
             (r.get("Id") == match.get(RID+"id") or r.get("Type", "").endswith(("/styles", "/sharedStrings")))}
    if "worksheet" not in parts:
        raise ValueError("expected a worksheet")
    return parts, xml(book, parts["worksheet"])


def locate(book, sheet, requested):
    parts, root = worksheet(book, sheet)
    wanted = set(requested)
    cells = {}
    for cell in root.iter(X+"c"):
        key = cell.get("r")
        if key in wanted:
            if key in cells:
                raise ValueError("duplicate cell: "+key)
            cells[key] = cell
    if "styles" not in parts:
        raise ValueError("missing style table")
    return parts, root, cells, xml(book, parts["styles"])


def column_number(name):
    index = 0
    for ch in name:
        index = index*26+ord(ch)-64
    if not 1 <= index <= 16384:
        raise ValueError("use columns A to XFD")
    return index


def columns(sheet):
    groups = sheet.findall(X+"cols")
    if len(groups) > 1:
        raise ValueError("multiple column definitions: use the native editor")
    previous = 0
    for node in groups[0] if groups else ():
        left, right = int(node.get("min", "0")), int(node.get("max", "0"))
        if node.tag != X+"col" or not previous < left <= right <= 16384:
            raise ValueError("invalid or overlapping column spans")
        yield left, right, node
        previous = right


def resize(sheet, targets, width):
    # Split a shared span only at selected columns. Keep hidden, outline and style flags.
    spans = list(columns(sheet))
    group = sheet.find(X+"cols")
    if group is None:
        data = sheet.find(X+"sheetData")
        if data is None:
            raise ValueError("missing sheet data")
        group = ET.Element(X+"cols")
        data.addprevious(group)
    for start, end, col in spans:
        selected = sorted(i for i in targets if start <= i <= end)
        if not selected:
            continue
        for i in selected:
            if start < i:
                prefix = deepcopy(col)
                prefix.attrib.update({"min": str(start), "max": str(i-1)})
                col.addprevious(prefix)
            item = deepcopy(col)
            item.attrib.update({"min": str(i), "max": str(i)})
            item.attrib.pop("bestFit", None)
            col.addprevious(item)
            targets[i] = item
            start = i+1
        if start <= end:
            col.set("min", str(start))
        else:
            group.remove(col)
    for i, col in sorted(targets.items()):
        if col is None:
            col = ET.Element(X+"col", min=str(i), max=str(i))
            at = next((n for n, c in enumerate(group) if int(c.get("min")) > i), len(group))
            group.insert(at, col)
        col.attrib.update({"width": str(width), "customWidth": "1"})


def column_info(book, args):
    _, sheet = worksheet(book, args.sheet)
    spans = list(columns(sheet))
    for name in args.cells:
        i = column_number(name)
        attrs = next((c.attrib for lo, hi, c in spans if lo <= i <= hi), {})
        yield dict(column=name, width=attrs.get("width"), hidden=attrs.get("hidden") in ("1", "true"))


def get_style(cell, sheet, styles):
    style = cell.get("s") or cell.getparent().get("s")
    if not style:
        col = column_number(re.match(r"[A-Z]+", cell.get("r")).group())
        style = next((c.get("style") for c in sheet.iter(X+"col")
                      if int(c.get("min")) <= col <= int(c.get("max")) and c.get("style")), "0")
    return styles.find(X+"cellXfs")[int(style)]


def describe(book, args):
    parts, sheet, cells, styles = locate(book, args.sheet, args.cells)
    strings = None
    for name in args.cells:
        if name not in cells:
            yield dict(cell=name, type="blank", value=None, exists=False)
            continue
        cell = cells[name]
        xf = get_style(cell, sheet, styles)
        font = styles.find(X+"fonts")[int(xf.get("fontId", "0"))]
        fill = styles.find(X+"fills")[int(xf.get("fillId", "0"))]
        info = dict(cell=name, type=cell.get("t", "n"), value=cell.findtext(X+"v"),
                    formula=cell.findtext(X+"f"), numFmtId=xf.get("numFmtId", "0"))
        if info["type"] == "s":
            if strings is None:
                strings = xml(book, parts["sharedStrings"])
            info.update(describe_text(shared_item(strings, info["value"])))
        elif info["type"] == "inlineStr":
            item = cell.find(X+"is")
            info.update(describe_text(item) if item is not None else {"value": ""})
        elif info["type"] == "str" and info["value"]:
            info["value"] = decode_text(info["value"])
        for k, tag in (("bold", "b"), ("italic", "i")):
            prop = font.find(X+tag)
            info[k] = prop is not None and prop.get("val", "1") not in ("0", "false")
        for k, el in (("color", font.find(X+"color")), ("size", font.find(X+"sz")),
                      ("fill", fill.find(X+"patternFill/"+X+"fgColor"))):
            if el is not None:
                info[k] = dict(el.attrib)
        yield info


def index(group, node):
    # Never change shared font, fill or xf records in place.
    signature = ET.tostring(node, with_tail=False)
    for i, existing in enumerate(group):
        if ET.tostring(existing, with_tail=False) == signature:
            return i
    group.append(node)
    group.set("count", str(len(group)))
    return len(group)-1


def style(styles, current, args):
    xf = deepcopy(current)
    if any(v is not None for v in (args.bold, args.italic, args.size, args.color)):
        fonts = styles.find(X+"fonts")
        font = deepcopy(fonts[int(xf.get("fontId", "0"))])
        for tag, val in (("b", args.bold), ("i", args.italic), ("sz", args.size), ("color", args.color)):
            if val is None:
                continue
            for child in font.findall(X+tag):
                font.remove(child)
            if tag == "color":
                ET.SubElement(font, X+tag, rgb="FF"+val.upper())
            else:
                ET.SubElement(font, X+tag, val=str(int(val)) if isinstance(val, bool) else str(val))
        xf.set("fontId", str(index(fonts, font)))
        xf.set("applyFont", "1")
    if args.fill is not None:
        fill = ET.Element(X+"fill", nsmap={None: X[1:-1]})
        pattern = ET.SubElement(fill, X+"patternFill", patternType="solid")
        ET.SubElement(pattern, X+"fgColor", rgb="FF"+args.fill.upper())
        ET.SubElement(pattern, X+"bgColor", indexed="64")
        xf.set("fillId", str(index(styles.find(X+"fills"), fill)))
        xf.set("applyFill", "1")
    return str(index(styles.find(X+"cellXfs"), xf))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("sheet")
    parser.add_argument("cells", nargs="+", type=str.upper)
    parser.add_argument("-o", "--output", type=Path)
    parser.add_argument("--bold", action=argparse.BooleanOptionalAction)
    parser.add_argument("--italic", action=argparse.BooleanOptionalAction)
    parser.add_argument("--size", type=float, help="points")
    parser.add_argument("--color", help="font RRGGBB")
    parser.add_argument("--fill", help="background RRGGBB")
    parser.add_argument("--width", type=float, help="OOXML width for column letters, e.g. C D --width 18")
    args = parser.parse_args()
    by_column = all(re.fullmatch("[A-Z]{1,3}", key) for key in args.cells)
    for address in (() if by_column else args.cells):
        match = re.fullmatch("([A-Z]{1,3})([1-9][0-9]{0,6})", address)
        if not match or (len(match[1]) == 3 and match[1] > "XFD") or int(match[2]) > 1048576:
            raise ValueError("use single cell addresses from A1 to XFD1048576")
    edits = any(v is not None for v in (args.bold, args.italic, args.size, args.color, args.fill))
    if (by_column and edits) or (not by_column and args.width is not None):
        raise ValueError("use column letters for width, cell addresses for formatting")
    if args.width is not None and not 0 < args.width <= 255:
        raise ValueError("width must be positive and at most 255")
    edits = edits or args.width is not None
    if edits != bool(args.output):
        raise ValueError("provide both formatting and -o, or neither to inspect")
    if args.size is not None and not 1 <= args.size <= 409:
        raise ValueError("font size must be 1 to 409 pt")
    for color in (args.color, args.fill):
        if color is not None and not re.fullmatch("[a-fA-F0-9]{6}", color):
            raise ValueError("expected six-digit RGB color")
    if edits:
        if args.source.suffix.lower() != args.output.suffix.lower():
            raise ValueError("preserve workbook type")
        with ZipFile(args.source) as book:
            if by_column:
                parts, sheet = worksheet(book, args.sheet)
            else:
                parts, sheet, cells, styles = locate(book, args.sheet, args.cells)
                missing = set(args.cells) - set(cells)
                if missing:
                    raise ValueError("cannot style missing cells: "+", ".join(sorted(missing)))
            if sheet.find(X+"sheetProtection") is not None:
                raise ValueError("protected sheet: use the native editor")
            changes = {parts["worksheet"]: sheet}
            if by_column:
                resize(sheet, {column_number(key): None for key in args.cells}, args.width)
            else:
                changed = {}
                for cell in cells.values():
                    xf = get_style(cell, sheet, styles)
                    if xf not in changed:
                        changed[xf] = style(styles, xf, args)
                    cell.set("s", changed[xf])
                changes[parts["styles"]] = styles
            save(book, args.output, changes)
    with ZipFile(args.output or args.source) as book:
        report = column_info if by_column else describe
        for info in report(book, args):
            print(json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, IndexError, KeyError, OSError, ValueError, ET.XMLSyntaxError) as exc:
        raise SystemExit(str(exc)) from None
