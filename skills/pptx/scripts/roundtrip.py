"""Compare a trusted PPTX with its native resave without exposing document content."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import BadZipFile

from lxml import etree as ET
from pptx.enum.shapes import MSO_SHAPE_TYPE

import asset_diff
from chart_edit import parse_range
from deck import describe, read_deck
from font_usage import inherited_styles, linked
from format_checks import (A, A14, C, DGM, M, MC, P, P14, MasterIndex, connector_info, diagram_nodes,
                           partial_content, sections, slide_id, slide_rows, unsigned)
import format_diff
from package_io import RID, parse
from template_info import (background, background_image, background_layers, fixed_content,
                           image_ref, theme_info, visible_shapes)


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
    text = node.text or ""
    return (node.tag, tuple(sorted(attrs.items())), text if node.tag in (A+"t", M+"t") else text.strip(),
            tuple(signature(child, time_ids) for child in node if isinstance(child.tag, str)))


def alternatives(root):
    """Keep the markup of both branches without picking a renderer's interpretation."""
    return [signature(node) for node in root.iter(MC+"AlternateContent")
            if next(node.iterancestors(MC+"AlternateContent"), None) is None]


def diagram_data(rel, owner, cache):
    """The drawing link in the data model resolves against the slide, not the model."""
    if rel is None or rel.is_external or not rel.reltype.endswith("/diagramData"):
        return asset_diff.related_stamp(rel, cache), [], []
    try:
        model = parse(rel.target_part.blob)
    except (ValueError, ET.XMLSyntaxError):
        return asset_diff.related_stamp(rel, cache), [], []
    drawings = []
    for ext in model.iter("{http://schemas.microsoft.com/office/drawing/2008/diagram}dataModelExt"):
        drawing = owner.part.rels.get(ext.get("relId"))
        if drawing is not None:
            del ext.attrib["relId"]
            drawings.append(asset_diff.related_stamp(drawing, cache))
    return (rel.reltype, rel.target_part.content_type, signature(model)), drawings, list(diagram_nodes(model))


def object_parts(owner, layer, cache, nodes):
    """A compatibility fallback or cached preview can stay unchanged after an edit."""
    result = {}
    for node in owner.element.iter(A14+"m", DGM+"relIds", P+"oleObj"):
        sid = asset_diff.object_id(node)
        if node.tag == A14+"m":
            key = layer, sid, "equation", "markup"
            result.setdefault(key, []).append(signature(node))
            continue
        if node.tag == P+"oleObj":
            kind, refs = "embedded_object", {"id": "payload"}
            result.setdefault((layer, sid, kind, "program"), []).append(node.get("progId"))
        else:
            kind = "SmartArt"
            refs = {"dm": "data", "lo": "layout", "qs": "style", "cs": "colors"}
        for attr, field in refs.items():
            rel = owner.part.rels.get(node.get(RID+attr))
            if attr == "dm":
                stamp, drawings, labels = diagram_data(rel, owner, cache)
                nodes.setdefault((layer, sid), []).append(labels)
                if drawings:
                    result.setdefault((layer, sid, kind, "drawing"), []).append(drawings)
            else:
                stamp = asset_diff.related_stamp(rel, cache)
            result.setdefault((layer, sid, kind, field), []).append(stamp)
    return result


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
            cache[layer.part] = items, links(layer, order, inherited=True), issues, alternatives(layer.element)
        items, anchors, issues, branches = cache[layer.part]
        review.extend((n, reason) for reason in issues)
        if items or anchors or branches:
            yield layer.element.tag, items, anchors, branches
    origin, image = background_image(slide, slide.slide_layout)
    if image and (origin != "slide" or slide.element.find(P+"cSld/"+P+"bg/"+P+"bgRef") is not None):
        if image.part is None or image.linked:
            review.append((n, "missing or linked inherited image"))
        yield "background", digest(image)


def notes_masters(deck):
    """Follow explicit and implicit links without synthesizing a default master."""
    def targets(part, kind):
        return {r.target_part for r in part.rels.values() if not r.is_external and r.reltype.endswith("/"+kind)}

    masters, bindings = [], {}
    slide_themes = {theme for m in deck.slide_masters for theme in targets(m.part, "theme")}
    def index(part):
        if part in bindings:
            return bindings[part]
        bindings[part] = len(masters)+1
        themes = targets(part, "theme")
        placeholders = {}
        for shape in parse(part.blob).iter(P+"sp", P+"pic", P+"graphicFrame"):
            ph = shape.find("./*/"+P+"nvPr/"+P+"ph")
            if ph is None:
                continue
            props = shape.find("./*/"+P+"cNvPr")
            hidden = props is not None and props.get("hidden") in ("1", "true", "on")
            geom = shape.find(P+"spPr/"+A+"xfrm")
            if geom is None:
                geom = shape.find(P+"xfrm")
            layout = (unsigned(ph.get("idx", "0")), hidden, signature(geom) if geom is not None else None)
            placeholders.setdefault(ph.get("type", "obj"), []).append(layout)
        masters.append((len(themes), bool(themes & slide_themes), placeholders))
        return bindings[part]

    for node in deck._element.findall(P+"notesMasterIdLst/"+P+"notesMasterId"):
        rel = deck.part.rels.get(node.get(RID+"id"))
        if rel is None or rel.is_external or not rel.reltype.endswith("/notesMaster"):
            masters.append(None)
        else:
            index(rel.target_part)
    # Some writers only declare the presentation relationship. Notes themselves
    # can also point to a master absent from the presentation relationships.
    for rel in deck.part.rels.values():
        if not rel.is_external and rel.reltype.endswith("/notesMaster"):
            index(rel.target_part)
    return masters, index


def master_changes(report, before, after):
    for i in range(max(len(before), len(after))):
        old = before[i] if i < len(before) else None
        new = after[i] if i < len(after) else None
        if old == new:
            continue
        attrs = dict(master=i+1, kind="notes_master")
        if old is None or new is None:
            attrs["field"] = "added" if old is None else "removed"
            format_diff.record(report, "locations", "deck", attrs)
            continue
        if old[:2] != new[:2]:
            format_diff.record(report, "locations", "deck", dict(**attrs, field="theme_binding"))
        for key in sorted(old[2].keys() | new[2].keys()):
            if old[2].get(key) == new[2].get(key):
                continue
            field = "removed" if key not in new[2] else "added" if key not in old[2] else "layout"
            role = key if key in {"hdr", "dt", "sldImg", "body", "ftr", "sldNum"} else "other"
            format_diff.record(report, "locations", "deck", dict(**attrs, placeholder=role, field=field))


def note_content(notes, master_index):
    """A notes thumbnail has no slide text and may have any placeholder index."""
    frame = notes.notes_text_frame
    thumbs = []
    for shape in shapes(notes.shapes):
        ph = shape.element.find("./*/"+P+"nvPr/"+P+"ph")
        if ph is not None and ph.get("type") == "sldImg":
            thumbs.append(shape.element.find("./*/"+P+"cNvPr").get("hidden") in ("1", "true", "on"))
    extra = [s.text for s in visible_shapes(notes.shapes)
             if not s.is_placeholder and s.has_text_frame and s.text.strip()]
    masters = sorted(master_index(r.target_part) for r in notes.part.rels.values()
                     if not r.is_external and r.reltype.endswith("/notesMaster"))
    return frame.text if frame is not None else "", thumbs, extra, masters


def formatting(slide, cache):
    layout = slide.slide_layout
    master = layout.slide_master
    defaults = {s.shape_id: list(inherited_styles(s, slide, master))
                for s in shapes(slide.shapes) if s.has_text_frame}
    result = format_diff.collect(slide.element, defaults=defaults)
    for layer in background_layers(slide):
        if layer.part not in cache:
            kind = "layout" if layer is layout else "master"
            cache[layer.part] = format_diff.collect(layer.element, kind)
        result.update(cache[layer.part])
    if slide.has_notes_slide:
        result.update(format_diff.collect(slide.notes_slide.element, "notes"))
    _, _, bg = background(slide, layout)
    props = bg.find(P+"bgPr") if bg is not None else None
    ref = bg.find(P+"bgRef") if bg is not None else None
    if props is None or props.find(A+"blipFill") is None:
        fill = ({"background": format_diff.signature(ref)} if ref is not None
                else format_diff.paint(props, "background"))
        result["slide", 0, (), 0] = {k: [(0, v)] for k, v in fill.items()}
    return result


def theme(slide, cache):
    layout = slide.slide_layout
    result = {}
    for layer in (layout.slide_master, layout, slide):
        if layer.part not in cache:
            role = "theme" if layer is layout.slide_master else "themeOverride"
            cache[layer.part] = theme_info(linked(layer.part, role))
        result.update(cache[layer.part])
    return result


def page_stamp(slide, order, books):
    """On ambiguous pages compare reachable parts, never pairing individual objects."""
    parts = [slide.part]
    ids = {slide.part: 0}
    result = []
    for part in parts:
        edges = []
        for rid, rel in sorted(part.rels.items()):
            if rel.is_external:
                target = ("external", rel.target_ref)
            elif rel.target_part in order:
                target = ("slide", order[rel.target_part])
            elif part is not slide.part and rel.reltype.endswith("/slideLayout"):
                continue  # A master points back to every layout, including unused ones.
            else:
                other = rel.target_part
                if other not in ids:
                    ids[other] = len(parts)
                    parts.append(other)
                if rel.reltype.endswith("/package") and other.partname.lower().endswith(".xlsx"):
                    books.add(other)
                target = ("part", ids[other])
            edges.append((rid, rel.reltype, target))
        result.append((part.content_type, sha256(part.blob).digest(), edges))
    return result


def check_masters(deck):
    # Compare resolved layouts, never the raw part names or regenerated numeric IDs.
    index, links = MasterIndex(), {}
    for part in deck.part.package.iter_parts():
        root = getattr(part, "_element", None)
        if root is None or root.tag not in (P+"presentation", P+"sldMaster", P+"sldLayout"):
            continue
        name = part.partname.lstrip("/")
        index.scan(name, root)
        links[name] = {rel.rId: (rel.reltype.rsplit("/", 1)[-1],
                                 None if rel.is_external else rel.target_part.partname.lstrip("/"))
                       for rel in part.rels.values()}
    _, issues = index.resolve(links)
    if issues:
        part, reason, *_ = issues[0]
        raise ValueError(f"{part}: {reason}")


def snapshot(path, *, raw_formats=False):
    deck = read_deck(path)
    check_masters(deck)
    groups, _ = sections(deck._element)
    ids = [slide_id(s) for s in slide_rows(deck._element)]
    if None in ids or len(ids) != len(set(ids)):
        raise ValueError("invalid or duplicate slide ID")
    info = dict(size=(deck.slide_width, deck.slide_height), masters=len(deck.slide_masters),
                first=int(deck._element.get("firstSlideNum", "1")), sections=[])
    info["notes_master"], master_index = notes_masters(deck)
    size = deck._element.find(P+"notesSz")
    info["notes_size"] = tuple(unsigned(size.get(k)) for k in ("cx", "cy")) if size is not None else None
    if groups is not None:
        info["sections"] = [(s.get("id").upper(), s.get("name"), len(s.findall(P14+"sldIdLst/"+P14+"sldId")))
                            for s in groups.findall(P14+"section")]
    # Native saves may rename parts. Track sharing by first use, not by file name.
    pages, review = [None] * len(ids), []
    charts, books, notes_parts, layers = {}, {}, {}, {}
    page_books = set()
    formats, themes, payloads = {}, {}, {}
    slides = list(zip(ids, deck.slides, strict=True))
    order = {s.part: sid for sid, s in slides}
    if len(order) != len(ids):
        raise ValueError("duplicate slide part")
    layouts = {layout.part: (i, j) for i, master in enumerate(deck.slide_masters)
               for j, layout in enumerate(master.slide_layouts)}
    # Give shared parts stable owners even when the presentation order changes.
    for n, (sid, slide) in sorted(enumerate(slides, 1), key=lambda pair: pair[1][0]):
        try:
            fields = formatting(slide, formats)
        except format_diff.AmbiguousShapeID as error:
            review.append((n, str(error)))
            pages[n-1] = dict(id=sid, _parts=page_stamp(slide, order, page_books))
            continue
        page = dict(id=sid, hidden=slide.element.get("show") in ("false", "0", "off"),
                    objects=[describe(s, connectors=False) for s in slide.shapes], notes=None,
                    formats=fields, theme=theme(slide, themes),
                    inherited=list(inherited(slide, layers, order, n, review)),
                    connectors=[(s.shape_id, connector_info(s.element))
                                for s in shapes(slide.shapes) if s.element.tag == P+"cxnSp"],
                    layout=layouts.get(slide.slide_layout.part), animations=timeline(slide.element),
                    transitions=[signature(t) for t in slide.element.findall(P+"transition")],
                    table_borders=[table_borders(t) for t in slide.element.iter(A+"tbl")], table_grid={},
                    charts=[], chart_sources=[], chart_titles=[], workbooks={}, images={}, _books={}, _points={},
                    chart_labels={}, object_parts={}, _diagram_nodes={}, _declared_charts={}, _declared_labels={})
        if page["layout"] is None:
            review.append((n, "layout outside slide masters"))
        review.extend((n, issue) for issue in data_issues(page["objects"]))
        parts = [slide]
        if slide.has_notes_slide:
            notes = slide.notes_slide
            parts.append(notes)
            page["notes"] = (notes_parts.setdefault(notes.part, sid), note_content(notes, master_index))
        page["links"] = [links(p, order) for p in parts]
        page["alternate_content"] = {p.element.tag: items for p in parts if (items := alternatives(p.element))}
        page["numbers"] = [[f.findtext(A+"t") for f in p.element.iter(A+"fld")
                            if f.get("type", "").lower() == "slidenum"] for p in parts]
        for owner in parts:
            layer = "slide" if owner is slide else "notes"
            page["object_parts"].update(object_parts(owner, layer, payloads, page["_diagram_nodes"]))
            for blip in owner.element.iter(A+"blip"):
                image = image_ref(owner.part, blip)
                if image.part is None or image.linked:
                    review.append((n, "missing or linked image"))
                if image.part is not None:
                    asset_diff.image_stamp(page["images"], layer, owner.part, blip, image.part)
        for shape in shapes(slide.shapes):
            if shape.has_table:
                page["table_grid"].update(asset_diff.table_grid(shape))
            if not shape.has_chart:
                continue
            chart = shape.chart.part
            owner = sid, shape.shape_id
            if shape.shape_id in page["_books"]:
                review.append((n, "duplicate chart shape ID"))
            fields = format_diff.chart_fields(chart._element, shape.shape_id)
            if not raw_formats:
                page["_declared_charts"].update(fields)
                fields = format_diff.effective_chart_fields(chart._element, shape.shape_id, fields)
            page["formats"].update(fields)
            active, declared = asset_diff.labels(chart._element, shape.shape_id)
            page["chart_labels"].update(declared if raw_formats else active)
            page["_declared_labels"].update(declared)
            page["_points"].update(asset_diff.points(chart._element, shape.shape_id))
            page["charts"].append(charts.setdefault(chart, owner))
            page["chart_sources"].append(list(chart_sources(chart)))
            page["chart_titles"].append(["".join(t.text or "" for t in title.iter(A+"t", C+"v"))
                                         for title in chart._element.iter(C+"title")])
            book = chart.chart_workbook.xlsx_part
            if book is None:
                review.append((n, "no embedded workbook"))
            else:
                if book not in books:
                    books[book] = (owner, sha256(book.blob).digest())
                page["workbooks"][shape.shape_id] = books[book]
                page["_books"][shape.shape_id] = book.blob
        for item in partial_content(slide.element):
            review.append((n, item["kind"]))
        pages[n-1] = page
    info["slides"] = len(pages)
    return info, pages, review, len(books.keys() | page_books)


def compare(original, saved, *, raw_formats=False):
    a, left, notes_a, books_a = snapshot(original, raw_formats=raw_formats)
    b, right, notes_b, books_b = snapshot(saved, raw_formats=raw_formats)
    changes = [["deck", key] for key in a if a[key] != b[key]]
    old = {p["id"]: n for n, p in enumerate(left, 1)}
    new = {p["id"]: n for n, p in enumerate(right, 1)}
    report = dict(slides=[len(left), len(right)], workbooks=[books_a, books_b], changes=changes)
    master_changes(report, a["notes_master"], b["notes_master"])
    if [k for k in old if k in new] != [k for k in new if k in old]:
        changes.append(["deck", "order"])
        report["moves"] = [[old[k], n] for k, n in new.items() if k in old and old[k] != n]
    changes.extend([n, "removed"] for k, n in old.items() if k not in new)
    for k, n in new.items():
        if k not in old:
            changes.append([n, "added"])
            continue
        before, after = left[old[k]-1], right[n-1]
        if "_parts" in before or "_parts" in after:
            report.setdefault("page_only", []).append(n)
            if "_parts" not in before or "_parts" not in after:
                changes.append([n, "shape_ids"])
            elif before["_parts"] != after["_parts"]:
                changes.append([n, "page_parts"])
            continue
        asset_diff.locate(report, n, before, after, raw_formats=raw_formats)
        for field in before:
            if field.startswith("_"):
                continue
            if field != "formats":
                if before[field] != after[field] or field == "objects" and before["_points"] != after["_points"]:
                    changes.append([n, field])
                continue
            chart_change = False
            for item in format_diff.differences(before[field], after[field]):
                chart_change |= item["layer"] == "chart"
                if not changes or changes[-1] != [n, field]:
                    changes.append([n, field])
                format_diff.record(report, "formats", n, item)
            if (not chart_change and before["chart_labels"] == after["chart_labels"]
                    and (before["_declared_charts"] != after["_declared_charts"]
                         or before["_declared_labels"] != after["_declared_labels"])):
                report.setdefault("chart_rewrites", []).append(n)
    previous = {(new[left[n-1]["id"]], issue) for n, issue in notes_a if left[n-1]["id"] in new}
    current = set(notes_b)
    report["review"] = sorted(previous | current)
    if report["review"]:
        report["review_delta"] = dict(both=len(previous & current), only_before=sorted(previous - current),
                                      only_after=sorted(current - previous))
    if not left and not right:
        report["review"].append(["deck", "no slides; inspect template parts separately"])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("saved", type=Path)
    parser.add_argument("--raw-formats", action="store_true", help="include native chart style and empty string rewrites")
    args = parser.parse_args()
    try:
        if args.original.samefile(args.saved):
            raise ValueError("supply the original and a separate native resave")
        report = compare(args.original, args.saved, raw_formats=args.raw_formats)
    except (BadZipFile, KeyError, OSError, ValueError, ET.XMLSyntaxError) as exc:
        raise SystemExit(str(exc)) from None
    print(json.dumps(report, ensure_ascii=False))
    if report["changes"] or report["review"]:
        raise SystemExit(1)
