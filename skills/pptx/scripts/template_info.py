"""Read template layers or sample style declarations without copying slide content."""
from collections import Counter, defaultdict
from functools import lru_cache
from typing import NamedTuple

from font_usage import linked, theme_face
from format_checks import A, P, partial_content, unsigned
from package_io import RID, parse

SVG = "{http://schemas.microsoft.com/office/drawing/2016/SVG/main}svgBlip"


class ImageRef(NamedTuple):
    part: object
    linked: bool

    @property
    def name(self):
        return part_name(self.part) if self.part else "linked or missing"


def image_ref(part, blip):
    """Office may store only the vector original or also a raster fallback."""
    nodes = [*blip.iter(SVG), blip]
    linked = any(node.get(RID+"link") for node in nodes)
    for node in nodes:
        rel = part.rels.get(node.get(RID+"embed"))
        if rel is not None and not rel.is_external and rel.reltype.endswith("/image"):
            return ImageRef(rel.target_part, linked)
    return ImageRef(None, linked)


def background(slide, layout):
    # A page-level solid background replaces, rather than overlays, a parent picture.
    for kind, owner in (("slide", slide), ("layout", layout), ("master", layout.slide_master)):
        if owner is None:
            continue
        bg = owner.element.find(P+"cSld/"+P+"bg")
        if bg is not None:
            return kind, owner, bg
    return None, None, None


@lru_cache(maxsize=16)
def theme_fills(part):
    return parse(part.blob).find(".//"+A+"fmtScheme")


def background_image(slide, layout):
    kind, owner, bg = background(slide, layout)
    if bg is None:
        return None, None
    blip = bg.find(P+"bgPr/"+A+"blipFill/"+A+"blip")
    if blip is not None:
        return kind, image_ref(owner.part, blip)
    # A style matrix reference belongs to the theme part, including its image links.
    ref = bg.find(P+"bgRef")
    idx = unsigned(ref.get("idx")) if ref is not None else None
    if not idx or idx == 1000:
        return None, None
    tag, index = ("fillStyleLst", idx-1) if idx < 1000 else ("bgFillStyleLst", idx-1001)
    for layer in (slide, layout, layout.slide_master):
        if layer is None:
            continue
        for rel in layer.part.rels.values():
            if rel.is_external or not rel.reltype.endswith(("/themeOverride", "/theme")):
                continue
            matrix = theme_fills(rel.target_part)
            fills = matrix.find(A+tag) if matrix is not None else None
            if fills is None:
                continue
            if index < len(fills) and fills[index].tag == A+"blipFill":
                blip = fills[index].find(A+"blip")
                if blip is not None:
                    return kind, image_ref(rel.target_part, blip)
            return None, None
    return None, None


def background_layers(slide):
    """A slide can suppress both layers, a layout only its parent master."""
    if slide.element.get("showMasterSp") in ("0", "false", "off"):
        return ()
    layout = slide.slide_layout
    if layout.element.get("showMasterSp") in ("0", "false", "off"):
        return (layout,)
    return layout.slide_master, layout


def visible_shapes(shapes):
    for shape in shapes:
        meta = shape.element.find("./*/"+P+"cNvPr")
        if meta is not None and meta.get("hidden") in ("1", "true", "on"):
            continue
        if shape.element.tag == P+"grpSp":
            yield from visible_shapes(shape.shapes)
        else:
            yield shape


def fixed_content(layer):
    """Skip placeholder prompts, including date and page-number examples."""
    for shape in visible_shapes(layer.shapes):
        if shape.is_placeholder:
            continue
        text = shape.text if shape.has_text_frame else ""
        if shape.has_table:
            text = "\n".join(cell.text for cell in shape.table.iter_cells())
        images = [image_ref(layer.part, b) for b in shape.element.iter(A+"blip")]
        if text.strip() or images:
            yield shape.shape_id, text, images


def part_name(part):
    return str(part.partname).lstrip("/")


def layer_info(layer, include):
    result = dict(part=part_name(layer.part), name=layer.name)
    if not include:
        result["suppressed"] = True
        return result
    if partial := list(partial_content(layer.element)):
        result["partial"] = partial
    fixed = []
    for sid, text, images in fixed_content(layer):
        item = dict(id=sid)
        if text.strip():
            item["text"] = text
        if len(images) == 1:
            item["image"] = images[0].name
        elif images:
            item["images"] = [im.name for im in images]
        if any(im.linked and im.part for im in images):
            item["linked"] = True
        fixed.append(item)
    if fixed:
        result["fixed"] = fixed
    return result


def placeholder(shape):
    ph = shape.element.find("./*/"+P+"nvPr/"+P+"ph")
    return dict(idx=shape.placeholder_format.idx, type=ph.get("type", "obj"))


def slots(layout, slide):
    rows = [placeholder(shape) for shape in layout.placeholders]
    indices = Counter(row["idx"] for row in rows)
    matching = defaultdict(list)
    local = []
    for shape in slide.placeholders if slide is not None else ():
        idx = shape.placeholder_format.idx
        if idx in indices:
            matching[idx].append(shape.shape_id)
        else:
            local.append(dict(id=shape.shape_id, **placeholder(shape)))
    for shape, row in zip(layout.placeholders, rows):
        idx = row["idx"]
        row["slide_ids"] = matching[idx]
        if indices[idx] > 1 or len(matching[idx]) > 1:
            row["ambiguous"] = True
        # Not every placeholder type has a corresponding master placeholder.
        try:
            dims = shape.left, shape.top, shape.width, shape.height
        except (KeyError, ValueError):
            continue
        if None not in dims:
            row["xywh"] = [round(v / 914400, 4) for v in dims]
    return dict(slots=rows, slide_only=local)


def template(deck, pages, single, layout_part=None):
    slide = pages[0][1] if single else None
    active = background_layers(slide) if single else ()
    usage = defaultdict(list)
    backgrounds = defaultdict(list)
    for n, page in pages:
        usage[page.slide_layout.part].append(n)
        if layout_part is not None:
            continue
        kind, image = background_image(page, page.slide_layout)
        if kind:
            backgrounds[kind, image].append(n)
    masters = []
    for master in ([slide.slide_layout.slide_master] if single else deck.slide_masters):
        layouts = []
        for layout in ([slide.slide_layout] if single else master.slide_layouts):
            if layout_part is not None and part_name(layout.part) != layout_part:
                continue
            row = layer_info(layout, not single or layout in active)
            if layout.element.get("type"):
                row["type"] = layout.element.get("type")
            row["slides"] = usage[layout.part]
            if single or layout_part is not None:
                row.update(slots(layout, slide))
            else:
                row["slots"] = dict(Counter(placeholder(s)["type"] for s in layout.placeholders))
            if layout.element.get("showMasterSp") in ("0", "false", "off"):
                row["hide_master"] = True
            if layout_part is not None:
                kind, image = background_image(None, layout)
                if kind:
                    backgrounds[kind, image] = []
            layouts.append(row)
        if layout_part is not None and not layouts:
            continue
        include = master in active if single else layout_part is None or not layouts[0].get("hide_master")
        masters.append(dict(layer_info(master, include), layouts=layouts))
    if layout_part is not None and len(masters) != 1:
        raise ValueError("expected a unique layout part from --template")
    images = [dict(layer=k, image=im.name, slides=indices, **({"linked": True} if im.linked else {}))
              for (k, im), indices in backgrounds.items()]
    if layout_part is not None:
        return dict(masters=masters, background_images=images)
    return dict(masters=masters, background_images=images,
                hidden=[n for n, p in pages if p.element.get("show") in ("0", "false", "off")],
                hide_background_graphics=[n for n, p in pages if not background_layers(p)])


def theme_info(root):
    if root is None:
        return {}
    result = {}
    palette = root.find(".//"+A+"clrScheme")
    if palette is not None:
        colors = {}
        for slot in palette:
            if not isinstance(slot.tag, str):
                continue
            for node in slot:
                if node.tag in (A+"srgbClr", A+"sysClr"):
                    value = node.get("val" if node.tag == A+"srgbClr" else "lastClr")
                    if value:
                        colors[slot.tag[len(A):]] = value
        result["colors"] = colors
    if root.find(".//"+A+"fontScheme") is not None:
        for group, code in (("major", "+mj"), ("minor", "+mn")):
            result[group] = {key: family for key, slot, lang in (
                ("latin", "lt", ""), ("Hans", "ea", "zh-CN"), ("Hant", "ea", "zh-TW"))
                if (family := theme_face(root, code+"-"+slot, lang))}
    return result


def master_defaults(master):
    """Keep first-level master declarations separate from text actually on slides."""
    result = {}
    for role in ("title", "body", "other"):
        props = master.element.find(P+"txStyles/"+P+role+"Style/"+A+"lvl1pPr/"+A+"defRPr")
        if props is None:
            continue
        row = {font.tag[len(A):]: font.get("typeface") for font in props.iterchildren(A+"latin", A+"ea")
               if font.get("typeface")}
        if (size := unsigned(props.get("sz"))) is not None:
            row["size_pt"] = size / 100
        color = props.find(A+"solidFill/"+A+"srgbClr")
        if color is not None and color.get("val"):
            row["text_rgb"] = color.get("val")
        if row:
            result[role] = row
    return result


def style(deck, pages, single):
    """Return declarations, never example text, filenames, notes, or shape names."""
    counts = defaultdict(Counter)
    themes = []
    seen, sampled, backgrounds = set(), set(), set()

    def collect(owner, role):
        if owner.part in seen:
            return
        seen.add(owner.part)
        info = theme_info(linked(owner.part, "theme" if role == "master" else "themeOverride"))
        if role == "master" and (defaults := master_defaults(owner)):
            info["defaults"] = defaults
        if info and (entry := dict(layer=role, **info)) not in themes:
            themes.append(entry)

    def paint(parent, key):
        for node in parent.iterfind(A+"solidFill/"+A+"srgbClr"):
            if node.get("val"):
                counts[key][node.get("val")] += 1

    def sample_background(owner, props):
        if props is not None and owner.part not in backgrounds:
            paint(props, "background_rgb")
            backgrounds.add(owner.part)

    def sample(layer, inherited=False):
        if layer.part in sampled:
            return
        sampled.add(layer.part)
        for shape in visible_shapes(layer.shapes):
            if inherited and shape.is_placeholder:
                continue
            props = shape.element.find(P+"spPr")
            if props is not None:
                paint(props, "fill_rgb")
            for run in shape.element.iter(A+"rPr", A+"defRPr"):
                paint(run, "text_rgb")
                for face in run.iterchildren(A+"latin", A+"ea", A+"cs"):
                    family = face.get("typeface")
                    if family and not family.startswith("+"):
                        counts["fonts"][family] += 1
                size = run.get("sz", "")
                if size.isdecimal() and len(size) <= 6:
                    counts["sizes_pt"][int(size)/100] += 1

    for _, page in pages:
        if not single and page.element.get("show") in ("0", "false", "off"):
            continue
        layout = page.slide_layout
        collect(layout.slide_master, "master")
        collect(layout, "layout")
        collect(page, "slide")
        sample(page)
        _, owner, bg = background(page, layout)
        if bg is not None:
            sample_background(owner, bg.find(P+"bgPr"))
        for layer in background_layers(page):
            sample(layer, inherited=True)
    if not pages:
        for master in deck.slide_masters:
            collect(master, "master")
            sample(master, inherited=True)
            sample_background(master, master.element.find(P+"cSld/"+P+"bg/"+P+"bgPr"))
            for layout in master.slide_layouts:
                collect(layout, "layout")
                sample(layout, inherited=True)
                sample_background(layout, layout.element.find(P+"cSld/"+P+"bg/"+P+"bgPr"))
    return dict(themes=themes, direct={k: dict(v.most_common(8)) for k, v in counts.items()})
