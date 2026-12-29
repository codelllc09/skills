"""Word 2010 run effects. Keep the ordinary text and non-targeted properties editable."""
from lxml import etree as ET

from formatting import W, W14, put, rgb, units

ORDER = ("glow", "shadow", "reflection", "textOutline", "textFill", "scene3d", "props3d", "ligatures",
         "numForm", "numSpacing", "stylisticSets", "cntxtAlts")
RANK = {W14+k: i for i, k in enumerate(ORDER)}
FILL = {W14+k for k in ("noFill", "solidFill", "gradFill")}


def element(key, **attrs):
    return ET.Element(W14+key, {W14+k: str(v) for k, v in attrs.items()})


def effect(props, key, *, replace=False):
    tag = W14+key
    existing = props.findall(tag)
    if len(existing) > 1:
        raise ValueError("ambiguous text property "+key)
    if existing:
        node = existing[0]
        if replace:
            node.clear()
        return node
    node = element(key)
    offset = next((i for i, n in enumerate(props) if RANK.get(n.tag, -1) > RANK[tag]), len(props))
    props.insert(offset, node)
    return node


def outline(props, args):
    color = args.outline_color
    line = effect(props, "textOutline")
    if color == "none":
        if args.outline_pt is not None or args.outline_dash:
            raise ValueError("cannot style an invisible outline")
        line.clear()
        line.append(element("noFill"))
        return
    if args.outline_pt is not None:
        line.set(W14+"w", str(units(args.outline_pt, 12700, 1584, True)))
    elif line.get(W14+"w", "0") == "0":
        line.set(W14+"w", "9525")
    fills = [n for n in line if n.tag in FILL]
    if len(fills) > 1:
        raise ValueError("ambiguous text outline fill")
    if color is not None or not fills or fills[0].tag == W14+"noFill":
        for n in fills:
            line.remove(n)
        fill = element("solidFill")
        fill.append(element("srgbClr", val=rgb(color) if color is not None else "000000"))
        line.insert(0, fill)
    if args.outline_dash:
        for n in line.findall(W14+"prstDash"):
            line.remove(n)
        dot = args.outline_dash == "round-dot"
        line.set(W14+"cap", "rnd" if dot else "flat")
        line.insert(1, element("prstDash", val="sysDot" if dot else args.outline_dash))


def apply(props, args):
    if args.clear:
        for item in list(props):
            if item.tag in RANK:
                props.remove(item)
    if args.color is not None:
        for old in props.findall(W14+"textFill"):
            props.remove(old)
    if args.ligatures:
        effect(props, "ligatures").set(W14+"val", args.ligatures)
    if args.outline_color is not None or args.outline_pt is not None or args.outline_dash:
        outline(props, args)
    if args.gradient:
        start, end, angle = args.gradient
        degrees = units(angle, 60000, 360)
        if degrees >= 21600000:
            raise ValueError("gradient angle must be below 360 degrees")
        fill = effect(props, "textFill", replace=True)
        gradient, stops = element("gradFill"), element("gsLst")
        fill.append(gradient)
        gradient.append(stops)
        for position, value in [(0, start), (100000, end)]:
            stop = element("gs", pos=position)
            stop.append(element("srgbClr", val=rgb(value)))
            stops.append(stop)
        gradient.append(element("lin", ang=degrees, scaled="0"))
        if props.find(W+"color") is None:
            put(props, "color", val=rgb(start))
    if args.reflection_gap is not None and args.reflection in (None, "none"):
        raise ValueError("choose a visible reflection with --reflection-gap")
    if args.reflection:
        node = effect(props, "reflection", replace=True)
        if args.reflection == "none":
            props.remove(node)
        else:
            end = {"tight": 27500, "half": 55000, "full": 90000}[args.reflection]
            node.attrib.update(element("reflection", blurRad=6350, stA=52000, stPos=0, endA=300, endPos=end,
                                       dist=12700*(args.reflection_gap or 0), dir=5400000, fadeDir=5400000,
                                       sx=100000, sy=-100000, kx=0, ky=0, algn="bl").attrib)
