"""Compare a trusted PPTX with its native resave without exposing document content."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import BadZipFile

from lxml import etree as ET
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from chart_edit import parse_range
from deck import describe
from format_checks import A, C, P, P14, connector_info, partial_content, sections
from package_io import RID
from template_info import background_image, background_layers, fixed_content, image_ref, visible_shapes


def shapes(group):
    for shape in group:
        yield shape
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from shapes(shape.shapes)


def data_issues(objects):
    for obj in objects:
        yield from obj.get("data_issues", ())
        yield from data_issues(obj.get("children", ()))


def links(slide, page_order, *, inherited=False):
    """PowerPoint can split or merge text runs without moving a hyperlink."""
    anchors = {}
    shape, paragraph, offset = 0, 0, 0
    for node in slide.element.iter(P+"cNvPr", A+"p", A+"t", A+"br",
                                   A+"hlinkClick", A+"hlinkMouseOver", A+"hlinkHover"):
        if node.tag == P+"cNvPr":
            shape, paragraph, offset = (shape+1 if inherited else node.get("id")), 0, 0
            continue
        if node.tag == A+"p":
            paragraph, offset = paragraph+1, 0
            continue
        if node.tag in (A+"t", A+"br"):
            offset += 1 if node.tag == A+"br" else len(node.text or "")
            continue
        if inherited and any(meta is not None and meta.get("hidden") in ("1", "true", "on")
                             for meta in (el.find("./*/"+P+"cNvPr") for el in node.iterancestors())):
            continue
        rel = slide.part.rels.get(node.get(RID+"id"))
        if rel is None:
            dest = None
        elif rel.is_external:
            dest = rel.target_ref
        else:
            dest = page_order.get(rel.target_part, rel.reltype)
        parent = node.getparent()
        # Desktop saves omit the empty action on standard web links.
        key = (shape, paragraph, parent.tag, node.tag, node.get("action", ""), dest)
        spans = anchors.setdefault(key, [])
        length = len(parent.getparent().findtext(A+"t") or "") if parent.tag == A+"rPr" else 0
        if spans and spans[-1][1] == offset and length:
            spans[-1][1] += length
        else:
            spans.append([offset, offset+length])
    return anchors


def chart_sources(chart):
    """Equal cached values can point to different cells in the same workbook."""
    for formula in chart._element.iter(C+"f"):
        ref = formula.getparent()
        try:
            address = parse_range(formula.text or "")
        except ValueError:
            # Preserve complex formulas verbatim. Never evaluate them.
            address = formula.text
        # Native saves flatten a single category level to a plain string range.
        kind = ref.tag
        if kind == C+"multiLvlStrRef" and len(ref.findall(C+"multiLvlStrCache/"+C+"lvl")) == 1:
            kind = C+"strRef"
        yield ref.getparent().tag, kind, address


def signature(node, time_ids=None):
    """Keep ordering and targets, ignoring prefixes, indentation and attribute order."""
    attrs = dict(node.attrib)
    if time_ids is not None:
        # Node numbers are local to this timeline. References must still point
        # to the same position after a consistent renumbering.
        key = {P+"cTn": "id", P+"tn": "val"}.get(node.tag)
        if key and attrs.get(key) in time_ids:
            attrs[key] = time_ids[attrs[key]]
    return (node.tag, tuple(sorted(attrs.items())), (node.text or "").strip(),
            tuple(signature(child, time_ids) for child in node if isinstance(child.tag, str)))


def timeline(root):
    timing = root.find(P+"timing")
    if timing is not None:
        ids = {t.get("id"): i for i, t in enumerate(timing.iter(P+"cTn")) if t.get("id")}
        return signature(timing, ids)


def table_borders(table):
    """Desktop saves can write a shared edge to both adjacent cells."""
    edges = set()
    for row, tr in enumerate(table.findall(A+"tr")):
        for col, tc in enumerate(tr.findall(A+"tc")):
            for side in "LRTB":
                line = tc.find(A+"tcPr/"+A+"ln"+side)
                if line is None or line.find(A+"noFill") is not None:
                    continue
                edge = ("h" if side in "TB" else "v", row+(side == "B"), col+(side == "R"))
                edges.add((edge, signature(line)[1:]))
    return edges


def inherited(slide, cache, order, n, review):
    # A resave may renumber shapes and media. Compare their content once per layer.
    def digest(image):
        if image.part is None:
            return None
        if image.part not in cache:
            cache[image.part] = sha256(image.part.blob).digest()
        return cache[image.part]

    for layer in background_layers(slide):
        if layer.part not in cache:
            issues = {"inherited "+item["kind"] for item in partial_content(layer.element)}
            items = []
            for _, text, images in fixed_content(layer):
                if any(im.part is None or im.linked for im in images):
                    issues.add("missing or linked inherited image")
                items.append((text, [digest(im) for im in images]))
            cache[layer.part] = items, links(layer, order, inherited=True), issues
        items, anchors, issues = cache[layer.part]
        review.extend((n, reason) for reason in issues)
        if items or anchors:
            yield layer.element.tag, items, anchors
    origin, image = background_image(slide, slide.slide_layout)
    if image and (origin != "slide" or slide.element.find(P+"cSld/"+P+"bg/"+P+"bgRef") is not None):
        if image.part is None or image.linked:
            review.append((n, "missing or linked inherited image"))
        yield "background", digest(image)


def note_content(notes):
    """A notes thumbnail has no slide text and may have any placeholder index."""
    frame = notes.notes_text_frame
    thumbs = []
    for shape in shapes(notes.shapes):
        ph = shape.element.find("./*/"+P+"nvPr/"+P+"ph")
        if ph is not None and ph.get("type") == "sldImg":
            thumbs.append(shape.element.find("./*/"+P+"cNvPr").get("hidden") in ("1", "true", "on"))
    extra = [s.text for s in visible_shapes(notes.shapes)
             if not s.is_placeholder and s.has_text_frame and s.text.strip()]
    return frame.text if frame is not None else "", thumbs, extra


def snapshot(path):
    deck = Presentation(path)
    groups, _ = sections(deck._element)
    info = dict(size=(deck.slide_width, deck.slide_height), masters=len(deck.slide_masters),
                first=int(deck._element.get("firstSlideNum", "1")), sections=[])
    if groups is not None:
        info["sections"] = [(s.get("id").upper(), s.get("name"), len(s.findall(P14+"sldIdLst/"+P14+"sldId")))
                            for s in groups.findall(P14+"section")]
    # Native saves may rename parts. Track sharing by first use, not by file name.
    pages, review = [], []
    charts, books, notes_parts, layers = {}, {}, {}, {}
    order = {s.part: n for n, s in enumerate(deck.slides, 1)}
    layouts = {layout.part: (i, j) for i, master in enumerate(deck.slide_masters)
               for j, layout in enumerate(master.slide_layouts)}
    for n, slide in enumerate(deck.slides, 1):
        page = dict(id=slide.slide_id, hidden=slide.element.get("show") in ("false", "0", "off"),
                    objects=[describe(s, connectors=False) for s in slide.shapes], notes=None,
                    inherited=list(inherited(slide, layers, order, n, review)),
                    connectors=[(s.shape_id, connector_info(s.element))
                                for s in shapes(slide.shapes) if s.element.tag == P+"cxnSp"],
                    layout=layouts.get(slide.slide_layout.part), animations=timeline(slide.element),
                    transitions=[signature(t) for t in slide.element.findall(P+"transition")],
                    table_borders=[table_borders(t) for t in slide.element.iter(A+"tbl")],
                    charts=[], chart_sources=[], chart_titles=[], workbooks=[], images=[])
        if page["layout"] is None:
            review.append((n, "layout outside slide masters"))
        review.extend((n, issue) for issue in data_issues(page["objects"]))
        parts = [slide]
        if slide.has_notes_slide:
            notes = slide.notes_slide
            parts.append(notes)
            page["notes"] = (notes_parts.setdefault(notes.part, n), note_content(notes))
        page["links"] = [links(p, order) for p in parts]
        page["numbers"] = [[f.findtext(A+"t") for f in p.element.iter(A+"fld")
                            if f.get("type", "").lower() == "slidenum"] for p in parts]
        for owner in parts:
            for blip in owner.element.iter(A+"blip"):
                image = image_ref(owner.part, blip)
                if image.part is None or image.linked:
                    review.append((n, "missing or linked image"))
                if image.part is not None:
                    page["images"].append(sha256(image.part.blob).digest())
        for shape in shapes(slide.shapes):
            if not shape.has_chart:
                continue
            chart = shape.chart.part
            page["charts"].append(charts.setdefault(chart, len(charts)))
            page["chart_sources"].append(list(chart_sources(chart)))
            page["chart_titles"].append(["".join(t.text or "" for t in title.iter(A+"t", C+"v"))
                                         for title in chart._element.iter(C+"title")])
            book = chart.chart_workbook.xlsx_part
            if book is None:
                review.append((n, "no embedded workbook"))
            else:
                if book not in books:
                    books[book] = (len(books), sha256(book.blob).digest())
                page["workbooks"].append(books[book])
        for item in partial_content(slide.element):
            review.append((n, item["kind"]))
        pages.append(page)
    info["slides"] = len(pages)
    return info, pages, review, len(books)


def compare(original, saved):
    a, left, notes_a, books_a = snapshot(original)
    b, right, notes_b, books_b = snapshot(saved)
    changes = [["deck", key] for key in a if a[key] != b[key]]
    for i, (before, after) in enumerate(zip(left, right), 1):
        changes.extend([i, key] for key in before if before[key] != after[key])
    return dict(slides=[len(left), len(right)], workbooks=[books_a, books_b],
                changes=changes, review=sorted(set(notes_a + notes_b)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("saved", type=Path)
    args = parser.parse_args()
    try:
        if args.original.samefile(args.saved):
            raise ValueError("supply the original and a separate native resave")
        report = compare(args.original, args.saved)
    except (BadZipFile, KeyError, OSError, ValueError, ET.XMLSyntaxError) as exc:
        raise SystemExit(str(exc)) from None
    print(json.dumps(report, ensure_ascii=False))
    if report["changes"] or report["review"]:
        raise SystemExit(1)
