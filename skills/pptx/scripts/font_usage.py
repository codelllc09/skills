"""Resolve script-specific text fonts on slides, native tables and charts."""
from collections import defaultdict
import re
from unicodedata import category, east_asian_width

from format_checks import A, C, P
from package_io import parse


def spans(text):
    """Only use slots with visible characters. Keep ambiguous punctuation out of font matching."""
    previous, chunk = None, []
    for c in text:
        n = ord(c)
        if c.isspace() or category(c) in {"Cf", "Cc"} or 0xFE00 <= n <= 0xFE0F:
            continue
        if 0x590 <= n <= 0xDFF:
            slot = "cs"
        elif east_asian_width(c) in {"W", "F", "H"}:
            slot = "ea"
        else:
            slot = "latin"
        if previous and previous != slot:
            yield previous, "".join(chunk)
            chunk = []
        previous = slot
        chunk.append(c)
    if chunk:
        yield previous, "".join(chunk)


def linked(part, kind):
    for rel in part.rels.values():
        if not rel.is_external and rel.reltype.endswith("/"+kind):
            return parse(rel.target_part.blob)
    return None


def theme_face(theme, code, lang):
    if not code or not re.fullmatch(r"\+m[jn]-(?:lt|ea|cs)", code):
        return code
    if theme is None:
        return None
    family = theme.find(".//"+A+("majorFont" if code.startswith("+mj") else "minorFont"))
    if family is None:
        return None
    slot = code[4:]
    if slot == "ea":
        lang = lang.lower()
        script = ("Jpan" if lang.startswith("ja") else "Hang" if lang.startswith("ko") else
                  "Hant" if re.match(r"zh-(?:hant|tw|hk|mo)", lang) else "Hans")
        face = family.find(A+f"font[@script='{script}']")
        if face is not None and face.get("typeface"):
            return face.get("typeface")
    node = family.find(A+("latin" if slot == "lt" else slot))
    return node.get("typeface") if node is not None else None


def properties(para, run, inherited):
    """In precedence order, retaining each script separately."""
    yield run.find(A+"rPr")
    yield para.find(A+"pPr/"+A+"defRPr")
    level = para.find(A+"pPr")
    n = int(level.get("lvl", "0"))+1 if level is not None else 1
    for parent in [para.getparent().find(A+"lstStyle"), *inherited]:
        if parent is not None:
            yield parent.find(A+f"lvl{n}pPr/"+A+"defRPr")
            yield parent.find(A+"defPPr/"+A+"defRPr")


def inherited_styles(shape, slide, master):
    role = "other"
    if shape.is_placeholder:
        layout = slide.slide_layout.placeholders.get(shape.placeholder_format.idx)
        ph = (layout if layout is not None else shape).element.find("./*/"+P+"nvPr/"+P+"ph")
        kind = ph.get("type", "obj") if ph is not None else "obj"
        if kind in ("title", "ctrTitle"):
            role = "title"
        elif kind in ("body", "obj", "subTitle"):
            role = "body"
        if layout is not None:
            yield layout.element.find(P+"txBody/"+A+"lstStyle")
        for parent in master.placeholders:
            ph = parent.element.find("./*/"+P+"nvPr/"+P+"ph")
            if ph is not None and ph.get("type") in {kind, role}:
                yield parent.element.find(P+"txBody/"+A+"lstStyle")
                break
    yield master._element.find(P+"txStyles/"+P+role+"Style")
    yield slide.part.package.presentation_part._element.find(P+"defaultTextStyle")


def chart_labels(chart):
    """Read cached labels and visible number formats, not embedded workbook fonts."""
    cache = {}

    def values(tag, point=None):
        if tag not in cache:
            indexed = defaultdict(set)
            for series in chart.iter(C+"ser"):
                for branch in series.findall(C+tag):
                    for v in branch.iter(C+"v"):
                        if v.text:
                            indexed[v.getparent().get("idx")].add(v.text)
            cache[tag] = indexed, {v for items in indexed.values() for v in items}
        indexed, all_values = cache[tag]
        return indexed.get(point, ()) if point is not None else all_values

    def enabled(parent, tag):
        node = parent.find(C+tag)
        return node is not None and node.get("val", "1") not in ("0", "false", "off")

    defaults = chart.find(C+"txPr//"+A+"defRPr")
    for node in chart.iter(C+"catAx", C+"dateAx", C+"valAx", C+"serAx", C+"legend", C+"dLbls", C+"dLbl"):
        tick = node.find(C+"tickLblPos")
        if enabled(node, "delete") or (tick is not None and tick.get("val") == "none"):
            continue
        parent = node.getparent() if node.tag == C+"dLbl" else None
        if node.tag in (C+"dLbls", C+"dLbl"):
            samples = []
            idx = node.find(C+"idx")
            point = idx.get("val") if idx is not None else None
            def show(tag):
                return enabled(parent if parent is not None and node.find(C+tag) is None else node, tag)
            if show("showCatName"):
                samples.extend(values("cat", point))
            if show("showSerName"):
                samples.extend(values("tx"))
            if show("showVal"):
                samples.extend(values("val", point) or values("yVal", point) or ["0"])
            if show("showPercent") or show("showBubbleSize"):
                samples.append("0")
        elif node.tag in (C+"serAx", C+"legend"):
            samples = list(values("tx"))
        elif node.tag == C+"catAx":
            samples = list(values("cat"))
        else:
            samples = ["0"]
        fmt = node.find(C+"numFmt")
        if samples and fmt is not None:
            samples.extend(re.findall(r'"([^"]+)"', fmt.get("formatCode", "")))
        styles = [node.find(C+"txPr//"+A+"defRPr"), defaults]
        if parent is not None:
            styles.insert(1, parent.find(C+"txPr//"+A+"defRPr"))
        for sample in set(samples):
            yield styles, sample


def uses(slide):
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    master = slide.slide_layout.slide_master
    theme = linked(master.part, "theme")
    for owner in (slide.slide_layout, slide):
        override = linked(owner.part, "themeOverride")
        if override is not None and override.find(".//"+A+"fontScheme") is not None:
            theme = override
    records = defaultdict(set)

    def record(shape_id, where, text, styles, fallback):
        styles = [s for s in styles if s is not None]
        lang = next((s.get("lang") for s in styles if s.get("lang")), "")
        for slot, chunk in spans(text):
            face = next((f.get("typeface") for s in styles if (f := s.find(A+slot)) is not None
                         and f.get("typeface")), None)
            if not face and fallback:
                face = fallback + ("lt" if slot == "latin" else slot)
            font = theme_face(theme, face, lang)
            records[shape_id, where, font].add(chunk)

    def visit(items):
        for shape in items:
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                visit(shape.shapes)
                continue
            source = shape.element
            where = "table" if shape.has_table else "text"
            inherited = list(inherited_styles(shape, slide, master))
            ref = source.find(P+"style/"+A+"fontRef")
            fallback = {"major": "+mj-", "minor": "+mn-"}.get(ref.get("idx")) if ref is not None else None
            if shape.has_chart:
                source = shape.chart.part._element
                where, fallback, inherited = "chart", "+mn-", []
                for props, text in chart_labels(source):
                    record(shape.shape_id, where, text, props, fallback)
            for para in source.iter(A+"p"):
                for run in para.iterchildren(A+"r", A+"fld"):
                    content = run.findtext(A+"t", "")
                    props = properties(para, run, inherited)
                    record(shape.shape_id, where, content, props, fallback)
    visit(slide.shapes)
    return records
