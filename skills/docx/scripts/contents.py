"""Insert, locate and remove native tables of contents without replacing the body."""
import argparse
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

from format_checks import fields
from formatting import field_paragraphs, related
from native import Parts, control_id, element, paragraph, unique, words
from package_io import save, xml
from review import W, text
from sections import field_runs, require_untracked, settings


def directories(doc):
    return [field for field in fields(doc) if field.kind == "TOC" and not field.depth]


def ancestor(node, local):
    return next(node.iterancestors(W+local), None)


def heading_level(p, styles):
    """Resolve a direct outline level or follow a paragraph style's basedOn chain."""
    level = p.find(W+"pPr/"+W+"outlineLvl")
    style = p.find(W+"pPr/"+W+"pStyle")
    seen = set()
    while level is None and style is not None:
        key = style.get(W+"val")
        if key in seen:
            raise ValueError("cyclic heading style")
        seen.add(key)
        definition = styles.get(key)
        if definition is None:
            match = re.fullmatch(r"Heading([1-9])", key or "", re.I)
            return int(match[1]) if match else None
        level = definition.find(W+"pPr/"+W+"outlineLvl")
        name = definition.find(W+"name")
        if level is None and name is not None:
            match = re.fullmatch(r"heading\s*([1-9])", name.get(W+"val", ""), re.I)
            if match:
                return int(match[1])
        style = definition.find(W+"basedOn")
    if level is not None:
        n = int(level.get(W+"val", ""))
        if 0 <= n <= 8:
            return n+1


def headings(parts, depth, styles):
    protected = set(field_paragraphs(parts.doc))
    taken = {b.get(W+"name", "").casefold() for b in parts.doc.iter(W+"bookmarkStart")}
    key = unique(parts.doc, "bookmarkStart")
    serial = 1
    for p in parts.doc.findall(W+"body/"+W+"p"):
        level = heading_level(p, styles)
        if not level or level > depth:
            continue
        if p in protected or next(p.iter(W+"del", W+"ins", W+"moveFrom", W+"moveTo", W+"sdt",
                                         W+"pPrChange", W+"txbxContent", W+"fldSimple"), None) is not None:
            raise ValueError("resolve fields, controls or revisions in headings first")
        label = " ".join(text(p).split())
        if not label:
            continue
        while f"_toc{serial}" in taken:
            serial += 1
        name = f"_Toc{serial}"
        serial += 1
        before = int(p.find(W+"pPr") is not None)
        p.insert(before, ET.Element(W+"bookmarkStart", {W+"id": str(key), W+"name": name}))
        element(p, "bookmarkEnd", id=key)
        key += 1
        yield level, name, label


def column_width(p):
    sibling = p
    while sibling is not None:
        section = sibling if sibling.tag == W+"sectPr" else sibling.find(W+"pPr/"+W+"sectPr")
        if section is None:
            sibling = sibling.getnext()
            continue
        size, margin = section.find(W+"pgSz"), section.find(W+"pgMar")
        cols = section.find(W+"cols")
        if cols is not None and (cols.get(W+"num", "1") != "1" or len(cols) > 1):
            return None
        if size is None or margin is None:
            return None
        try:
            width = int(size.get(W+"w", "")) - sum(int(margin.get(W+n, "0")) for n in ("left", "right", "gutter"))
            return width if width > 0 else None
        except ValueError:
            return None


def title_style(parts, path, root, styles):
    """Use the built-in title style even when the template has not materialized it yet."""
    for key, definition in styles.items():
        name = definition.find(W+"name")
        if key == "TOCHeading" or (name is not None and name.get(W+"val", "").casefold() == "toc heading"):
            return key
    if any(e.get(W+"styleId") == "TOCHeading" for e in root.findall(W+"style")):
        raise ValueError("TOCHeading is not a paragraph style")
    style = element(root, "style", type="paragraph", styleId="TOCHeading")
    element(style, "name", val="TOC Heading")
    if "Heading1" in styles:
        element(style, "basedOn", val="Heading1")
    if "Normal" in styles:
        element(style, "next", val="Normal")
    element(element(style, "pPr"), "outlineLvl", val=9)
    if "Heading1" not in styles:
        font = element(style, "rPr")
        element(font, "b")
        element(font, "sz", val=32)
    parts.changes[path] = root
    return "TOCHeading"


def add(parts, args):
    if directories(parts.doc):
        raise ValueError("document already contains a TOC, update it in Word or select one to remove")
    if any(c in args.title for c in "\r\n\t"):
        raise ValueError("choose a single-line title")
    anchor = paragraph(parts.doc, args.paragraph)
    path = related(parts.package, "styles")
    root = xml(parts.package, path)
    styles = {s.get(W+"styleId"): s for s in root.findall(W+"style") if s.get(W+"type") == "paragraph"}
    entries = list(headings(parts, args.depth, styles))
    if not entries:
        raise ValueError("no top-level heading paragraphs found at the requested levels")
    control = ET.Element(W+"sdt")
    props = element(control, "sdtPr")
    element(props, "id", val=control_id(parts.doc))
    gallery = element(props, "docPartObj")
    element(gallery, "docPartGallery", val="Table of Contents")
    element(gallery, "docPartUnique")
    content = element(control, "sdtContent")
    if args.title:
        title = element(content, "p")
        props = element(title, "pPr")
        element(props, "pStyle", val=title_style(parts, path, root, styles))
        element(props, "keepNext")
        element(props, "outlineLvl", val=9)
        words(title, args.title)
    width = column_width(anchor)
    runs = field_runs(r'TOC \o "1-'+str(args.depth)+r'" \h \z \u')
    for index, (level, name, label) in enumerate(entries):
        p = element(content, "p")
        props = element(p, "pPr")
        if "TOC"+str(level) in styles:
            element(props, "pStyle", val="TOC"+str(level))
        if width:
            element(element(props, "tabs"), "tab", val="right", leader="dot", pos=width)
        if level > 1 and "TOC"+str(level) not in styles:
            element(props, "ind", left=360*(level-1))
        if not index:
            p.extend(runs[:3])
        link = element(p, "hyperlink", anchor=name, history=1)
        words(link, label)
        element(element(link, "r"), "tab")
        link.extend(field_runs("PAGEREF "+name+r" \h"))
        if index == len(entries)-1:
            p.append(runs[-1])
    anchor.addprevious(control)
    return {"entries": len(entries), "needs_pagination": True}


def remove(parts, field):
    """Delete only a standalone TOC, preserving neighboring paragraphs, fields and sections."""
    if re.search(r"\\[acf]\b", field.code, re.I):
        raise ValueError("refusing to remove a caption or custom table")
    first, last = ancestor(field.start, "p"), ancestor(field.end, "p")
    if first is None or last is None or first.getparent() is not last.getparent():
        raise ValueError("expected a contiguous table of contents")
    parent = first.getparent()
    rows = parent[parent.index(first):parent.index(last)+1]
    if not rows or any(p.tag != W+"p" for p in rows):
        raise ValueError("non-paragraph content in table")
    for marker, p, front in ((field.start, first, True), (field.end, last, False)):
        run = marker if marker.tag == W+"fldSimple" else marker.getparent()
        if run.getparent() is not p:
            raise ValueError("nonstandard TOC boundary")
        outside = list(run.itersiblings(preceding=front))
        if run is not marker:
            outside += list(marker.itersiblings(preceding=front))
        if any(n.tag not in {W+"pPr", W+"rPr"} for n in outside):
            raise ValueError("TOC shares a paragraph with other content")
    block = None
    if parent.tag == W+"sdtContent":
        block = parent.getparent()
        name = block.find(W+"sdtPr/"+W+"docPartObj/"+W+"docPartGallery")
        prefix = parent[:parent.index(first)]
        if (block.getparent().tag != W+"body" or name is None or name.get(W+"val") != "Table of Contents"
                or last.getnext() is not None or len(prefix) > 1 or prefix and prefix[0].tag != W+"p"
                or next(block.iter(W+"lock", W+"dataBinding"), None) is not None):
            raise ValueError("expected a dedicated, unlocked table-of-contents control")
        if prefix:
            tag = prefix[0].find(W+"pPr/"+W+"pStyle")
            key = tag.get(W+"val") if tag is not None else None
            styles = xml(parts.package, related(parts.package, "styles"))
            if not any(s.get(W+"styleId") == key and s.get(W+"type") == "paragraph" and
                       (key == "TOCHeading" or (s.find(W+"name") is not None and
                        s.find(W+"name").get(W+"val", "").casefold() == "toc heading"))
                       for s in styles.findall(W+"style")) or any(fields(prefix[0])):
                raise ValueError("unrecognized text before TOC field")
        rows = list(parent)
    elif parent.tag != W+"body":
        raise ValueError("unsupported table-of-contents container")
    protected = ("sectPr", "bookmarkStart", "bookmarkEnd", "ins", "del", "moveFrom", "moveTo", "drawing",
                 "pict", "object", "sdt", "commentRangeStart", "commentRangeEnd", "commentReference",
                 "footnoteReference", "endnoteReference", "pPrChange")
    if any(next(p.iter(*(W+k for k in protected)), None) is not None for p in rows):
        raise ValueError("protected content in TOC")
    if block is not None:
        block.getparent().remove(block)
    else:
        for row in rows:
            parent.remove(row)
    return {"removed_paragraphs": len(rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("list", "add", "remove"):
        cmd = commands.add_parser(name)
        cmd.add_argument("source", type=Path)
        if name == "list":
            continue
        cmd.add_argument("output", type=Path)
        if name == "add":
            cmd.add_argument("paragraph", type=int, help="insert before this top-level paragraph")
            cmd.add_argument("--title", default="目录")
            cmd.add_argument("--depth", choices=range(1, 10), type=int, default=3)
        else:
            cmd.add_argument("--index", type=int)
    args = parser.parse_args()
    with ZipFile(args.source) as z:
        parts = Parts(z)
        if args.action == "list":
            pos = {p: i for i, p in enumerate(parts.doc.iter(W+"p"), 1)}
            for i, field in enumerate(directories(parts.doc), 1):
                print(json.dumps(dict(index=i, start=pos.get(ancestor(field.start, "p")),
                                      end=pos.get(ancestor(field.end, "p")), code=field.code), ensure_ascii=False))
            return
        require_untracked(settings(parts)[1])
        if args.action == "add":
            result = add(parts, args)
        else:
            found = directories(parts.doc)
            index = args.index if args.index is not None else 1
            if not 1 <= index <= len(found) or args.index is None and len(found) != 1:
                raise ValueError("select a unique TOC with --index")
            result = remove(parts, found[index-1])
        save(z, args.output, parts.changes)
        print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, BadZipFile, ET.XMLSyntaxError, OSError) as exc:
        raise SystemExit(str(exc)) from None
