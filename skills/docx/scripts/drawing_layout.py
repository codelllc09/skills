"""WordprocessingDrawing placement with matching VML fallbacks for simple shapes."""
import math
from lxml import etree as ET

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
W10 = "{urn:schemas-microsoft-com:office:word}"
WRAPS = {"front": "None", "behind": "None", "square": "Square", "top-bottom": "TopAndBottom",
         "tight": "Tight", "through": "Through"}
POINT = 12700


def wrap_kind(frame):
    if frame.tag == WP+"inline":
        return "inline"
    if frame.find(WP+"wrapNone") is not None:
        return "behind" if frame.get("behindDoc") in ("1", "true") else "front"
    return next((k for k, v in WRAPS.items() if frame.find(WP+"wrap"+v) is not None), None)


def legacy(item, **changes):
    if item.vml is None:
        return
    legacy_style(item.vml, **changes)


def legacy_style(node, **changes):
    style = {}
    for chunk in node.get("style", "").split(";"):
        if chunk.strip():
            if ":" not in chunk:
                raise ValueError("invalid VML style")
            k, v = chunk.split(":", 1)
            style[k.strip()] = v.strip()
    for key, value in changes.items():
        key = key.replace("_", "-")
        if value is None:
            style.pop(key, None)
        else:
            style[key] = str(value)
    node.set("style", ";".join(f"{k}:{v}" for k, v in style.items()))


def contour(item, outline):
    """Wrap paths use a normalized 21600 by 21600 coordinate system, independent of EMUs."""
    if outline:
        points = [tuple(map(int, pair.split(","))) for pair in outline.split()]
        if (len(set(points)) < 3 or len(points) > 512 or
                any(len(p) != 2 or min(p) < 0 or max(p) > 21600 for p in points)):
            raise ValueError("use 3–512 distinct x,y points in the range 0 to 21600")
        return points
    geom = item.props.find(A+"prstGeom")
    preset = geom.get("prst") if geom is not None else None
    if preset not in {"plus", "moon", "ellipse", "rect"}:
        raise ValueError("provide an explicit wrap --outline for this shape")
    adj = geom.find(A+"avLst/"+A+"gd")
    a = float(0.25 if preset == "plus" else 0.5)
    if adj is not None:
        if adj.get("name") != "adj" or not adj.get("fmla", "").startswith("val "):
            raise ValueError("unsupported geometry adjustment")
        a = int(adj.get("fmla")[4:])/100000
    if preset == "plus":
        if not 0 < a < 0.5:
            raise ValueError("degenerate cross, specify --outline")
        inset = min(item.width, item.height)*a
        x, y = inset/item.width, inset/item.height
        path = [(0,y), (x,y), (x,0), (1-x,0), (1-x,y), (1,y), (1,1-y), (1-x,1-y),
                (1-x,1), (x,1), (x,1-y), (0,1-y)]
    elif preset == "moon":
        if not 0 < a <= 0.875:
            raise ValueError("unsupported moon, specify --outline")
        # Two ellipse arcs meet at (1,0) and (1,1); the inner apex is (a,0.5).
        radius = (1+(1-a)**2)/(2*(1-a))
        path = []
        for i in range(25):
            angle = math.pi*i/24
            path.append((1-math.sin(angle), (1+math.cos(angle))/2))
        for i in range(1, 24):
            y = i/24
            path.append((a+radius-math.sqrt(radius**2-(2*y-1)**2), y))
    elif preset == "ellipse":
        path = [((1+math.cos(i*math.pi/16))/2, (1+math.sin(i*math.pi/16))/2) for i in range(32)]
    else:
        path = [(0,0), (1,0), (1,1), (0,1)]
    return [(round(x*21600), round(y*21600)) for x, y in path]


def make_anchor(item):
    frame = item.frame
    if frame.tag == WP+"anchor":
        return
    top = max((int(f.get("relativeHeight", "0")) for f in item.parts.doc.iter(WP+"anchor")), default=0)
    if top >= 4294967295:
        raise ValueError("no free stacking height")
    frame.tag = WP+"anchor"
    frame.attrib.update(dict(simplePos="0", relativeHeight=str(top+1), behindDoc="0", locked="0",
                             layoutInCell="1", allowOverlap="1"))
    frame.insert(0, ET.Element(WP+"simplePos", x="0", y="0"))
    for i, (direction, basis) in enumerate((("H", "column"), ("V", "paragraph")), 1):
        position = ET.Element(WP+"position"+direction, relativeFrom=basis)
        ET.SubElement(position, WP+"posOffset").text = "0"
        frame.insert(i, position)


def set_wrap(item, mode, outline=None):
    frame = item.frame
    if outline is not None and mode not in ("tight", "through"):
        raise ValueError("--outline applies to tight or through wrapping")
    for n in list(frame):
        if n.tag in {WP+"wrap"+s for s in WRAPS.values()}:
            frame.remove(n)
    if item.vml is not None:
        for old in item.vml.findall(W10+"wrap"):
            item.vml.remove(old)
        item.vml.attrib.pop("wrapcoords", None)
    if mode == "inline":
        for prop in ("simplePos", "positionH", "positionV"):
            for n in frame.findall(WP+prop):
                frame.remove(n)
        for prop in ("simplePos", "relativeHeight", "behindDoc", "locked", "layoutInCell", "allowOverlap"):
            frame.attrib.pop(prop, None)
        if any(ET.QName(n).localname in {"sizeRelH", "sizeRelV"} for n in frame):
            raise ValueError("resolve relative drawing size before inlining")
        if frame.get("hidden") in ("true", "1"):
            raise ValueError("cannot inline a hidden object")
        frame.attrib.pop("hidden", None)
        frame.tag = WP+"inline"
        legacy(item, position=None, margin_left=None, margin_top=None, z_index=None,
               mso_position_horizontal=None, mso_position_horizontal_relative=None,
               mso_position_vertical=None, mso_position_vertical_relative=None, mso_wrap_style=None)
        return
    make_anchor(item)
    frame.set("behindDoc", "1" if mode == "behind" else "0")
    wrap = ET.Element(WP+"wrap"+WRAPS[mode])
    item.description.addprevious(wrap)
    if mode in ("square", "tight", "through"):
        wrap.set("wrapText", "bothSides")
    if mode in ("tight", "through"):
        points = contour(item, outline)
        if points[-1] != points[0]:
            points.append(points[0])
        polygon = ET.SubElement(wrap, WP+"wrapPolygon", edited="1")
        for i, (x, y) in enumerate(points):
            ET.SubElement(polygon, WP+("lineTo" if i else "start"), x=str(x), y=str(y))
        if item.vml is not None:
            item.vml.set("wrapcoords", " ".join(f"{x} {y}" for x, y in points))
    if item.vml is not None:
        layer = int(frame.get("relativeHeight"))
        legacy(item, position="absolute", z_index=-(layer or 1) if mode == "behind" else layer)
        if mode not in {"front", "behind"}:
            ET.SubElement(item.vml, W10+"wrap", type="topAndBottom" if mode == "top-bottom" else mode)


def layout(item, args):
    if args.action == "wrap":
        set_wrap(item, args.mode, args.outline)
        return
    if wrap_kind(item.frame) in ("inline", "front", "behind"):
        set_wrap(item, "square")
    frame = item.frame
    frame.set("simplePos", "0")
    for axis, alignment in (("H", args.horizontal), ("V", args.vertical)):
        pos = frame.find(WP+"position"+axis)
        if pos is None:
            raise ValueError("missing anchor position")
        pos.set("relativeFrom", args.relative)
        pos[:] = []
        ET.SubElement(pos, WP+"align").text = alignment
    legacy(item, mso_position_horizontal=args.horizontal, mso_position_vertical=args.vertical,
           mso_position_horizontal_relative=args.relative, mso_position_vertical_relative=args.relative,
           margin_left="0", margin_top="0")
    if item.vml is not None:
        for wrap in item.vml.findall(W10+"wrap"):
            wrap.attrib.update({"anchorx": args.relative, "anchory": args.relative})


def transform(item, op):
    props = item.xfrm
    if props is None:
        raise ValueError("no drawing transform")
    if op in ("left", "right"):
        angle = (int(props.get("rot", 0)) + (1 if op == "right" else -1)*5400000) % 21600000
        props.set("rot", str(angle))
        legacy(item, rotation=f"{angle/60000:g}")
    else:
        key = "flipH" if op == "flip-h" else "flipV"
        props.set(key, "0" if props.get(key) in ("1", "true") else "1")
        flips = " ".join(v for k, v in [("flipH", "x"), ("flipV", "y")] if props.get(k) in ("1", "true"))
        legacy(item, flip=flips or None)


def area(item, basis, horizontal):
    """Resolve simple margin/page presets in the section containing the anchor."""
    from review import W
    if basis not in {"margin", "page"}:
        raise ValueError("aligned offsets require page or margin coordinates")
    node = item.paragraph
    while node is not None:
        s = node if node.tag == W+"sectPr" else node.find(W+"pPr/"+W+"sectPr")
        if s is not None:
            break
        node = node.getnext()
    if node is None or s.find(W+"pgSz") is None:
        raise ValueError("missing page dimensions")
    length = int(s.find(W+"pgSz").get(W+("w" if horizontal else "h"), ""))
    if basis == "margin":
        margins = s.find(W+"pgMar")
        if margins is None or int(margins.get(W+"gutter", "0")) != 0:
            raise ValueError("need explicit margins without a binding gutter")
        edges = ("left", "right") if horizontal else ("top", "bottom")
        length -= sum(abs(int(margins.get(W+key, ""))) for key in edges)
    if length <= 0:
        raise ValueError("invalid page dimensions")
    return length * 635


def offset(item, position, horizontal, size):
    value = position.findtext(WP+"posOffset")
    if value is not None:
        return int(value)
    anchor = position.findtext(WP+"align")
    bounds = ("left", "center", "right") if horizontal else ("top", "center", "bottom")
    if anchor not in bounds:
        raise ValueError("choose a fixed offset or a page or margin preset")
    span = area(item, position.get("relativeFrom"), horizontal)
    return round((span-size)*bounds.index(anchor)/2)


def arrange(items, mode):
    if len(items) < 2 or any(item.frame.tag != WP+"anchor" for item in items):
        raise ValueError("select at least two floating drawings")
    if len({i.paragraph for i in items}) > 1:
        raise ValueError("select objects anchored in the same paragraph")
    if mode in {"forward", "backward", "front", "back"}:
        if len({i.frame.get("behindDoc") for i in items}) > 1:
            raise ValueError("choose drawings in one text layer")
        ordered = sorted(items, key=lambda i: int(i.frame.get("relativeHeight", "")))
        heights = [int(i.frame.get("relativeHeight")) for i in ordered]
        if len(set(heights)) != len(items):
            raise ValueError("ambiguous stacking order")
        current = ordered.index(items[0])
        new = {"front": len(items)-1, "back": 0, "forward": current+1, "backward": current-1}[mode]
        if not 0 <= new < len(items) or new == current:
            raise ValueError("already at requested limit")
        ordered.insert(new, ordered.pop(current))
        for i, height in zip(ordered, heights):
            i.frame.set("relativeHeight", str(height))
            legacy(i, z_index=-height if wrap_kind(i.frame) == "behind" else height)
        return
    horizontal = mode in {"left", "right", "center", "space-h"}
    positions = [i.frame.find(WP+("positionH" if horizontal else "positionV")) for i in items]
    if (any(n is None or len(n) != 1 for n in positions)
            or len({n.get("relativeFrom") for n in positions}) > 1
            or any(i.frame.get("simplePos") in ("true", "1") for i in items)):
        raise ValueError("need offsets in the same reference frame")
    # Positions refer to the unrotated frame. Align the visible rectangle about its center.
    sizes, offsets, shifts = [], [], []
    for item, n in zip(items, positions):
        along, across = (item.width, item.height) if horizontal else (item.height, item.width)
        angle = math.radians(int(item.xfrm.get("rot", "0"))/60000) if item.xfrm is not None else 0
        span = round(along*abs(math.cos(angle))+across*abs(math.sin(angle)))
        shift = (along-span)/2
        sizes.append(span)
        shifts.append(shift)
        offsets.append(offset(item, n, horizontal, along)+shift)
    low = min(offsets)
    high = max(x+w for x,w in zip(offsets, sizes))
    if mode in {"space-h", "space-v"}:
        if len(items) < 3:
            raise ValueError("distribute at least three drawings")
        order = sorted(range(len(items)), key=lambda j: offsets[j])
        if len(set(offsets)) != len(items) or offsets[order[-1]]+sizes[order[-1]] != high:
            raise ValueError("ambiguous outer anchors")
        gap = (high-low-sum(sizes))/(len(items)-1)
        locs = [0]*len(items)
        cursor = low
        for j in order:
            locs[j] = round(cursor)
            cursor += sizes[j]+gap
    else:
        locs = [low if mode in ("top", "left") else high-size if mode in ("right", "bottom")
                else round((low+high-size)/2) for size in sizes]
    for i, n, loc, old, shift in zip(items, positions, locs, offsets, shifts):
        if round(loc-shift) == round(old-shift):
            continue
        loc = round(loc-shift)
        if abs(loc) >= 2**31:
            raise ValueError("offset out of range")
        n[:] = []
        ET.SubElement(n, WP+"posOffset").text = str(loc)
        legacy(i, **{"margin_left" if horizontal else "margin_top": f"{loc/POINT:.9g}pt",
                     "mso_position_horizontal" if horizontal else "mso_position_vertical": None})
