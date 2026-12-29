"""Read or format existing cells without rewriting formulas, cached values or drawings."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET
from package_io import RID, relpath, save, target, xml

X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
MAIN = "xl/workbook.xml"


def locate(book, sheet, requested):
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
    root = xml(book, parts["worksheet"])
    wanted = set(requested)
    cells = {c.get("r"): c for c in root.iter(X+"c") if c.get("r") in wanted}
    if "styles" not in parts:
        raise ValueError("missing style table")
    return parts, root, cells, xml(book, parts["styles"])


def get_style(cell, sheet, styles):
    style = cell.get("s") or cell.getparent().get("s")
    if not style:
        col = 0
        for ch in re.match(r"[A-Z]+", cell.get("r")).group():
            col = col*26+ord(ch)-64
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
            info["value"] = "".join(n.text or "" for n in strings[int(info["value"])].iter(X+"t"))
        elif info["type"] == "inlineStr":
            info["value"] = "".join(n.text or "" for n in cell.iter(X+"t"))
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
    args = parser.parse_args()
    for address in args.cells:
        match = re.fullmatch("([A-Z]{1,3})([1-9][0-9]{0,6})", address)
        if not match or (len(match[1]) == 3 and match[1] > "XFD") or int(match[2]) > 1048576:
            raise ValueError("use single cell addresses from A1 to XFD1048576")
    edits = any(v is not None for v in (args.bold, args.italic, args.size, args.color, args.fill))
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
            parts, sheet, cells, styles = locate(book, args.sheet, args.cells)
            missing = set(args.cells) - set(cells)
            if missing:
                raise ValueError("cannot style missing cells: "+", ".join(sorted(missing)))
            if sheet.find(X+"sheetProtection") is not None:
                raise ValueError("protected sheet: use the native editor")
            changed = {}
            for cell in cells.values():
                xf = get_style(cell, sheet, styles)
                if xf not in changed:
                    changed[xf] = style(styles, xf, args)
                cell.set("s", changed[xf])
            save(book, args.output, {parts["worksheet"]: sheet, parts["styles"]: styles})
    with ZipFile(args.output or args.source) as book:
        for info in describe(book, args):
            print(json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, IndexError, KeyError, OSError, ValueError, ET.XMLSyntaxError) as exc:
        raise SystemExit(str(exc)) from None
