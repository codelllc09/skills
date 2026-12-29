"""Format selected DrawingML objects, keeping their text, frame and source media."""
import math
from lxml import etree as ET

from drawing_layout import A, POINT, legacy, legacy_style
from formatting import W, rgb, units

WPS = "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}"
V = "{urn:schemas-microsoft-com:vml}"
GFX = "{urn:schemas-microsoft-com:office:office}gfxdata"
DIRECTIONS = {"horizontal": "horz", "down": "vert", "up": "vert270", "east-asian": "eaVert"}
POSITIONS = {"top": "t", "middle": "ctr", "bottom": "b"}
GEOMETRY = {"rectangle": "rect", "oval": "ellipse", "bolt": "lightningBolt", "callout": "borderCallout1",
            "arrow": "rightArrow", "star8": "star8", "burst": "irregularSeal1"}
FILLS = "noFill solidFill gradFill blipFill pattFill grpFill".split()
ORDER = {
    "spPr": "xfrm prstGeom custGeom "+" ".join(FILLS)+" ln effectLst effectDag scene3d sp3d extLst",
    "ln": " ".join(FILLS)+" prstDash custDash round bevel miter headEnd tailEnd extLst",
    "effectLst": "blur fillOverlay glow innerShdw outerShdw prstShdw reflection softEdge",
    "sp3d": "bevelT bevelB extrusionClr contourClr extLst",
}


def put(parent, tag, reset=False, **attrs):
    order = ORDER[ET.QName(parent).localname].split()
    found = parent.findall(A+tag)
    if len(found) > 1:
        raise ValueError("ambiguous drawing property "+tag)
    if found:
        node = found[0]
        if reset:
            node.clear()
    else:
        node = ET.Element(A+tag)
        later = {A+k for k in order[order.index(tag)+1:]}
        index = next((i for i, n in enumerate(parent) if n.tag in later), len(parent))
        parent.insert(index, node)
    node.attrib.update({k: str(v) for k, v in attrs.items()})
    return node


def color(node, value):
    if value in {"accent"+str(i) for i in range(1, 7)}:
        return ET.SubElement(node, A+"schemeClr", val=value)
    return ET.SubElement(node, A+"srgbClr", val=rgb(value))


def paint(node, value):
    if node.find(A+"blipFill") is not None:
        raise ValueError("keep the picture fill or choose a plain shape")
    for k in FILLS:
        for child in node.findall(A+k):
            node.remove(child)
    if value == "none":
        put(node, "noFill")
    else:
        color(put(node, "solidFill"), value)


def paint_legacy(node, value, fill):
    if node is None:
        return
    on, name = ("filled", "fillcolor") if fill else ("stroked", "strokecolor")
    node.set(on, "f" if value == "none" else "t")
    if value != "none":
        node.set(name, "#"+rgb(value))
    child = node.find(V+("fill" if fill else "stroke"))
    if child is not None:
        for k in ("color", "color2", "on"):
            child.attrib.pop(k, None)
        if fill:
            child.set("type", "solid")


def set_geometry(props, fallback, kind):
    if props.find(A+"custGeom") is not None:
        raise ValueError("cannot replace a freeform path with a preset")
    preset = put(props, "prstGeom", reset=True, prst=GEOMETRY[kind])
    ET.SubElement(preset, A+"avLst")
    if fallback is None:
        return
    if any(n.tag in (V+"path", V+"formulas", V+"handles") for n in fallback):
        raise ValueError("custom fallback geometry requires manual review")
    for key in ("type", "path", "coordsize", "coordorigin", "adj", GFX):
        fallback.attrib.pop(key, None)
    if kind in ("rectangle", "oval"):
        fallback.tag = V+("oval" if kind == "oval" else "rect")
        return
    fallback.tag = V+"shape"
    fallback.set("coordsize", "21600,21600")
    if kind in ("star8", "burst"):
        count = 16 if kind == "star8" else 24
        points = []
        for i in range(count):
            r = 10800 if i % 2 == 0 else 5800 if kind == "star8" else 4800+700*(i % 5)
            a = 2*math.pi*i/count
            points.extend([round(10800+r*math.sin(a)), round(10800-r*math.cos(a))])
        path = "m"+",".join(map(str, points[:2]))+"l"+",".join(map(str, points[2:]))+"xe"
    else:
        path = {"arrow": "m0,5400l10800,5400,10800,0,21600,10800,10800,21600,10800,16200,0,16200xe",
                "bolt": "m8500,0l17500,0,12300,8200,20200,8200,5100,21600,9200,12600,1700,12600xe",
                "callout": "m0,0l21600,0,21600,21600,0,21600xm0,4700l-4500,16000nfe"}[kind]
    fallback.set("path", path)


def textbox(item, args):
    shape = item.shape
    if shape is None or shape.find(WPS+"txbx/"+W+"txbxContent") is None:
        raise ValueError("select a text box with editable text")
    body = shape.find(WPS+"bodyPr")
    if body is None:
        raise ValueError("missing shape text properties")
    if args.text_position:
        body.set("anchor", POSITIONS[args.text_position])
        legacy(item, v_text_anchor=args.text_position)
    if args.text_direction:
        body.set("vert", DIRECTIONS[args.text_direction])
        if item.vml is not None:
            fallback = item.vml.find(V+"textbox")
            if fallback is None:
                raise ValueError("missing fallback text box")
            flow = {"horizontal": None, "east-asian": "vertical-ideographic", "down": "vertical",
                    "up": "vertical"}[args.text_direction]
            legacy_style(fallback, layout_flow=flow, mso_layout_flow_alt="bottom-to-top"
                         if args.text_direction == "up" else None)


def options(cmd):
    import drawing_effects
    drawing_effects.options(cmd)
    cmd.add_argument("--text-position", choices=POSITIONS)
    cmd.add_argument("--text-direction", choices=DIRECTIONS)
    cmd.add_argument("--geometry", choices=GEOMETRY)
    cmd.add_argument("--fill", help="RGB or none")
    cmd.add_argument("--outline", help="RGB or none")
    cmd.add_argument("--outline-pt")


def apply(item, args):
    import drawing_effects
    effects = any(getattr(args, k) is not None for k in drawing_effects.KEYS)
    if not (effects or any((args.geometry, args.text_position, args.text_direction, args.fill, args.outline, args.outline_pt))):
        raise ValueError("choose at least one drawing property")
    if item.pic is not None:
        item.picture()
    if args.geometry:
        if item.shape is None or item.shape.find(WPS+"txbx") is not None:
            raise ValueError("select a simple shape without a text box")
        set_geometry(item.props, item.vml, args.geometry)
    if args.text_position or args.text_direction:
        textbox(item, args)
    if args.fill:
        if item.shape is None:
            raise ValueError("fill requires a shape")
        paint(item.props, args.fill)
        paint_legacy(item.vml, args.fill, True)
    if args.outline or args.outline_pt:
        line = put(item.props, "ln")
        if args.outline_pt:
            if args.outline == "none" or (not args.outline and line.find(A+"noFill") is not None):
                raise ValueError("choose a visible outline")
            width = units(args.outline_pt, POINT, 1584, True)
            line.set("w", str(width))
            if item.vml is not None:
                item.vml.set("strokeweight", str(width/POINT)+"pt")
        if args.outline:
            if line.get("w", "0") == "0" and args.outline != "none":
                line.set("w", "9525")
            paint(line, args.outline)
            paint_legacy(item.vml, args.outline, False)
        elif not any(line.find(A+k) is not None for k in FILLS):
            paint(line, "000000")
    if effects:
        drawing_effects.apply(item, args)
    if item.vml is not None:
        item.vml.attrib.pop(GFX, None)
