"""Use a document's own table styles first. Install a portable preset only on request."""
from colorsys import hls_to_rgb, rgb_to_hls
import re

from lxml import etree as ET

from formatting import W, put, related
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
    if args.accent is not None and preset not in THEMED:
        raise ValueError("--accent requires header, dark or colorful")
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
