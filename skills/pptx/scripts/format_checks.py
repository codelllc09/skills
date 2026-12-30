"""Presentation checks that can run without the optional schemas."""
from collections import Counter
import re
from package_io import REL, RID, target

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
P14 = "{http://schemas.microsoft.com/office/powerpoint/2010/main}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
A14 = "{http://schemas.microsoft.com/office/drawing/2010/main}"
DGM = "{http://schemas.openxmlformats.org/drawingml/2006/diagram}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
AXES = {C+kind for kind in ("catAx", "dateAx", "valAx", "serAx")}
# The chart schema allows unsignedInt. Desktop PowerPoint rejects IDs above INT32_MAX.
MAX_AXIS_ID = 2**31-1
AXIS_COUNTS = {
    **{C+k+"Chart": {2} for k in ("area", "line", "bar", "scatter", "bubble", "radar", "stock")},
    **{C+k+"Chart": {2, 3} for k in ("area3D", "bar3D", "surface")},
    **{C+k+"Chart": {3} for k in ("line3D", "surface3D")},
}


def positions(group):
    """MS-OI29500 2.1.1456 constrains positions applied to a series."""
    if group.tag == C+"barChart":
        grouping = group.find(C+"grouping")
        mode = grouping.get("val") if grouping is not None else None
        if mode in {"stacked", "percentStacked"}:
            return {"inEnd", "inBase", "ctr"}
        if mode == "clustered":
            return {"inEnd", "inBase", "outEnd", "ctr"}
    if group.tag in {C+"lineChart", C+"scatterChart", C+"bubbleChart", C+"stockChart"}:
        return {"l", "r", "t", "b", "ctr"}
    if group.tag in {C+"pieChart", C+"pie3DChart", C+"ofPieChart"}:
        return {"inEnd", "outEnd", "bestFit", "ctr"}
    if group.tag in {C+"areaChart", C+"area3DChart", C+"bar3DChart", C+"doughnutChart",
                     C+"line3DChart", C+"radarChart"}:
        return set()
    return None


LABEL_CONTENT = ("showLegendKey", "showVal", "showCatName", "showSerName", "showPercent", "showBubbleSize")
LABEL_FLAGS = {C+k for k in (*LABEL_CONTENT, "delete", "showLeaderLines")}


def label_switches(labels):
    return {item.tag[len(C):]: item.get("val", "1") in ("1", "true", "on")
            for item in labels if item.tag in LABEL_FLAGS}


def label_content(switches):
    """An omitted display switch in a label block is on in desktop PowerPoint."""
    if switches.get("delete"):
        return set()
    return {field for field in LABEL_CONTENT if switches.get(field, True)}


def label_positions(group):
    # A series block replaces the plot block, even if it omits dLblPos.
    # Native readers check explicit series positions even on hidden labels.
    yield from group.iterfind(C+"ser//"+C+"dLblPos")
    common = group.find(C+"dLbls")
    if (common is not None and label_content(label_switches(common))
            and any(row.find(C+"dLbls") is None for row in group.findall(C+"ser"))):
        yield from common.iter(C+"dLblPos")


def chart_issues(root):
    for plot in root.iter(C+"plotArea"):
        defined = Counter()
        refs = set()
        oversized = set()
        for group in plot:
            if group.tag == C+"valAx":
                for field in group.iterchildren(C+"auto", C+"lblAlgn", C+"lblOffset", C+"noMultiLvlLbl"):
                    yield ("category setting on value axis", field.tag[len(C):])
            if group.tag == C+"lineChart" and group.find(C+"grouping") is None:
                yield ("missing line grouping",)
            axes = []
            for node in group.iterchildren(C+"axId", C+"crossAx"):
                try:
                    number = int(node.get("val", ""))
                    if not 0 <= number < 2**32:
                        raise ValueError
                except ValueError:
                    yield ("invalid axis ID", node.get("val"))
                    continue
                if number > MAX_AXIS_ID:
                    oversized.add(number)
                if group.tag in AXES and node.tag == C+"axId":
                    defined[number] += 1
                else:
                    refs.add(number)
                    if node.tag == C+"axId":
                        axes.append(number)
            if group.tag in AXIS_COUNTS and (len(axes) not in AXIS_COUNTS[group.tag] or len(axes) != len(set(axes))):
                yield ("invalid or repeated axis references", group.tag[len(C):])
            for key in ("idx", "order"):
                values = [n.get("val") for n in group.iterfind(C+"ser/"+C+key)]
                if len(set(values)) != len(values):
                    yield ("duplicate series "+key, group.tag[len(C):])
            allowed = positions(group)
            if allowed is None:
                continue
            for label in label_positions(group):
                if label.get("val") not in allowed:
                    yield ("invalid label position", group.tag[len(C):], label.get("val"))
        for number in sorted(oversized):
            yield ("axis ID exceeds PowerPoint limit", number)
        for number in sorted(refs - defined.keys()):
            yield ("undefined axis", number)
        for number, count in defined.items():
            if count != 1:
                yield ("duplicate axis ID", number)


def unsigned(value):
    digits = (value or "").strip().removeprefix("+")
    if not digits.isascii() or not digits.isdecimal():
        return None
    digits = digits.lstrip("0") or "0"
    if len(digits) <= 10 and (number := int(digits)) <= 0xFFFFFFFF:
        return number
    return None


def connector_info(shape):
    """A free tip is valid. Only an explicit binding must resolve on this slide."""
    def end(tag):
        item = shape.find(P+"nvCxnSpPr/"+P+"cNvCxnSpPr/"+A+tag)
        if item is not None:
            return dict(shape=unsigned(item.get("id")), site=unsigned(item.get("idx")))
        return None

    def arrow(tag):
        item = shape.find(P+"spPr/"+A+"ln/"+A+tag)
        return item.get("type", "none") if item is not None else "none"

    geom = shape.find(P+"spPr/"+A+"prstGeom")
    route = geom.get("prst") if geom is not None else None
    if route in ("line", "straightConnector1"):
        route = "straight"
    return dict(start=end("stCxn"), end=end("endCxn"), route=route,
                head=arrow("headEnd"), tail=arrow("tailEnd"))


# DrawingML CT_LineProperties. Each group may occur at most once, in this order.
LINE_ORDER = {A+tag: index for index, group in enumerate((
    "noFill solidFill gradFill pattFill", "prstDash custDash", "round bevel miter",
    "headEnd", "tailEnd", "extLst",
)) for tag in group.split()}


def connector_issues(shapes):
    for sid, shape in shapes.items():
        if shape is None or shape.tag != P+"cxnSp":
            continue
        line = shape.find(P+"spPr/"+A+"ln")
        if line is not None:
            tags = [item.tag for item in line if item.tag in LINE_ORDER]
            for first, second in zip(tags, tags[1:]):
                if LINE_ORDER[first] >= LINE_ORDER[second]:
                    yield ("invalid connector line order", sid, first[len(A):], second[len(A):])
                    break
        info = connector_info(shape)
        for key in ("start", "end"):
            if not (tip := info[key]):
                continue
            target = shapes.get(tip["shape"])
            if target is None or target.tag == P+"spTree":
                yield ("missing connector target", sid, key, tip["shape"])
                continue
            if target is shape:
                yield ("connector targets itself", sid, key)
                continue
            geom = target.find(P+"spPr/"+A+"prstGeom")
            four = geom is not None and geom.get("prst") in ("rect", "roundRect", "diamond")
            if tip["site"] is None or (four and tip["site"] >= 4):
                yield ("invalid connector site", sid, key, tip["site"])


def bullet_size(value):
    """Accept Office thousandths of a percent and the XSD percentage spelling."""
    value = (value or "").strip()
    if value.endswith("%"):
        size = int(value[:-1])*1000 if re.fullmatch(r"[0-9]{2,3}%", value) else None
    else:
        size = unsigned(value)
    return size if size is not None and 25000 <= size <= 400000 else None


def adjustment_names(preset):
    """Order matters to the native reader, even when a partial list passes XSD."""
    from pptx.shapes.autoshape import AutoShapeType
    connector = re.fullmatch(r"(?:bent|curved)Connector([3-5])", preset)
    if connector:
        return tuple(f"adj{i}" for i in range(1, int(connector[1])-1))
    # ECMA-376 Part 1 presetShapeDefinitions. In python-pptx 1.0.2 foldedCorner
    # lacks its guide and upDownArrow repeats each guide.
    if preset == "foldedCorner":
        return ("adj",)
    try:
        shape = AutoShapeType.id_from_prst(preset)
        return tuple(dict.fromkeys(key for key, _ in AutoShapeType.default_adjustment_values(shape)))
    except (KeyError, ValueError):
        return ()


def geometry_issues(root):
    for geom in root.iter(A+"prstGeom", A+"custGeom"):
        props = geom.getparent()
        if props is None or props.tag != P+"spPr" or props.getparent() is None:
            continue
        shape = props.getparent()
        if geom.tag == A+"custGeom":
            # PowerPoint refuses even a two-point custom path on an unbound connector.
            if shape.tag != P+"cxnSp":
                continue
            reason, details = "incompatible connector geometry", ("custGeom",)
        else:
            guides = geom.findall(A+"avLst/"+A+"gd")
            if not guides:
                continue
            preset = geom.get("prst", "")
            expected = adjustment_names(preset)
            if not expected or tuple(n.get("name") for n in guides) == expected:
                continue
            reason, details = "incompatible shape adjustments", (preset, ",".join(expected))
        if next(geom.iterancestors(MC+"Fallback"), None) is not None:
            continue
        meta = shape.find("./*/"+P+"cNvPr")
        sid = unsigned(meta.get("id")) if meta is not None else None
        yield (reason, sid, *details)


def slide_issues(root):
    # A compatibility choice and its fallback may deliberately reuse IDs.
    shapes = {}
    for meta in root.iter(P+"cNvPr"):
        if next(meta.iterancestors(MC+"Fallback"), None) is not None:
            continue
        sid = unsigned(meta.get("id"))
        if sid is None:
            yield ("invalid shape ID", meta.get("id"))
        elif sid in shapes:
            yield ("duplicate shape ID", str(sid))
        else:
            shapes[sid] = meta.getparent().getparent()
    yield from connector_issues(shapes)
    yield from geometry_issues(root)
    for size in root.iter(A+"buSzPct"):
        if bullet_size(size.get("val")) is None:
            yield ("invalid bullet percentage", size.get("val"))
    for sid, shape in shapes.items():
        if shape.tag != P+"graphicFrame":
            continue
        for i, row in enumerate(shape.iterfind(A+"graphic/"+A+"graphicData/"+A+"tbl/"+A+"tr"), 1):
            for j, cell in enumerate(row.findall(A+"tc"), 1):
                props = cell.find(A+"tcPr")
                if props is not None and props.get("anchor", "t").strip() not in ("t", "ctr", "b", "just", "dist"):
                    yield ("invalid table cell anchor", sid, i, j)
    for node in root.iter(P+"spTgt", P+"bldP", P+"bldDgm", P+"bldOleChart", P+"bldGraphic"):
        if unsigned(node.get("spid")) not in shapes:
            yield ("missing animation target", node.get("spid"))


def diagram_nodes(model):
    for point in model.iterfind(DGM+"ptLst/"+DGM+"pt"):
        if point.get("type", "node") in ("node", "asst"):
            yield point.get("modelId"), "".join(t.text or "" for t in point.iter(A+"t"))


def partial_content(root):
    """Flag objects the shape API does not fully expose. Do not activate embeds."""
    tags = {MC+"AlternateContent": "alternate content",
            A14+"m": "equation", DGM+"relIds": "SmartArt",
            P+"oleObj": "embedded object"}
    for node in root.iter(*tags):
        if next(node.iterancestors(MC+"Fallback"), None) is not None:
            continue
        owner = next(node.iterancestors(P+"sp", P+"graphicFrame", P+"pic"), node)
        attr = owner.find(".//"+P+"cNvPr")
        yield dict(kind=tags[node.tag], shape=attr.get("id") if attr is not None else None)


def index_id(value):
    # Desktop PowerPoint accepts leading zeros and '+', but not surrounding spaces.
    if value and value == value.strip():
        return unsigned(value)


def slide_id(node):
    number = index_id(node.get("id"))
    if number is not None and 256 <= number < 2**31:
        return number


def slide_rows(root):
    """An unreadable entry would shift every subsequent one-based selection."""
    lists = root.findall("{*}sldIdLst")
    if root.tag != P+"presentation" or len(lists) > 1 or any(node.tag != P+"sldIdLst" for node in lists):
        raise ValueError("invalid or duplicate slide list")
    if not lists:
        return []  # A blank template can have no list or an empty list.
    rows = [node for node in lists[0] if isinstance(node.tag, str)]
    if any(node.tag != P+"sldId" for node in rows):
        raise ValueError("unrecognized slide list entry")
    return rows


def slide_index(root, rels):
    """Resolve positions from the two index parts before any write or pruning."""
    rows = slide_rows(root)
    ids = {slide_id(row) for row in rows}
    if None in ids or len(ids) != len(rows):
        raise ValueError("invalid or duplicate slide ID")
    if rels.tag != REL+"Relationships":
        raise ValueError("invalid presentation relationships")
    slides, used = {}, set()
    for link in rels.findall(REL+"Relationship"):
        rid = link.get("Id")
        if not rid or rid in used:
            raise ValueError("ambiguous presentation relationship")
        used.add(rid)
        if link.get("Type") == RID[1:-1]+"/slide":
            if not link.get("Target") or link.get("TargetMode") == "External":
                raise ValueError("invalid slide relationship")
            slides[rid] = link
    refs = {row.get(RID+"id") for row in rows}
    paths = {target("ppt/presentation.xml", link.get("Target")) for link in slides.values()}
    if len(rows) != len(refs) or refs != slides.keys() or len(paths) != len(rows):
        raise ValueError("ambiguous slide list or relationships")
    return rows, slides


def sections(root):
    """Return the single section list and one section per slide in show order."""
    lists = root.findall(".//{*}sectionLst")
    if not lists:
        return None, []
    if len(lists) != 1 or lists != root.findall(P+"extLst/"+P+"ext/"+P14+"sectionLst"):
        raise ValueError("unsupported or multiple section lists")
    listing = lists[0]
    ids, owners, seen = [], [], set()
    groups = listing.findall(P14+"section")
    if not groups:
        raise ValueError("missing section entries")
    for group in groups:
        key = group.get("id", "").upper()
        if not re.fullmatch(r"\{[0-9A-F]{8}(?:-[0-9A-F]{4}){3}-[0-9A-F]{12}\}", key) or key in seen:
            raise ValueError("invalid or duplicate section ID")
        seen.add(key)
        children = group.findall(P14+"sldIdLst")
        if len(children) != 1:
            raise ValueError("invalid section slide list")
        for item in children[0].findall(P14+"sldId"):
            ids.append(slide_id(item))
            owners.append(group)
    expected = [slide_id(s) for s in root.findall(P+"sldIdLst/"+P+"sldId")]
    if None in ids or ids != expected or len(set(ids)) != len(ids):
        raise ValueError("section slide IDs do not match presentation order")
    return listing, owners


class MasterIndex:
    """Follow listed masters and layouts. Unused relationships alone do not declare either."""
    def __init__(self):
        self.presentations = {}
        self.masters = {}
        self.layouts = set()

    def scan(self, part, root):
        if root.tag == P+"sldLayout":
            self.layouts.add(part)
            return
        if root.tag == P+"presentation":
            table, tag = self.presentations, P+"sldMasterId"
        elif root.tag == P+"sldMaster":
            table, tag = self.masters, P+"sldLayoutId"
        else:
            return
        listing = root.find(tag+"Lst")
        table[part] = [] if listing is None else [(e.get(RID+"id"), e.get("id")) for e in listing.findall(tag)]

    def resolve(self, links):
        issues, numbers = [], {}
        masters, layouts = {}, {}

        def bind(owner, rows, label, role, available, declared):
            for rid, raw in rows:
                if raw is not None:  # Both numeric IDs are optional and share one number space.
                    num = index_id(raw)
                    if num is None or num < 2**31:
                        issues.append((owner, f"invalid {label} ID", raw))
                    elif num in numbers:
                        issues.append((owner, "duplicate master or layout ID", str(num), numbers[num]))
                    else:
                        numbers[num] = owner
                kind, dest = links.get(owner, {}).get(rid, (None, None))
                if not rid or kind != role or dest not in available or dest in declared:
                    issues.append((owner, f"invalid {label} reference", rid))
                else:
                    declared[dest] = owner

        for part, rows in self.presentations.items():
            bind(part, rows, "master", "slideMaster", self.masters, masters)
        for part in masters:
            bind(part, self.masters[part], "layout", "slideLayout", self.layouts, layouts)
        for layout, owner in layouts.items():
            back = [p for kind, p in links.get(layout, {}).values() if kind == "slideMaster"]
            if back != [owner]:
                issues.append((layout, "invalid layout backlink", owner))
        return layouts, issues


class Checks:
    def __init__(self):
        self.master_refs = []
        self.slides = []
        self.index = MasterIndex()
        self.jumps = []
        self.start = 1
        self.numbers = {}

    def scan(self, name, root):
        self.index.scan(name, root)
        if root.tag == P+"presentation":
            self.start = int(root.get("firstSlideNum", "1"))
            for tag in ("sldMasterId", "notesMasterId", "handoutMasterId"):
                self.master_refs.extend((name, e.get(RID+"id")) for e in root.findall(P+tag+"Lst/"+P+tag))
            try:
                rows = slide_rows(root)
            except ValueError as error:
                yield (name, str(error))
                rows = root.findall(P+"sldIdLst/"+P+"sldId")
            self.slides.extend((name, e.get(RID+"id")) for e in rows)
            ids = Counter()
            for row in rows:
                key = slide_id(row)
                if key is None:
                    yield (name, "invalid slide ID", row.get("id"))
                else:
                    ids[key] += 1
            for key, count in ids.items():
                if count > 1:
                    yield (name, "duplicate slide ID", str(key))
            try:
                sections(root)
            except ValueError as error:
                yield (name, str(error))
        elif root.tag == P+"sld":
            for issue in slide_issues(root):
                yield (name, *issue)
        elif root.tag in {P+"sldLayout", P+"sldMaster", P+"notes", P+"notesMaster"}:
            for issue in geometry_issues(root):
                yield (name, *issue)
        elif root.tag == C+"chartSpace":
            for issue in chart_issues(root):
                yield (name, *issue)
        if root.tag in (P+"sld", P+"notes"):
            for node in root.iter(A+"hlinkClick", A+"hlinkHover", A+"hlinkMouseOver"):
                if node.get("action") == "ppaction://hlinksldjump":
                    self.jumps.append((name, node.get(RID+"id")))
            self.numbers[name] = {int(n.findtext(A+"t")) for n in root.iter(A+"fld")
                                  if n.get("type", "").lower() == "slidenum"
                                  and (n.findtext(A+"t") or "").isdecimal()}

    def finish(self, links):
        layouts, issues = self.index.resolve(links)
        yield from issues
        themes = {}
        for name, rid in self.master_refs:
            master = links.get(name, {}).get(rid, (None, None))[1]
            for kind, part in links.get(master, {}).values():
                if kind == "theme" and part:
                    if part in themes and themes[part] != master:
                        yield (master, "shared master theme", part, themes[part])
                    themes[part] = master
        seen, notes = set(), set()
        indexed = set(self.slides)
        for name in self.index.presentations:
            for rid, (role, _) in links.get(name, {}).items():
                if role == "slide" and (name, rid) not in indexed:
                    yield (name, "unlisted slide relationship", rid)
        for number, (name, rid) in enumerate(self.slides, self.start):
            kind, slide = links.get(name, {}).get(rid, (None, None))
            if kind != "slide" or not slide or slide in seen:
                yield (name, "invalid or duplicate slide reference", rid)
                continue
            seen.add(slide)
            rels = list(links.get(slide, {}).values())
            for page in [slide, *(p for k, p in rels if k == "notesSlide")]:
                if self.numbers.get(page, set()) - {number}:
                    yield (page, "stale slide number", number)
            targets = [v for k, v in rels if k == "slideLayout"]
            if len(targets) != 1 or not targets[0]:
                yield (slide, "expected one layout")
            elif targets[0] not in layouts:
                yield (slide, "layout outside slide masters", targets[0])
            for role, part in rels:
                if role != "notesSlide":
                    continue
                if part in notes:
                    yield (slide, "shared notes slide", part)
                notes.add(part)
                if ("slide", slide) not in links.get(part, {}).values():
                    yield (slide, "invalid notes backlink", part)
        for page, rid in self.jumps:
            if page in seen or page in notes:
                kind, target = links.get(page, {}).get(rid, (None, None))
                if kind != "slide" or target not in seen:
                    yield (page, "invalid slide jump", rid)
