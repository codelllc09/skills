"""Create one independent Word numbering instance for a selected range."""
from lxml import etree as ET

from formatting import W, field_paragraphs, put, related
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


def apply(parts, args):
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
    levels = [int(v) for v in args.levels.split(",")] if args.levels is not None else [1]*len(selected)
    abstract = definition(0, args.preset)
    count = len(abstract.findall(W+"lvl"))
    if len(levels) != len(selected) or any(n < 1 or n > count for n in levels):
        raise ValueError(f"expected one level (1 to {count}) per paragraph")
    if any(r.get("Type", "").endswith("/numbering") for r in parts.rels):
        path = related(parts.package, "numbering")
        root = xml(parts.package, path)
        if root.tag != W+"numbering":
            raise ValueError("invalid numbering part")
        parts.changes[path] = root
    else:
        root = ET.Element(W+"numbering", nsmap={"w": W[1:-1]})
        path = "word/numbering.xml"
        parts.create(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml", root)
        parts.link("numbering", path)
    key = max([-1]+[int(n.get(W+"abstractNumId")) for n in root.findall(W+"abstractNum")])+1
    num = max([0]+[int(n.get(W+"numId")) for n in root.findall(W+"num")])+1
    abstract.set(W+"abstractNumId", str(key))
    position = next((i for i, n in enumerate(root) if n.tag in (W+"num", W+"numIdMacAtCleanup")), len(root))
    root.insert(position, abstract)
    instance = ET.Element(W+"num", {W+"numId": str(num)})
    ET.SubElement(instance, W+"abstractNumId", {W+"val": str(key)})
    cleanup = root.find(W+"numIdMacAtCleanup")
    root.insert(root.index(cleanup) if cleanup is not None else len(root), instance)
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
