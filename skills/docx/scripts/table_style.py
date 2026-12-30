"""Native table rules and named styles. Never modify a shared template definition."""
from colorsys import hls_to_rgb, rgb_to_hls
import re

from lxml import etree as ET

from formatting import W, put, related, units
from package_io import xml

PRESETS = {"grid": "Table Grid", "plain": "Plain Table 1", "header": "Grid Table 4",
           "dark": "Grid Table 5 Dark", "colorful": "Grid Table 6 Colorful"}
THEMED = {"header", "dark", "colorful"}
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def styles(parts):
    path = related(parts.package, "styles")
    root = xml(parts.package, path)
    if root.tag != W+"styles":
        raise ValueError("invalid Word styles part")
    items = {}
    for s in root.findall(W+"style"):
        key = s.get(W+"styleId")
        if not key or key in items:
            raise ValueError("missing or ambiguous style ID")
        items[key] = s
    return path, root, items


def name(style):
    label = style.find(W+"name")
    return label.get(W+"val", "") if label is not None else ""


def add(parent, tag, **attrs):
    return ET.SubElement(parent, W+tag, {W+k: str(v) for k, v in attrs.items()})


def discard(parent, tag):
    if parent is not None:
        for node in parent.findall(W+tag):
            parent.remove(node)


def rule_size(value):
    size = units(value, 8, 12, positive=True)
    if size < 2:
        raise ValueError("line width must be 0.25 to 12 pt in eighths of a point")
    return size


def reset_format(table, *, shading=False):
    discard(table.find(W+"tblPr"), "shd" if shading else "tblBorders")
    for row in table.findall(W+"tr"):
        discard(row.find(W+"tblPrEx"), "shd" if shading else "tblBorders")
        for cell in row.findall(W+"tc"):
            discard(cell.find(W+"tcPr"), "shd" if shading else "tcBorders")


def editable_rows(table):
    rows = table.findall(W+"tr")
    if not rows or any(n.tag not in {W+"tblPr", W+"tblGrid", W+"tr"} for n in table):
        raise ValueError("expected a table with unwrapped rows")
    if any(n.tag not in {W+"tblPrEx", W+"trPr", W+"tc"} for row in rows for n in row):
        raise ValueError("expected unwrapped table cells")
    revisions = ("tblPrChange", "tblGridChange", "tblPrExChange", "trPrChange", "tcPrChange",
                 "cellIns", "cellDel", "cellMerge")
    if (next(table.iter(*(W+n for n in revisions)), None) is not None or
            any(row.find(W+"trPr/"+W+k) is not None for row in rows for k in ("ins", "del"))):
        raise ValueError("resolve table revisions before changing formatting")
    return rows


def clear_formatting(table):
    """Clear the selected table's appearance. Retain text, paragraph properties, geometry and nested tables."""
    rows = editable_rows(table)
    props = table.find(W+"tblPr")
    discard(props, "tblStyle")
    for prop in [props, *table.findall(W+"tr/"+W+"tblPrEx")]:
        for tag in ("jc", "tblBorders", "shd", "tblCellMar"):
            discard(prop, tag)
    for row in rows:
        for tag in ("tblHeader", "cantSplit", "jc"):
            discard(row.find(W+"trPr"), tag)
        for cell in row.findall(W+"tc"):
            for tag in ("tcBorders", "shd", "tcMar", "vAlign"):
                discard(cell.find(W+"tcPr"), tag)


def three_line(table, header_rows=None, outer_pt="1.5", inner_pt="0.75"):
    """Apply to one w:tbl, including python-docx Table._tbl. Never descend into nested tables."""
    outer, inner = rule_size(outer_pt), rule_size(inner_pt)
    rows = editable_rows(table)
    if header_rows is None:
        header_rows = 0
        for row in rows:
            flag = row.find(W+"trPr/"+W+"tblHeader")
            if flag is None or flag.get(W+"val", "1") in ("0", "false", "off"):
                break
            header_rows += 1
        header_rows = header_rows or int(len(rows) > 1)
    if not 0 <= header_rows < len(rows):
        raise ValueError("leave at least one data row after --header-rows")
    if header_rows:
        for cell in rows[header_rows].findall(W+"tc"):
            merge = cell.find(W+"tcPr/"+W+"vMerge")
            if merge is not None and merge.get(W+"val", "continue") == "continue":
                raise ValueError("a vertical merge spans the header boundary; adjust --header-rows")
    props = put(table, "tblPr")
    discard(props, "tblStyle")
    reset_format(table)
    borders = put(props, "tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        if edge in ("top", "bottom"):
            add(borders, edge, val="single", sz=outer, color="000000")
        else:
            add(borders, edge, val="nil")
    for index, row in enumerate(rows, 1):
        extra = row.find(W+"tblPrEx")
        tr = row.find(W+"trPr")
        discard(tr, "tblHeader")
        if index <= header_rows:
            if tr is None:
                tr = ET.Element(W+"trPr")
                row.insert(int(extra is not None), tr)
            add(tr, "tblHeader")
        if index == header_rows:
            for cell in row.findall(W+"tc"):
                add(put(put(cell, "tcPr"), "tcBorders"), "bottom", val="single", sz=inner, color="000000")
    return header_rows


def options(cmd, *, inserting):
    group = cmd.add_mutually_exclusive_group()
    presets = ["three-line", *PRESETS]
    if inserting:
        presets.append("inherit")
    else:
        group.add_argument("--clear-style", action="store_true", help="detach the named style, keep direct formatting")
        group.add_argument("--clear-formatting", action="store_true",
                           help="clear table style, borders, shading, margins, table and vertical alignment, "
                                "repeating headers and row split restrictions. Keep paragraph and text formatting")
        cmd.add_argument("--reset-borders", action="store_true", help="remove direct table, row and cell borders")
        cmd.add_argument("--clear-shading", action="store_true", help="remove direct table, row and cell shading")
    group.add_argument("--style", help="existing table style ID")
    group.add_argument("--preset", choices=presets, help="new tables default to three-line")
    cmd.add_argument("--accent", type=int, choices=range(1, 7))
    cmd.add_argument("--header-rows", type=int, help="repeated rows above the divider (0 for no header)")
    cmd.add_argument("--outer-pt", help="three-line top and bottom width in points (default 1.5)")
    cmd.add_argument("--inner-pt", help="three-line header rule width in points (default 0.75)")


def format_table(parts, table, args):
    preset = args.preset
    if args.action == "table" and args.style is None and preset is None:
        preset = "three-line"
    if args.accent is not None and preset not in THEMED:
        raise ValueError("--accent requires header, dark or colorful")
    if args.action == "layout" and (args.reset_borders or args.clear_shading):
        if next(table.iter(W+"trPrChange", W+"tcPrChange"), None) is not None:
            raise ValueError("resolve row and cell revisions first")
        if args.reset_borders and preset != "three-line":
            reset_format(table)
        if args.clear_shading:
            reset_format(table, shading=True)
    if preset == "three-line":
        if getattr(args, "outside", None):
            raise ValueError("choose either --outside or --preset three-line")
        three_line(table, args.header_rows, "1.5" if args.outer_pt is None else args.outer_pt,
                   "0.75" if args.inner_pt is None else args.inner_pt)
    elif any(v is not None for v in (args.header_rows, args.outer_pt, args.inner_pt)):
        raise ValueError("header rows and rule widths require the three-line preset")
    elif args.action == "layout" and args.clear_formatting:
        if args.outside:
            raise ValueError("choose either --outside or --clear-formatting")
        clear_formatting(table)
    elif args.style is not None or preset in PRESETS:
        apply(parts, put(table, "tblPr"), args)


def accent_color(parts, key):
    theme = xml(parts.package, related(parts.package, "theme"))
    color = theme.find(A+"themeElements/"+A+"clrScheme/"+A+key+"/"+A+"srgbClr")
    if color is None or not re.fullmatch("[0-9A-Fa-f]{6}", color.get("val", "")):
        raise ValueError("expected an RGB accent in the document theme")
    return color.get("val").upper()


def tint(rgb, weight):
    h, l, s = rgb_to_hls(*(n/255 for n in bytes.fromhex(rgb)))
    return "".join(f"{round(n*255):02X}" for n in hls_to_rgb(h, 1-(1-l)*weight/255, s))


def define(parts, root, items, key, label, preset, accent):
    defaults = [k for k, v in items.items() if v.get(W+"type") == "table"
                and v.get(W+"default") in {"1", "true", "on"}]
    if len(defaults) != 1:
        raise ValueError("expected one default table style")
    style = add(root, "style", type="table", styleId=key)
    add(style, "name", val=label)
    add(style, "basedOn", val=defaults[0])
    add(style, "uiPriority", val=59)
    add(style, "qFormat")
    props = add(style, "tblPr")
    add(props, "tblStyleRowBandSize", val=1)
    add(props, "tblStyleColBandSize", val=1)
    borders = add(props, "tblBorders")
    edge = "000000" if preset == "grid" else "BFBFBF"
    theme = {}
    if preset in THEMED:
        slot = "accent"+str(accent)
        rgb = accent_color(parts, slot)
        edge = tint(rgb, 153)
        theme = dict(themeColor=slot, themeTint="99")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        add(borders, side, val="single", sz=4, color=edge, **theme)
    if preset == "grid":
        return

    def region(kind, fill, bold=False, color=None, **attrs):
        group = add(style, "tblStylePr", type=kind)
        if bold:
            text = add(group, "rPr")
            add(text, "b")
            add(text, "bCs")
            if color:
                add(text, "color", val=color)
        add(add(group, "tcPr"), "shd", val="clear", color="auto", fill=fill, **attrs)

    if preset == "plain":
        region("band1Horz", "F2F2F2")
        return
    weight = 76 if preset == "colorful" else 38
    region("band1Horz", tint(rgb, weight), themeFill=slot, themeFillTint=f"{weight:02X}")
    # Pick a readable foreground even for light accents in the user's theme.
    brightness = sum(w*c for w, c in zip((.299, .587, .114), bytes.fromhex(rgb)))
    fg = "FFFFFF" if brightness < 140 else "000000"
    if preset == "dark":
        region("firstCol", rgb, True, fg, themeFill=slot)
    region("firstRow", rgb, True, fg, themeFill=slot)


def apply(parts, props, args):
    path, root, items = styles(parts)
    if args.style is not None:
        if args.style not in items or items[args.style].get(W+"type") != "table":
            raise ValueError("use a table style ID from table-styles")
        put(props, "tblStyle", val=args.style)
        return
    preset = args.preset
    label = PRESETS[preset]
    accent = args.accent or 1
    if preset in THEMED:
        label += " - Accent "+str(accent)
    key = label.replace(" ", "")
    matches = [k for k, s in items.items() if s.get(W+"type") == "table"
               and name(s).casefold() == label.casefold()]
    if len(matches) > 1 or (not matches and key in items):
        raise ValueError("ambiguous preset; use the exact template table style ID")
    if matches:
        key = matches[0]
    else:
        define(parts, root, items, key, label, preset, accent)
        parts.changes[path] = root
    put(props, "tblStyle", val=key)
    put(props, "tblLook", val="04A0", firstRow=1, lastRow=0, firstColumn=1, lastColumn=0, noHBand=0, noVBand=1)
