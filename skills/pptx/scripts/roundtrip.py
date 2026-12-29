"""Compare a trusted PPTX with its native resave without exposing document content."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import BadZipFile

from lxml import etree as ET
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from deck import describe
from format_checks import A, P14, partial_content, sections
from package_io import RID


def shapes(group):
    for shape in group:
        yield shape
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from shapes(shape.shapes)


def links(slide, page_order):
    for link in slide.element.iter(A+"hlinkClick", A+"hlinkMouseOver"):
        rel = slide.part.rels.get(link.get(RID+"id"))
        if rel is None:
            dest = None
        elif rel.is_external:
            dest = rel.target_ref
        else:
            dest = page_order.get(rel.target_part, rel.reltype)
        yield link.tag, link.get("action"), dest, link.getparent().getparent().findtext(A+"t")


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
    for n, slide in enumerate(deck.slides, 1):
        page = dict(id=slide.slide_id, hidden=slide.element.get("show") in ("false", "0", "off"),
                    links=list(links(slide, order)), objects=[describe(s) for s in slide.shapes],
                    notes=None, charts=[], workbooks=[], images=[])
        parts = [slide]
        if slide.has_notes_slide:
            notes = slide.notes_slide
            parts.append(notes)
            frame = notes.notes_text_frame
            page["notes"] = (notes_parts.setdefault(notes.part, n), frame.text if frame is not None else "")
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
