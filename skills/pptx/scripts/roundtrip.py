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


def shapes(group):
    for shape in group:
        yield shape
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from shapes(shape.shapes)


def links(slide, page_order):
    """PowerPoint can split or merge text runs without moving a hyperlink."""
    anchors = {}
    shape, paragraph, offset = None, 0, 0
    for node in slide.element.iter(P+"cNvPr", A+"p", A+"t", A+"br",
                                   A+"hlinkClick", A+"hlinkMouseOver", A+"hlinkHover"):
        if node.tag == P+"cNvPr":
            shape, paragraph, offset = node.get("id"), 0, 0
            continue
        if node.tag == A+"p":
            paragraph, offset = paragraph+1, 0
            continue
        if node.tag in (A+"t", A+"br"):
            offset += 1 if node.tag == A+"br" else len(node.text or "")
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
    charts, books, notes_parts = {}, {}, {}
    order = {s.part: n for n, s in enumerate(deck.slides, 1)}
    layouts = {layout.part: (i, j) for i, master in enumerate(deck.slide_masters)
               for j, layout in enumerate(master.slide_layouts)}
    for n, slide in enumerate(deck.slides, 1):
        page = dict(id=slide.slide_id, hidden=slide.element.get("show") in ("false", "0", "off"),
                    objects=[describe(s, connectors=False) for s in slide.shapes], notes=None,
                    connectors=[(s.shape_id, connector_info(s.element))
                                for s in shapes(slide.shapes) if s.element.tag == P+"cxnSp"],
                    layout=layouts.get(slide.slide_layout.part), animations=timeline(slide.element),
                    transitions=[signature(t) for t in slide.element.findall(P+"transition")],
                    table_borders=[table_borders(t) for t in slide.element.iter(A+"tbl")],
                    charts=[], chart_sources=[], workbooks=[], images=[])
        if page["layout"] is None:
            review.append((n, "layout outside slide masters"))
        parts = [slide]
        if slide.has_notes_slide:
            notes = slide.notes_slide
            parts.append(notes)
            frame = notes.notes_text_frame
            page["notes"] = (notes_parts.setdefault(notes.part, n), frame.text if frame is not None else "")
        page["links"] = [links(p, order) for p in parts]
        page["numbers"] = [[f.findtext(A+"t") for f in p.element.iter(A+"fld")
                            if f.get("type", "").lower() == "slidenum"] for p in parts]
        for image in slide.element.iter(A+"blip"):
            rel = slide.part.rels.get(image.get(RID+"embed"))
            if rel is None or rel.is_external:
                review.append((n, "missing or linked image"))
            else:
                page["images"].append(sha256(rel.target_part.blob).digest())
        for shape in shapes(slide.shapes):
            if not shape.has_chart:
                continue
            chart = shape.chart.part
            page["charts"].append(charts.setdefault(chart, len(charts)))
            page["chart_sources"].append(list(chart_sources(chart)))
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
