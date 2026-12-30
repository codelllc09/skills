"""Review crossings in cached DrawingML geometry. Never reroute or move objects."""
from itertools import pairwise

from format_checks import A, P, connector_info, unsigned


def box(xf):
    off, ext = xf.find(A+"off"), xf.find(A+"ext")
    if off is None or ext is None:
        return None
    try:
        values = tuple(int(v) for v in (off.attrib["x"], off.attrib["y"], ext.attrib["cx"], ext.attrib["cy"]))
    except (KeyError, ValueError):
        return None
    if min(values[2:]) >= 0 and max(map(abs, values)) < 2**63:
        return values


def path(shape, route, xf, bounds):
    """ECMA-376 Part 1 preset geometry, then local flips and clockwise rotation."""
    try:
        turns, remainder = divmod(int(xf.get("rot", "0")), 5400000)
        if remainder:
            return
        guides = {}
        for gd in shape.findall(P+"spPr/"+A+"prstGeom/"+A+"avLst/"+A+"gd"):
            name = gd.get("name")
            op, value = gd.get("fmla", "").split()
            if op != "val" or name not in ("adj1", "adj2", "adj3") or name in guides:
                return
            guides[name] = int(value) / 100000
    except (ValueError, OverflowError):
        return
    a, b, c = (guides.get(key, .5) for key in ("adj1", "adj2", "adj3"))
    bends = {
        "straight": (),
        "bentConnector2": ((1, 0),),
        "bentConnector3": ((a, 0), (a, 1)),
        "bentConnector4": ((a, 0), (a, b), (1, b)),
        "bentConnector5": ((a, 0), (a, b), (c, b), (c, 1)),
    }
    if route not in bends:
        return
    x, y, w, h = bounds
    for u, v in ((0, 0), *bends[route], (1, 1)):
        dx = (.5-u if xf.get("flipH") in ("1", "true") else u-.5) * w
        dy = (.5-v if xf.get("flipV") in ("1", "true") else v-.5) * h
        for _ in range(turns % 4):
            dx, dy = -dy, dx
        yield x+w/2+dx, y+h/2+dy


def crosses(p, q, rect):
    """Clip a segment to the open rectangle. A tangent or border alone is safe."""
    low, high = 0, 1
    for start, end, (left, right) in zip(p, q, rect):
        if start == end:
            if not left < start < right:
                return False
        else:
            a, b = (left-start)/(end-start), (right-start)/(end-start)
            low, high = max(low, min(a, b)), min(high, max(a, b))
    return p != q and low < high


def target(shape, xf, bounds):
    if xf.get("rot", "0") != "0" or shape.find(P+"nvSpPr/"+P+"nvPr/"+P+"ph") is not None:
        return
    geom = shape.find(P+"spPr/"+A+"prstGeom")
    if geom is None or geom.get("prst") not in ("rect", "roundRect", "diamond"):
        return
    body = shape.find(P+"txBody")
    if body is None or not any((t.text or "").strip() for t in body.iter(A+"t")):
        return
    x, y, w, h = bounds
    if not w or not h:
        return
    # Test an inscribed box, not a diamond's empty corners or a label's margins.
    inset = {"rect": 0, "roundRect": .15, "diamond": .25}[geom.get("prst")]
    if shape.find(P+"spPr/"+A+"noFill") is not None:
        inset = .25
    return ((x+w*inset, x+w*(1-inset)), (y+h*inset, y+h*(1-inset)))


def crossings(tree, canvas=None):
    """Only compare visible siblings in their own coordinate space."""
    boxes, lines = {}, []
    for obj in tree.iterchildren(P+"sp", P+"cxnSp", P+"grpSp"):
        meta = obj.find("./*/"+P+"cNvPr")
        if meta is None or meta.get("hidden") in ("1", "true"):
            continue
        if obj.tag == P+"grpSp":
            yield from crossings(obj)
            continue
        sid = unsigned(meta.get("id"))
        xf = obj.find(P+"spPr/"+A+"xfrm")
        if sid is None or xf is None or not (bounds := box(xf)):
            continue
        if obj.tag == P+"sp":
            if region := target(obj, xf, bounds):
                boxes[sid] = region
            continue
        if obj.find(P+"spPr/"+A+"ln/"+A+"noFill") is not None:
            continue
        info = connector_info(obj)
        points = list(path(obj, info["route"], xf, bounds))
        # Only a top-level path has slide coordinates. Match the 0.01 in review tolerance.
        if canvas and any(value < -9144 or value > limit+9144
                          for point in points[1:-1] for value, limit in zip(point, canvas)):
            yield ["outside", sid]
        if points and info["start"] and info["end"]:
            lines.append((sid, info["start"]["shape"], info["end"]["shape"], points))

    for sid, start, end, points in lines:
        for other, region in boxes.items():
            if other in (start, end):
                continue
            if all(lo <= v <= hi for p in points for v, (lo, hi) in zip(p, region)):
                continue  # A surrounding panel is not an obstacle.
            if any(crosses(p, q, region) for p, q in pairwise(points)):
                yield ["connector crosses text box", sid, other]
