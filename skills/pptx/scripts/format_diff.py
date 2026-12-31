"""Compare DrawingML declarations without copying text or links into reports."""
from format_checks import A, C, MC, P, bullet_size, unsigned
from font_usage import properties
from package_io import RID

FILLS = tuple(A+k for k in ("noFill", "solidFill", "gradFill", "pattFill", "blipFill", "grpFill"))
SHAPES = tuple(P+k for k in ("sp", "pic", "cxnSp", "grpSp", "graphicFrame"))


class AmbiguousShapeID(ValueError):
    """Object-level comparisons must stop if a shape key could be overwritten."""


def signature(node):
    # Picture bytes and links are checked separately, regardless of relationship IDs.
    return (node.tag, tuple(sorted((k, v) for k, v in node.items() if not k.startswith(RID))),
            tuple(signature(c) for c in node if isinstance(c.tag, str)))


def paint(parent, key):
    if parent is None:
        return {}
    fill = next(parent.iterchildren(*FILLS), None)
    if fill is None:
        return {}
    if fill.tag == A+"solidFill" and len(fill) == 1:
        color = fill[0]
        if not len(color) and color.tag == A+"srgbClr":
            return {key: color.get("val", "").upper()}
        if not len(color) and color.tag == A+"schemeClr":
            return {key: "theme:"+color.get("val", "")}
    return {key: signature(fill)}


def text_style(nodes):
    result = {}
    for props in nodes:
        if props is None:
            continue
        if "size" not in result and props.get("sz") is not None:
            result["size"] = int(props.get("sz")) / 100
        if "lang" not in result and props.get("lang"):
            result["lang"] = props.get("lang").lower()
        for attr, key in (("b", "bold"), ("i", "italic"), ("u", "underline"), ("strike", "strike")):
            value = props.get(attr)
            if key not in result and value is not None:
                result[key] = value in ("1", "true", "on") if attr in ("b", "i") else value
        for tag in ("latin", "ea", "cs", "sym"):
            node = props.find(A+tag)
            if tag not in result and node is not None and node.get("typeface"):
                result[tag] = node.get("typeface")
        if "color" not in result:
            result.update(paint(props, "color"))
    return result


def paragraph_fields(para, defaults=(), links=None):
    # Track changes in each property separately. A split/merge of otherwise equal
    # runs is immaterial. Moving a style boundary between two words is not.
    spans, previous, pos, text = {}, {}, 0, []
    for run in para.iterchildren(A+"r", A+"fld", A+"br"):
        value = "\n" if run.tag == A+"br" else run.findtext(A+"t", "")
        if not value:
            continue
        style = text_style(properties(para, run, defaults))
        if links is not None:
            link = run.find(A+"rPr/"+A+"hlinkClick")
            if link is not None:
                style["link"] = links.get(link.get(RID+"id"))
        for key in previous.keys() | style.keys():
            if previous.get(key) != style.get(key):
                spans.setdefault(key, []).append((pos, style.get(key)))
        previous = style
        pos += len(value)
        text.append(value)
    spans["text"] = [(0, "".join(text))]
    props = para.find(A+"pPr")
    if props is not None:
        if props.get("rtl") is not None:
            spans["rtl"] = [(0, props.get("rtl") in ("1", "true", "on"))]
        if props.get("algn"):
            spans["alignment"] = [(0, props.get("algn"))]
        for node in props.iterchildren(A+"buChar", A+"buAutoNum", A+"buNone", A+"buFont",
                                      A+"buSzTx", A+"buSzPts", A+"buSzPct"):
            if node.tag == A+"buSzPct":
                value = bullet_size(node.get("val"))
                spans["bullet_percent"] = [(0, value/1000 if value is not None else signature(node))]
            else:
                field = {A+"buFont": "bullet_font", A+"buSzPts": "bullet_points",
                         A+"buSzTx": "bullet_text_size"}.get(node.tag, "bullet")
                spans[field] = [(0, signature(node))]
    return spans


def hidden(shape):
    meta = shape.find("./*/"+P+"cNvPr")
    return meta is not None and meta.get("hidden") in ("1", "true", "on")


def drawing_fields(props):
    fields = paint(props, "fill")
    line = props.find(A+"ln") if props is not None else None
    fields.update(paint(line, "line"))
    if line is not None and line.get("w") is not None:
        fields["line_width"] = int(line.get("w")) / 12700
    return {k: [(0, v)] for k, v in fields.items()}


def frame_fields(xf, shared):
    # Slide objects already include xywh. Shared shapes and the child coordinate
    # system of a group do not. Normalize equivalent units before comparing.
    for tag, attrs, fields in (("off", ("x", "y"), ("x", "y")),
                               ("ext", ("cx", "cy"), ("width", "height")),
                               ("chOff", ("x", "y"), ("child_x", "child_y")),
                               ("chExt", ("cx", "cy"), ("child_width", "child_height"))):
        if not shared and tag in ("off", "ext"):
            continue
        point = xf.find(A+tag)
        if point is None:
            continue
        for attr, field in zip(attrs, fields):
            if attr in point.attrib:
                value = point.get(attr)
                try:
                    if value[-2:].isalpha():
                        from pptx.oxml.simpletypes import ST_Coordinate
                        emu = ST_Coordinate.from_xml(value)
                    else:
                        emu = int(value)
                    yield field, round(emu / 914400, 6)
                except (KeyError, ValueError, OverflowError):
                    raise ValueError("invalid drawing coordinate") from None


def geometry_fields(shape, props, shared):
    """Bounds do not encode orientation, line bends or the outline of a shape."""
    xf = shape.find(P+"xfrm") if shape.tag == P+"graphicFrame" else None
    if props is not None:
        xf = props.find(A+"xfrm")
        preset = props.find(A+"prstGeom")
        if preset is not None:
            name = preset.get("prst")
            # Default rectangles and the two straight connector names are
            # interchangeable on resave. Connector types are compared separately.
            if shape.tag != P+"cxnSp" and name != "rect":
                yield "preset", name
            guides = preset.find(A+"avLst")
            if guides is not None and len(guides):
                yield "adjustments", signature(guides)
        custom = props.find(A+"custGeom")
        if custom is not None:
            yield "custom_geometry", signature(custom)
    if xf is not None:
        if shared or shape.tag == P+"grpSp":
            yield from frame_fields(xf, shared)
        try:
            angle = int(xf.get("rot", "0")) % 21600000
        except ValueError:
            raise ValueError("invalid shape rotation") from None
        if angle:
            yield "rotation", angle / 60000
        for flag in ("flipH", "flipV"):
            if xf.get(flag) in ("1", "true", "on"):
                yield flag, True


def body_fields(shape, inherited=(), links=None):
    """Yield local cell fills and paragraph properties in document order."""
    bodies = [((), shape.find(P+"txBody"))]
    for r, row in enumerate(shape.findall(A+"graphic/"+A+"graphicData/"+A+"tbl/"+A+"tr"), 1):
        for c, cell in enumerate(row.findall(A+"tc"), 1):
            fill = paint(cell.find(A+"tcPr"), "fill")
            yield (r, c), 0, {k: [(0, v)] for k, v in fill.items()}
            bodies.append(((r, c), cell.find(A+"txBody")))
    for cell, body in bodies:
        if body is not None:
            for n, para in enumerate(body.findall(A+"p"), 1):
                yield cell, n, paragraph_fields(para, inherited, links)


def collect(root, layer="slide", *, defaults=None, links=None):
    """Index fields by layer, object, optional table cell and paragraph."""
    result = {}
    shared = layer in ("layout", "master")
    tree = root.find(P+"cSld/"+P+"spTree")
    if tree is None:
        return result
    for index, shape in enumerate(tree.iter(*SHAPES), 1):
        meta = shape.find("./*/"+P+"cNvPr")
        if meta is None or next(shape.iterancestors(MC+"AlternateContent"), None) is not None:
            continue
        if shared and (shape.find("./*/"+P+"nvPr/"+P+"ph") is not None or
                       hidden(shape) or any(map(hidden, shape.iterancestors(P+"grpSp")))):
            continue
        # Native saves can renumber shapes on a master or layout.
        sid = index if shared else unsigned(meta.get("id"))
        key = layer, sid
        if sid is None or key+((), 0) in result:
            raise AmbiguousShapeID("invalid or duplicate shape ID in "+layer)
        props = shape.find(P+"grpSpPr" if shape.tag == P+"grpSp" else P+"spPr")
        fields = drawing_fields(props)
        fields.update({k: [(0, v)] for k, v in geometry_fields(shape, props, shared)})
        style = shape.find(P+"style")
        if style is not None:
            for tag, field in (("fillRef", "fill"), ("lnRef", "line"), ("fontRef", "font_ref")):
                ref = style.find(A+tag)
                if ref is not None and field not in fields:
                    fields[field] = [(0, signature(ref))]
        result[key+((), 0)] = fields
        inherited = defaults.get(sid, ()) if defaults else ()
        for cell, n, values in body_fields(shape, inherited, links):
            result[key+(cell, n)] = values
    return result


def chart_fields(root, sid):
    """Chart labels often store typography on an empty paragraph."""
    result = {}
    tree = root.getroottree()
    for node in root.iter(C+"spPr", A+"p"):
        parent = node.getparent()
        component = tree.getelementpath(parent).replace(C, "").replace(A, "")
        if node.tag == C+"spPr":
            result["chart", sid, component, 0] = drawing_fields(node)
        else:
            fields = paragraph_fields(node)
            if not fields["text"][0][1]:
                defaults = text_style(properties(node, node, ()))
                fields.update({k: [(0, v)] for k, v in defaults.items()})
            n = 1 + sum(1 for _ in node.itersiblings(A+"p", preceding=True))
            result["chart", sid, component, n] = fields
    return result


def effective_chart_fields(root, sid, declared):
    """Normalize the label and line rewrites observed after a native save."""
    result = declared.copy()
    tree = root.getroottree()
    clear = [(0, (A+"noFill", (), ()))]
    for plot in root.findall(C+"chart/"+C+"plotArea/*"):
        rows = plot.findall(C+"ser")
        if not rows:
            continue
        base = tree.getelementpath(plot).replace(C, "")
        names = [tree.getelementpath(row).replace(C, "") for row in rows]
        common = ("chart", sid, base+"/dLbls/txPr", 1)
        labels = [("chart", sid, name+"/dLbls/txPr", 1) for name in names]
        default = result.get(common)
        # Move a single empty paragraph's identical defaults to the series.
        # Different local overrides or multiple paragraphs remain explicit.
        if (default and default.get("text") == [(0, "")]
                and all(result.get(k, default) == default for k in labels)
                and not any((*k[:3], 2) in result for k in [common, *labels])):
            del result[common]
            for key in labels:
                result[key] = default
        radar = plot.find(C+"radarStyle")
        lines = plot.tag in (C+"lineChart", C+"scatterChart") or (
            plot.tag == C+"radarChart" and radar is not None and radar.get("val") in ("standard", "marker"))
        for name in names:
            key = ("chart", sid, name+"/dLbls", 0)
            if (result.get(key) == {"fill": clear, "line": clear}
                    and plot.find(C+"dLbls/"+C+"spPr") is None):
                del result[key]
            key = ("chart", sid, name, 0)
            props = result.get(key, {})
            # The line has its own color, as does the point marker. Keep real
            # fills (including filled radar plots) and all stroke changes.
            marker = result.get(("chart", sid, name+"/marker", 0), {})
            if lines and "fill" in marker and "line" in props and props.get("fill") == props["line"]:
                result[key] = {k: v for k, v in props.items() if k != "fill"}
    return result


def display(value):
    if not isinstance(value, tuple):
        return value
    # Keep color transformations readable without including raw XML or links.
    tag, attrs, children = value
    result = {"kind": tag.split("}")[-1]}
    if "idx" in dict(attrs):
        result["index"] = dict(attrs)["idx"]
    if len(children) == 1 and children[0][0] in (A+"srgbClr", A+"schemeClr"):
        _, color, modifiers = children[0]
        result["base"] = dict(color).get("val")
        result["modifiers"] = [[k.split("}")[-1], dict(v).get("val")] for k, v, _ in modifiers]
    return result


def aligned(row, field, target):
    """A longer replacement shifts the unchanged styled suffix of a paragraph."""
    spans = row.get(field, ())
    if not spans or field == "text" or "text" not in row:
        return dict(spans)
    source = row["text"][0][1]
    delta = len(target) - len(source)
    if not delta or not spans[-1][0]:
        return dict(spans)
    start = len(source)
    for a, b in zip(reversed(source), reversed(target)):
        if a != b:
            break
        start -= 1
    return {pos+delta if pos and pos >= start else pos: v for pos, v in spans}


def differences(before, after, expected=None):
    """Compare runs by character offset, with optional requested values."""
    states = [before, after] if expected is None else [before, after, expected]
    for loc in dict.fromkeys((*before, *after)):
        if loc[0] in ("slide", "notes") and (loc not in before or loc not in after):
            continue  # page objects are compared separately, fixed décor is not
        layer, sid, cell, paragraph = loc
        rows = [state.get(loc, {}) for state in states]
        for field in sorted(set().union(*rows)):
            if field == "text" and expected is None:
                continue  # full-deck comparison already handles text separately
            if all(r.get(field) == rows[0].get(field) for r in rows[1:]):
                continue
            target = rows[1].get("text", [(0, "")])[0][1]
            spans = [aligned(row, field, target) for row in rows]
            values = [None] * len(rows)
            for offset in sorted(set().union(*spans)):
                values = [s.get(offset, v) for s, v in zip(spans, values)]
                old, actual = values[:2]
                if old == actual and (expected is None or actual == values[2]):
                    continue
                item = dict(layer=layer, property=field)
                item["ordinal" if layer in ("master", "layout") else "shape"] = sid
                if layer == "chart":
                    item["component"] = cell
                elif cell:
                    item["cell"] = cell
                if paragraph:
                    item.update(paragraph=paragraph, offset=offset)
                if field == "adjustments":
                    from itertools import zip_longest
                    item["indices"] = [i for i, (a, b) in enumerate(zip_longest(
                        old[2] if old else (), actual[2] if actual else ()), 1) if a != b]
                elif field not in ("text", "link", "custom_geometry"):
                    item.update(before=display(old), after=display(actual))
                if expected is not None:
                    wanted = values[2]
                    if actual == wanted:
                        item["status"] = "expected"
                    elif old == wanted:
                        item["status"] = "unexpected"
                    else:
                        item["status"] = "missing" if actual == old else "wrong"
                        if field not in ("text", "link"):
                            item["expected"] = display(wanted)
                yield item


def record(report, key, slide, item):
    """Limit output, keeping deviations ahead of successful edits if space runs out."""
    rows = report.setdefault(key, [])
    entry = dict(slide=slide, **item)
    if len(rows) < 50:
        rows.append(entry)
        return
    report["omitted"] = report.get("omitted", 0) + 1
    if item.get("status") not in (None, "expected"):
        for i in reversed(range(len(rows))):
            if rows[i]["status"] == "expected":
                rows[i] = entry
                break
