"""Draw native shapes and bound connectors or reposition independent labels on one slide."""
import argparse
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET
from format_checks import A, P, slide_issues, unsigned
from line_checks import box
from package_io import TYPES, save
from presentation_types import MAIN, template_types
from spot import Parts

EMU = 914400
SHAPES = ("rect", "roundRect", "diamond")


def scaled(value, unit, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"expected a number between {low} and {high}")
    return round(value * unit)


def paint(parent, color):
    if color == "":
        ET.SubElement(parent, A+"noFill")
    elif isinstance(color, str) and re.fullmatch("#?[0-9a-fA-F]{6}", color):
        ET.SubElement(ET.SubElement(parent, A+"solidFill"), A+"srgbClr", val=color[-6:].upper())
    else:
        raise ValueError("expected RRGGBB")


def shape(tree, kind, sid, name):
    obj = ET.Element(P+kind)
    tail = tree.find(P+"extLst")
    if tail is None:
        tree.append(obj)
    else:
        tail.addprevious(obj)
    suffix = "SpPr" if kind == "sp" else "CxnSpPr"
    nv = ET.SubElement(obj, P+"nv"+suffix)
    ET.SubElement(nv, P+"cNvPr", id=str(sid), name=name)
    props = ET.SubElement(nv, P+"cNv"+suffix)
    ET.SubElement(nv, P+"nvPr")
    return obj, props


def geometry(obj, box, preset, stroke, style, **transform):
    x, y, w, h = box
    props = ET.SubElement(obj, P+"spPr")
    xf = ET.SubElement(props, A+"xfrm", **transform)
    ET.SubElement(xf, A+"off", x=str(x), y=str(y))
    ET.SubElement(xf, A+"ext", cx=str(w), cy=str(h))
    ET.SubElement(ET.SubElement(props, A+"prstGeom", prst=preset), A+"avLst")
    if "fill" in style:
        paint(props, style["fill"])
    width = scaled(style.get("width", 1.1), 12700, 0.01, 1584)
    line = ET.SubElement(props, A+"ln", w=str(width))
    paint(line, stroke)
    if style.get("dash"):
        ET.SubElement(line, A+"prstDash", val="dash")
    return line


def label(obj, text, size, style):
    body = ET.SubElement(obj, P+"txBody")
    opts = ET.SubElement(body, A+"bodyPr", anchor="ctr", lIns="0", rIns="0", tIns="0", bIns="0")
    ET.SubElement(opts, A+"noAutofit")
    ET.SubElement(body, A+"lstStyle")
    align = {"left": "l", "center": "ctr", "right": "r"}.get(style.get("align", "center"))
    if not align:
        raise ValueError("expected left, center or right")
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        para = ET.SubElement(body, A+"p")
        ET.SubElement(ET.SubElement(para, A+"pPr", algn=align), A+"buNone")
        run = ET.SubElement(para, A+"r")
        prop = ET.SubElement(run, A+"rPr", lang="zh-CN", sz=str(size), b="1" if style.get("bold") else "0")
        paint(prop, style.get("ink", "1E1E1E"))
        ET.SubElement(prop, A+"latin", typeface=style.get("latin", "Times New Roman"))
        ET.SubElement(prop, A+"ea", typeface=style.get("ea", "SimSun"))
        ET.SubElement(run, A+"t").text = line


def add_node(tree, sid, row, style, nodes, canvas):
    key, text, kind, x, y, w, h, fill, stroke, pt = row
    if not isinstance(key, str) or not key.strip() or key in nodes:
        raise ValueError("expected a unique nonempty node ID")
    if kind not in (*SHAPES, "text") or not isinstance(text, str):
        raise ValueError("expected text and rect, roundRect, diamond or text")
    box = tuple(scaled(v, EMU, 0, 56) for v in (x, y, w, h))
    x, y, w, h = box
    if min(w, h) <= 0 or x+w > canvas[0]+1 or y+h > canvas[1]+1:
        raise ValueError("expected a positive box inside the slide")
    size = scaled(pt, 100, 1, 4000)
    obj, nv = shape(tree, "sp", sid, key)
    if kind == "text":
        nv.set("txBox", "1")
    geometry(obj, box, "rect" if kind == "text" else kind, stroke, dict(style, fill=fill))
    if text or kind == "text":
        label(obj, text, size, style)
    nodes[key] = sid, box


def endpoint(nodes, key, site):
    if type(key) not in (str, int) or key not in nodes:
        raise ValueError(f"unknown or unsupported node {key!r}")
    if isinstance(site, str) and re.fullmatch("[0-3]", site):
        site = int(site)
    if type(site) is not int or site not in range(4):
        raise ValueError("expected site 0, 1, 2 or 3")
    sid, (x, y, w, h) = nodes[key]
    point = ((x+w//2, y), (x, y+h//2), (x+w//2, y+h), (x+w, y+h//2))[site]
    return sid, site, point


def add_edge(tree, sid, row, style, nodes):
    src, i, dst, j, route, arrow = row
    a, i, (x, y) = endpoint(nodes, src, i)
    b, j, (u, v) = endpoint(nodes, dst, j)
    if a == b or (x, y) == (u, v):
        raise ValueError("expected distinct nodes and endpoints")
    if route not in ("straight", "elbow") or not isinstance(arrow, bool):
        raise ValueError("expected straight or elbow and a boolean arrow")
    obj, nv = shape(tree, "cxnSp", sid, f"Connector {sid}")
    ET.SubElement(nv, A+"stCxn", id=str(a), idx=str(i))
    ET.SubElement(nv, A+"endCxn", id=str(b), idx=str(j))
    dx, dy = u-x, v-y
    transform = {}
    preset = "line"
    if route == "elbow":
        preset = "bentConnector3" if i % 2 == j % 2 else "bentConnector2"
        if i % 2 == 0:
            # The preset starts horizontally. Rotate about the midpoint to start vertically.
            dx, dy = dy, -dx
            transform["rot"] = "5400000"
    if dx < 0:
        transform["flipH"] = "1"
    if dy < 0:
        transform["flipV"] = "1"
    box = ((x+u-abs(dx))//2, (y+v-abs(dy))//2, abs(dx), abs(dy))
    line = geometry(obj, box, preset, style.get("color", "424242"), style, **transform)
    if arrow:
        ET.SubElement(line, A+"tailEnd", type="triangle")


def unrotated(xf):
    return (int(xf.get("rot", "0")) == 0 and
            all(xf.get(k, "0") in ("0", "false") for k in ("flipH", "flipV")))


def existing(tree):
    """Only bind to slide-space shapes whose four connection sites are known."""
    root = tree.find(P+"grpSpPr/"+A+"xfrm")
    if root is not None:
        def attrs(tag):
            item = root.find(A+tag)
            return item.attrib if item is not None else {}
        if not unrotated(root) or attrs("off") != attrs("chOff") or attrs("ext") != attrs("chExt"):
            raise ValueError("transformed slide coordinates")
    for shape in tree.findall(P+"sp"):
        geom = shape.find(P+"spPr/"+A+"prstGeom")
        xf = shape.find(P+"spPr/"+A+"xfrm")
        if geom is None or geom.get("prst") not in SHAPES or xf is None or not unrotated(xf):
            continue
        meta = shape.find(P+"nvSpPr/"+P+"cNvPr")
        bounds = box(xf)
        if meta is not None and bounds and min(bounds[2:]) > 0:
            yield unsigned(meta.get("id")), (shape, bounds)


def move_labels(page, shapes, rows, canvas):
    # Moving a node would leave the cached connector path behind.
    bound = {unsigned(t.get("id")) for t in page.iter(A+"stCxn", A+"endCxn")}
    moved = []
    for index, row in enumerate(rows, 1):
        try:
            if not isinstance(row, list) or len(row) != 3:
                raise ValueError("expected [shape ID, x, y]")
            sid, x, y = row
            if type(sid) is not int or sid not in shapes or sid in bound or sid in moved:
                raise ValueError("expected a unique independent top-level shape ID")
            shape, (_, _, w, h) = shapes[sid]
            if (shape.find(".//"+P+"ph") is not None or shape.find(P+"txBody") is None
                    or any(lock.get("noMove") in ("1", "true") for lock in shape.iter(A+"spLocks"))):
                raise ValueError("expected movable, non-placeholder text")
            x, y = scaled(x, EMU, 0, 56), scaled(y, EMU, 0, 56)
            if x+w > canvas[0]+1 or y+h > canvas[1]+1:
                raise ValueError("expected a box inside the slide")
            shape.find(P+"spPr/"+A+"xfrm/"+A+"off").attrib.update({"x": str(x), "y": str(y)})
            shapes[sid] = shape, (x, y, w, h)
            moved.append(sid)
        except ValueError as exc:
            raise ValueError(f"moves row {index}: {exc}") from None
    return moved


def split(row, length, keys):
    if not isinstance(row, list) or len(row) not in (length, length+1):
        raise ValueError(f"expected {length} fields and optional style")
    style = row[length] if len(row) > length else {}
    if not isinstance(style, dict) or style.keys() - keys:
        raise ValueError("unknown style option")
    for name, value in style.items():
        if name in ("dash", "bold"):
            if not isinstance(value, bool):
                raise ValueError(f"expected boolean {name}")
        elif name != "width" and (not isinstance(value, str) or not value.strip()):
            raise ValueError(f"expected nonempty {name}")
    return row[:length], style


def arrange(spec, shapes, canvas, directory):
    """Resolve selected IDs on this slide. Send only geometry to the layout engine."""
    import subprocess

    if directory is None or not (directory/"node_modules/yoga-layout/package.json").is_file():
        raise ValueError("layouts require --layout-dir pointing to a prepared npm ci directory")
    new = {row[0]: row for row in spec.get("nodes", []) if isinstance(row, list)
           and len(row) in (10, 11) and isinstance(row[0], str) and row[3:5] == [None, None]}
    groups = []
    for index, group in enumerate(spec["layouts"], 1):
        if not isinstance(group, dict) or not isinstance(group.get("items"), list):
            raise ValueError(f"layouts row {index}: expected an items array")
        items = []
        for key in group["items"]:
            if type(key) is int and key in shapes:
                w, h = shapes[key][1][2:]
                items.append([key, w/EMU, h/EMU])
            elif isinstance(key, str) and key in new:
                items.append([key, *new[key][5:7]])
            else:
                raise ValueError(f"layouts row {index}: expected existing shape ID or new node with null x, y")
        groups.append(dict(group, items=items))
    data = dict(groups=groups, canvas=[n/EMU for n in canvas])
    worker = Path(__file__).resolve().with_name("layout.mjs")
    try:
        result = subprocess.run(["node", worker], cwd=directory, input=json.dumps(data, allow_nan=False),
                                capture_output=True, encoding="utf-8", timeout=30)
    except subprocess.TimeoutExpired:
        raise ValueError("layout timed out") from None
    if result.returncode:
        raise ValueError(result.stderr.strip() or "layout failed")
    for box in json.loads(result.stdout):
        key, x, y = box["id"], box["x"], box["y"]
        if isinstance(key, str):
            new[key][3:5] = [x, y]
        else:
            spec.setdefault("moves", []).append([key, x, y])


def draw(page, canvas, spec, directory=None):
    if (not isinstance(spec, dict) or spec.keys() - {"nodes", "edges", "moves", "layouts"}
            or not all(isinstance(rows, list) for rows in spec.values()) or not any(spec.values())):
        raise ValueError("expected nodes, edges, moves or layouts arrays with at least one object")
    tree = page.find(P+"cSld/"+P+"spTree")
    if page.tag != P+"sld" or tree is None:
        raise ValueError("expected a slide with a shape tree")
    if problem := next(slide_issues(page), None):
        raise ValueError(f"invalid source slide: {problem}")
    used = {unsigned(item.get("id")) for item in page.iter(P+"cNvPr")}
    ids = (i for i in range(1, 2**31) if i not in used)
    shapes = dict(existing(tree))
    result = dict(nodes={}, edges=[])
    if spec.get("layouts"):
        arrange(spec, shapes, canvas, directory)
    if spec.get("moves"):
        result["moved"] = move_labels(page, shapes, spec["moves"], canvas)
    nodes = {sid: (sid, bounds) for sid, (_, bounds) in shapes.items()}
    for key in ("nodes", "edges"):
        for index, row in enumerate(spec.get(key, []), 1):
            sid = next(ids)
            try:
                if key == "nodes":
                    fields, style = split(row, 10, {"width", "dash", "ink", "bold", "latin", "ea", "align"})
                    add_node(tree, sid, fields, style, nodes, canvas)
                    result["nodes"][fields[0]] = sid
                else:
                    fields, style = split(row, 6, {"width", "dash", "color"})
                    add_edge(tree, sid, fields, style, nodes)
                    result["edges"].append(sid)
            except ValueError as exc:
                raise ValueError(f"{key} row {index}: {exc}") from None
    return result


def unique(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate JSON key")
    return fields


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("source", type=Path)
    parser.add_argument("spec", type=Path, help="JSON with nodes, edges, moves or layouts")
    parser.add_argument("--slide", required=True, type=int)
    parser.add_argument("--layout-dir", type=Path, help="trusted npm ci directory for layouts only")
    parser.add_argument("-o", "--output", required=True, type=Path)
    args = parser.parse_args()
    spec = json.loads(args.spec.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    if args.output.suffix.lower() != ".pptx" or args.source.suffix.lower() not in (".pptx", ".potx"):
        raise ValueError("expected PPTX or POTX input and PPTX output")
    with ZipFile(args.source) as package:
        parts = Parts(package)
        if args.source.suffix.lower() == ".potx":
            parts.changes[TYPES] = template_types(package)
        path = parts.slide_path(args.slide)
        size = parts.read(MAIN).find(P+"sldSz")
        if size is None:
            raise ValueError("missing slide size")
        page = parts.read(path)
        result = draw(page, (int(size.attrib["cx"]), int(size.attrib["cy"])), spec, args.layout_dir)
        parts.changes[path] = page
        save(package, args.output, parts.changes)
        print(json.dumps(dict(slide=args.slide, **result), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, KeyError, OSError, ValueError, ET.XMLSyntaxError) as exc:
        raise SystemExit(str(exc)) from None
