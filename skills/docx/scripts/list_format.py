"""Apply a new list, continue an existing list, or reuse its formatting with independent counters."""
from copy import deepcopy

from lxml import etree as ET

from formatting import W, field_paragraphs, list_definition, put, related
from package_io import xml

BULLETS = {"check": "✓", "circle": "○", "disc": "•", "square": "■"}
SINGLE = {
    "decimal": ("decimal", "%1."), "paren": ("decimal", "%1)"),
    "letter": ("upperLetter", "%1."), "roman": ("upperRoman", "%1."),
}
MULTI = {
    "article": [("upperRoman", "Article %1."), ("decimalZero", "Section %1.%2"), ("lowerLetter", "(%3)")],
    "outline": [("decimal", "%1."), ("decimal", "%1.%2."), ("decimal", "%1.%2.%3.")],
    "nested": [("decimal", "%1)"), ("lowerLetter", "%2)"), ("lowerRoman", "%3)")],
    "mixed": [("decimal", "%1."), ("lowerLetter", "%2."), ("lowerRoman", "%3.")],
}
PRESETS = [*BULLETS, *SINGLE, *MULTI]


def definition(key, preset):
    node = ET.Element(W+"abstractNum", {W+"abstractNumId": str(key)})
    if preset in BULLETS:
        levels = [("bullet", BULLETS[preset])]*3
        if preset == "disc":
            levels[1:] = [("bullet", BULLETS["circle"]), ("bullet", BULLETS["square"])]
    elif preset in SINGLE:
        levels = [SINGLE[preset]]
    else:
        levels = MULTI[preset]
    kind = "multilevel" if len(levels) > 1 else "singleLevel"
    ET.SubElement(node, W+"multiLevelType", {W+"val": kind})
    for i, (fmt, label) in enumerate(levels):
        level = ET.SubElement(node, W+"lvl", {W+"ilvl": str(i)})
        for name, value in (("start", "1"), ("numFmt", fmt), ("lvlText", label), ("lvlJc", "left")):
            if preset == "article" and i == 1 and name == "lvlText":
                ET.SubElement(level, W+"isLgl")
            ET.SubElement(level, W+name, {W+"val": value})
        props = ET.SubElement(level, W+"pPr")
        left = (i+1)*720 + (720 if preset == "article" else 0)
        hanging = 720 if preset == "outline" else 360
        if preset == "article" and i < 2:
            hanging = 1440
        ET.SubElement(put(props, "tabs"), W+"tab", {W+"val": "num", W+"pos": str(left)})
        put(props, "ind", left=left, hanging=hanging)
        if fmt == "bullet":
            style = ET.SubElement(level, W+"rPr")
            put(style, "rFonts", ascii="Segoe UI Symbol", hAnsi="Segoe UI Symbol", hint="default")
    return node


def from_indents(paragraphs):
    """Rank direct paragraph indents, rejecting mixed sources or skipped levels."""
    distances = []
    for p in paragraphs:
        props = p.find(W+"pPr")
        distance = 0
        if props is not None:
            if any(props.find(W+n) is not None for n in ("numPr", "pStyle", "bidi", "tabs")):
                raise ValueError("styled or numbered paragraphs need explicit --levels")
            ind = props.find(W+"ind")
            if ind is not None:
                if any(ind.get(W+k) is not None for k in ("leftChars", "startChars", "firstLine",
                                                          "firstLineChars", "hanging", "hangingChars")):
                    raise ValueError("use --levels for character-based or first-line indentation")
                values = {int(ind.get(W+k)) for k in ("left", "start") if ind.get(W+k) is not None}
                if len(values) > 1 or any(v < 0 for v in values):
                    raise ValueError("ambiguous paragraph indentation")
                distance = next(iter(values), 0)
        distances.append(distance)
    rank = {value: i for i, value in enumerate(sorted(set(distances)), 1)}
    levels = [rank[v] for v in distances]
    if levels[0] != 1 or any(b > a+1 for a, b in zip(levels, levels[1:])):
        raise ValueError("indentation skips a parent level; specify --levels")
    return levels


def reference(parts, paragraph, numbering):
    """Resolve direct numbering or a paragraph style's numId and matching level."""
    if paragraph.getparent().tag != W+"body" or next(paragraph.iter(W+"pPrChange", W+"numberingChange"), None) is not None:
        raise ValueError("choose an unrevised source paragraph in the body")
    props = paragraph.find(W+"pPr")
    explicit = paragraph.find(W+"pPr/"+W+"numPr/"+W+"ilvl")
    styles = None
    chain = []
    while True:
        if props is not None:
            ids = props.findall(W+"numPr/"+W+"numId")
            if len(ids) > 1 or props.find(W+"numPr/"+W+"ins") is not None:
                raise ValueError("ambiguous or revised list source")
            if ids:
                number = ids[0].get(W+"val")
                break
        if styles is None:
            styles = xml(parts.package, related(parts.package, "styles"))
            link = paragraph.find(W+"pPr/"+W+"pStyle")
        else:
            link = style.find(W+"basedOn")
        name = link.get(W+"val") if link is not None else None
        if not name or name in chain:
            raise ValueError("no unambiguous list on the source paragraph")
        matches = [s for s in styles.findall(W+"style")
                   if s.get(W+"styleId") == name and s.get(W+"type") == "paragraph"]
        if len(matches) != 1:
            raise ValueError("missing or ambiguous list style")
        style = matches[0]
        props = style.find(W+"pPr")
        chain.append(name)
    if not number or int(number) <= 0:
        raise ValueError("source paragraph has numbering disabled")
    instance, levels = list_definition(numbering, number)
    if explicit is not None:
        level = int(explicit.get(W+"val", ""))+1
    elif chain:
        # In a style, the abstract level's pStyle takes precedence over the style's ilvl.
        matched = [index for name in chain for index, lvl in levels.items()
                   if any(p.get(W+"val") == name for p in lvl.findall(W+"pStyle"))]
        if len(matched) != 1:
            raise ValueError("no unique list level for paragraph style")
        level = matched[0]
    else:
        level = 1
    if level not in levels:
        raise ValueError("missing source list level")
    return instance, levels, level


def start_at(instance, level, value):
    if value < 0:
        raise ValueError("choose a non-negative list start")
    index = str(level-1)
    override = next((n for n in instance.findall(W+"lvlOverride") if n.get(W+"ilvl") == index), None)
    if override is None:
        override = ET.SubElement(instance, W+"lvlOverride", {W+"ilvl": index})
    starts = override.findall(W+"startOverride")
    if len(starts) > 1:
        raise ValueError("ambiguous list start")
    if not starts:
        override.insert(0, ET.Element(W+"startOverride"))
    override.find(W+"startOverride").set(W+"val", str(value))


def apply(parts, args):
    from sections import require_untracked, settings
    require_untracked(settings(parts)[1])
    end = args.through if args.through is not None else args.paragraph
    ps = list(parts.doc.iter(W+"p"))
    if not 1 <= args.paragraph <= end <= len(ps):
        raise ValueError("invalid paragraph range")
    selected = ps[args.paragraph-1:end]
    if (set(selected).intersection(field_paragraphs(parts.doc)) or
            any(p.getparent().tag != W+"body" or p.find(W+"pPr/"+W+"pPrChange") is not None
            or p.find(W+"pPr/"+W+"sectPr") is not None or next(p.iter(W+"numberingChange"), None) is not None
            for p in selected) or any(p.getnext() is not q for p, q in zip(selected, selected[1:]))):
        raise ValueError("select contiguous, unrevised body paragraphs in one section")
    continuing = args.continue_from is not None
    source = args.continue_from if continuing else args.like
    if (source is None) == (args.preset is None):
        raise ValueError("choose exactly one preset, --like or --continue-from")
    if continuing and (source >= args.paragraph or args.start is not None):
        raise ValueError("continue from an earlier item without resetting the counter")
    if source is not None and not 1 <= source <= len(ps):
        raise ValueError("invalid source paragraph")
    if any(r.get("Type", "").endswith("/numbering") for r in parts.rels):
        path = related(parts.package, "numbering")
        root = xml(parts.package, path)
        if root.tag != W+"numbering":
            raise ValueError("invalid numbering part")
        if not continuing:
            parts.changes[path] = root
    else:
        if source is not None:
            raise ValueError("missing numbering part")
        root = ET.Element(W+"numbering", nsmap={"w": W[1:-1]})
        path = "word/numbering.xml"
        parts.create(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml", root)
        parts.link("numbering", path)
    if source is not None:
        instance, allowed, default = reference(parts, ps[source-1], root)
    if not continuing:
        key = max([-1]+[int(n.get(W+"abstractNumId")) for n in root.findall(W+"abstractNum")])+1
        if source is not None:
            # A new num alone can still continue another list in desktop Word.
            instance = deepcopy(instance)
            ref = instance.find(W+"abstractNumId")
            abstract = deepcopy(next(n for n in root.findall(W+"abstractNum")
                                     if n.get(W+"abstractNumId") == ref.get(W+"val")))
            abstract.set(W+"abstractNumId", str(key))
            for node in list(abstract):
                if node.tag in (W+"nsid", W+"styleLink"):
                    abstract.remove(node)
            ref.set(W+"val", str(key))
        else:
            abstract = definition(key, args.preset)
            instance = ET.Element(W+"num")
            ET.SubElement(instance, W+"abstractNumId", {W+"val": str(key)})
            allowed = {i: lvl for i, lvl in enumerate(abstract.findall(W+"lvl"), 1)}
            default = 1
        position = next((i for i, n in enumerate(root) if n.tag in (W+"num", W+"numIdMacAtCleanup")), len(root))
        root.insert(position, abstract)
    if args.from_indents:
        levels = from_indents(selected)
    else:
        levels = [int(v) for v in args.levels.split(",")] if args.levels is not None else [default]*len(selected)
    if len(levels) != len(selected) or any(n not in allowed for n in levels):
        raise ValueError(f"expected one defined level per paragraph from {sorted(allowed)}")
    if not continuing:
        num = max([0]+[int(n.get(W+"numId")) for n in root.findall(W+"num")])+1
        instance.set(W+"numId", str(num))
        if args.start is not None:
            fmt = allowed[levels[0]].find(W+"numFmt")
            if fmt is None or fmt.get(W+"val") in ("bullet", "none"):
                raise ValueError("use --start only with numbered levels")
            start_at(instance, levels[0], args.start)
        cleanup = root.find(W+"numIdMacAtCleanup")
        root.insert(root.index(cleanup) if cleanup is not None else len(root), instance)
    else:
        num = int(instance.get(W+"numId"))
    for p, level in zip(selected, levels):
        props = put(p, "pPr")
        pr = put(props, "numPr")
        if pr.find(W+"ins") is not None:
            raise ValueError("resolve numbering revisions first")
        put(pr, "ilvl", val=level-1)
        put(pr, "numId", val=num)
        ind = props.find(W+"ind")
        if ind is not None:
            for k in ("left", "leftChars", "start", "startChars", "firstLine", "firstLineChars", "hanging", "hangingChars"):
                ind.attrib.pop(W+k, None)
            if not ind.attrib:
                props.remove(ind)
    return {"numId": num, "paragraphs": len(selected)}
