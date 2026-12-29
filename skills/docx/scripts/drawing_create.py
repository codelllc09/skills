"""Insert an editable floating shape into a clean body paragraph."""
from copy import deepcopy

from lxml import etree as ET

from drawing_layout import A, POINT, WP, legacy_style
from drawing_style import DIRECTIONS, GEOMETRY, V, WPS, color, set_geometry
from formatting import W, units
from native import element, paragraph, words

MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"


def options(cmd):
    cmd.add_argument("paragraph", type=int)
    cmd.add_argument("kind", choices=(*GEOMETRY, "textbox"))
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--x-pt", required=True)
    cmd.add_argument("--y-pt", required=True)
    cmd.add_argument("--width-pt", required=True)
    cmd.add_argument("--height-pt", required=True)
    cmd.add_argument("--text", help="plain text with optional line breaks")
    cmd.add_argument("--text-direction", choices=DIRECTIONS)


def pt(value):
    return f"{value/POINT:.5f}".rstrip("0").rstrip(".")+"pt"


def insert(parts, args):
    root = parts.doc
    p = paragraph(root, args.paragraph)
    box = args.kind == "textbox"
    if not box and (args.text is not None or args.text_direction):
        raise ValueError("text and writing direction require a text box")
    if args.text is not None and any(ch in args.text for ch in "\t\r"):
        raise ValueError("use plain text and LF line breaks")
    if not args.name.strip() or len(args.name) > 255 or any(c in args.name for c in "\r\n\t"):
        raise ValueError("expected a short, unique object name")
    descriptions = list(root.iter(WP+"docPr"))
    if any(d.get("name", "").casefold() == args.name.casefold() for d in descriptions):
        raise ValueError("duplicate drawing name")
    if next(p.iter(*(W+k for k in ("sectPr", "ins", "del", "moveFrom", "moveTo", "pPrChange",
                                   "framePr", "sdt", "numPr", "fldSimple"))), None) is not None:
        raise ValueError("choose a plain paragraph without a section boundary")
    x, y = (units(v, POINT, 1584) for v in (args.x_pt, args.y_pt))
    width, height = (units(v, POINT, 1584, True) for v in (args.width_pt, args.height_pt))
    section = next((e for n in p.itersiblings() for e in
                    ([n] if n.tag == W+"sectPr" else n.findall(W+"pPr/"+W+"sectPr"))), None)
    page = None if section is None else section.find(W+"pgSz")
    if (page is None or x+width > int(page.get(W+"w", "0"))*635 or y+height > int(page.get(W+"h", "0"))*635):
        raise ValueError("check page size and choose a box entirely on the page")
    number = 1+max((int(d.get("id", "0")) for d in descriptions), default=0)
    level = 1+max((int(d.get("relativeHeight", "0")) for d in root.iter(WP+"anchor")), default=0)
    if max(level, number) > 4294967295:
        raise ValueError("no free object identifier or stacking level")
    run = element(p, "r")
    ns = {k: v[1:-1] for k, v in (("mc", MC), ("wps", WPS), ("wp", WP), ("a", A), ("v", V))}
    alt = ET.SubElement(run, MC+"AlternateContent", nsmap=ns)
    prefix = next(k for k, v in alt.nsmap.items() if v == WPS[1:-1] and k)
    choice = ET.SubElement(alt, MC+"Choice", Requires=prefix)
    frame = ET.SubElement(element(choice, "drawing"), WP+"anchor", simplePos="0", behindDoc="0",
                          locked="0", layoutInCell="1", allowOverlap="1", relativeHeight=str(level),
                          distT="0", distB="0", distL="114300", distR="114300")
    ET.SubElement(frame, WP+"simplePos", x="0", y="0")
    for axis, offset in (("H", x), ("V", y)):
        pos = ET.SubElement(frame, WP+"position"+axis, relativeFrom="page")
        ET.SubElement(pos, WP+"posOffset").text = str(offset)
    dims = dict(cx=str(width), cy=str(height))
    ET.SubElement(frame, WP+"extent", dims)
    ET.SubElement(frame, WP+"effectExtent", l="0", t="0", r="0", b="0")
    ET.SubElement(frame, WP+"wrapNone")
    ET.SubElement(frame, WP+"docPr", id=str(number), name=args.name)
    ET.SubElement(frame, WP+"cNvGraphicFramePr")
    graphic = ET.SubElement(frame, A+"graphic")
    data = ET.SubElement(graphic, A+"graphicData", uri=WPS[1:-1])
    shape = ET.SubElement(data, WPS+"wsp")
    ET.SubElement(shape, WPS+"cNvSpPr", txBox=str(int(box)))
    props = ET.SubElement(shape, WPS+"spPr")
    xf = ET.SubElement(props, A+"xfrm")
    ET.SubElement(xf, A+"off", x="0", y="0")
    ET.SubElement(xf, A+"ext", dims)
    fallback = element(ET.SubElement(alt, MC+"Fallback"), "pict")
    old = ET.SubElement(fallback, V+"rect", id=args.name, strokecolor="#222222", strokeweight="1pt")
    legacy_style(old, position="absolute", margin_left=pt(x), margin_top=pt(y), width=pt(width), height=pt(height),
                 z_index=level, mso_position_horizontal_relative="page", mso_position_vertical_relative="page",
                 v_text_anchor="top")
    set_geometry(props, old, "rectangle" if box else args.kind)
    if box:
        ET.SubElement(props, A+"noFill")
        old.set("filled", "f")
    else:
        color(ET.SubElement(props, A+"solidFill"), "4472C4")
        old.set("fillcolor", "#4472c4")
    line = ET.SubElement(props, A+"ln", w=str(POINT))
    color(ET.SubElement(line, A+"solidFill"), "222222")
    if box:
        body = element(ET.SubElement(shape, WPS+"txbx"), "txbxContent")
        for value in (args.text or "").split("\n"):
            para = element(body, "p")
            if value:
                words(para, value)
        old_box = ET.SubElement(old, V+"textbox")
        old_box.append(deepcopy(body))
    body_pr = ET.SubElement(shape, WPS+"bodyPr", rot="0", vert="horz", anchor="t", wrap="square")
    ET.SubElement(body_pr, A+"noAutofit")
    return frame
