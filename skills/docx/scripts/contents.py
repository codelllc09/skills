"""Insert, locate and remove native tables of contents without replacing the body."""
import argparse
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

from format_checks import Field, fields
from formatting import field_paragraphs, related
from native import (Parts, bookmark_pair, control_ids, element, label_guard, paragraph,
                    placeholder_name, text_slot, unique, words)
from package_io import save, xml
from review import W, text
from sections import field_runs, require_untracked, settings


def directories(doc):
    found = {f.start: f for f in fields(doc) if f.kind == "TOC" and not f.depth}
    for block in doc.findall(W+"body/"+W+"sdt"):
        props = block.find(W+"sdtPr")
        if props is None:
            continue
        tag = props.find(W+"tag")
        gallery = props.find(W+"docPartObj/"+W+"docPartGallery")
        if (tag is not None and tag.get(W+"val") == "ManualTOC" and gallery is not None
                and gallery.get(W+"val") == "Table of Contents"):
            found[block] = Field(block, block, "MANUAL", 0)
    return [found[node] for node in doc.iter() if node in found]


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
    check = label_guard(parts.package)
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
        check(p)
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


def manual_entries(args):
    if args.entries is not None:
        data = json.loads(args.entries.read_text(encoding="utf-8-sig"))
        if not isinstance(data, list) or not data:
            raise ValueError("expected a nonempty array of [level, title, page] rows")
        for row in data:
            if (not isinstance(row, list) or len(row) != 3 or type(row[0]) is not int or not 1 <= row[0] <= 9 or
                    not isinstance(row[1], str) or type(row[2]) not in (str, int) or
                    any(not str(v).strip() or any(c in str(v) for c in "\t\n\r") for v in row[1:])):
                raise ValueError("use levels 1–9, one-line titles and explicit page labels")
        return [(level, str(page), name) for level, name, page in data]
    if not args.prompt.strip() or any(c in args.prompt for c in "\t\n\r"):
        raise ValueError("use a one-line prompt")
    return [(1, "…", args.prompt.replace("{level}", "1"))]


def add(parts, args):
    if directories(parts.doc):
        raise ValueError("document already contains a TOC, update it in Word or select one to remove")
    if any(c in args.title for c in "\r\n\t"):
        raise ValueError("choose a single-line title")
    anchor = paragraph(parts.doc, args.paragraph)
    path = related(parts.package, "styles")
    root = xml(parts.package, path)
    styles = {s.get(W+"styleId"): s for s in root.findall(W+"style") if s.get(W+"type") == "paragraph"}
    manual = args.action == "manual"
    entries = manual_entries(args) if manual else list(headings(parts, args.depth, styles))
    if not entries:
        raise ValueError("no top-level heading paragraphs found at the requested levels")
    control = ET.Element(W+"sdt")
    props = element(control, "sdtPr")
    ids = control_ids(parts)
    if manual:
        element(props, "tag", val="ManualTOC")
    element(props, "id", val=next(ids))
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
    if manual and width is None:
        raise ValueError("use a single column with explicit page size for the manual contents")
    prompts = {}
    runs = [] if manual else field_runs(r'TOC \o "1-'+str(args.depth)+r'" \h \z \u')
    for index, (level, name, label) in enumerate(entries):
        p = element(content, "p")
        props = element(p, "pPr")
        if "TOC"+str(level) in styles:
            element(props, "pStyle", val="TOC"+str(level))
        if width:
            element(element(props, "tabs"), "tab", val="right", leader="dot", pos=width)
        if level > 1 and "TOC"+str(level) not in styles:
            element(props, "ind", left=360*(level-1))
        if manual:
            if args.entries is None:
                for prompt in (label, name):
                    if prompt not in prompts:
                        prompts[prompt] = placeholder_name(parts, prompt)
            text_slot(p, next(ids), label, prompts.get(label))
            element(element(p, "r"), "tab")
            text_slot(p, next(ids), name, prompts.get(name))
            continue
        if not index:
            p.extend(runs[:3])
        link = element(p, "hyperlink", anchor=name, history=1)
        words(link, label)
        element(element(link, "r"), "tab")
        link.extend(field_runs("PAGEREF "+name+r" \h"))
        if index == len(entries)-1:
            p.append(runs[-1])
    anchor.addprevious(control)
    return {"entries": len(entries), "needs_pagination": not manual}


def remove_manual(block):
    content = block.find(W+"sdtContent")
    protected = ("sectPr", "lock", "dataBinding", "bookmarkStart", "bookmarkEnd", "ins", "del", "moveFrom",
                 "moveTo", "drawing", "pict", "object", "commentReference", "commentRangeStart", "commentRangeEnd",
                 "hyperlink", "footnoteReference", "endnoteReference", "rPrChange", "pPrChange")
    if (content is None or not len(content) or any(fields(block))
            or next(block.iter(*(W+n for n in protected)), None) is not None
            or next(block.iter("{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath"), None) is not None
            or any(p.tag != W+"p" for p in content)):
        raise ValueError("unexpected fields, ranges or objects in manual contents")
    for i, p in enumerate(content):
        style = p.find(W+"pPr/"+W+"pStyle")
        if i == 0 and not p.findall(W+"sdt") and style is not None and p.find(W+"pPr/"+W+"outlineLvl") is not None:
            continue
        if ([n.tag for n in p] != [W+"pPr", W+"sdt", W+"r", W+"sdt"] or
                [n.tag for n in p[2] if n.tag != W+"rPr"] != [W+"tab"] or
                len(list(p.iter(W+"sdt"))) != 2 or
                any(n.find(W+"sdtPr/"+W+"text") is None for n in p.findall(W+"sdt"))):
            raise ValueError("expected manual contents entries only")
    block.getparent().remove(block)
    return {"removed_paragraphs": len(content)}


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


def linked_contents(parts, args):
    """Build an editable navigation list without fabricated page numbers."""
    from native import check_name
    check_name(parts.doc, args.bookmark)
    anchor = paragraph(parts.doc, args.paragraph)
    if not args.title.strip() or any(c in args.title+(args.back or "") for c in "\r\n\t"):
        raise ValueError("provide a one-line title and optional return label")
    definitions = xml(parts.package, related(parts.package, "styles"))
    styles = {s.get(W+"styleId"): s for s in definitions.findall(W+"style") if s.get(W+"type") == "paragraph"}
    title = ET.Element(W+"p")
    anchor.addprevious(title)
    key = unique(parts.doc, "bookmarkStart")
    element(title, "bookmarkStart", id=key, name=args.bookmark)
    words(title, args.title)
    element(title, "bookmarkEnd", id=key)
    entries = list(headings(parts, args.depth, styles))
    if not entries:
        raise ValueError("no eligible headings")
    bookmarks = {n.get(W+"name"): n.getparent() for n in parts.doc.iter(W+"bookmarkStart")}
    for level, name, label in entries:
        item = ET.Element(W+"p")
        if level > 1:
            element(element(item, "pPr"), "ind", left=360*(level-1))
        words(element(item, "hyperlink", anchor=name, history=1), label)
        anchor.addprevious(item)
        if args.back:
            p = bookmarks[name]
            words(p, " ")
            words(element(p, "hyperlink", anchor=args.bookmark, history=1), args.back)
    return {"links": len(entries), "backlinks": len(entries) if args.back else 0}


def snapshot(parts, args):
    from review import stories
    from sequences import result_span, update
    checked = set()
    count = 0
    parts.changes = {}
    for path in stories(parts.package):
        root = parts.doc if path == "word/document.xml" else xml(parts.package, path)
        for item in list(fields(root)):
            if item.kind not in ("REF", "PAGEREF"):
                continue
            words = item.code.split()
            if len(words) < 2:
                raise ValueError("invalid reference field")
            key = words[1].strip('"').casefold()
            if args.bookmark and key != args.bookmark.casefold():
                continue
            if key not in checked:
                bookmark_pair(parts.doc, key)
                checked.add(key)
            span = result_span(item)
            value = span[-1].text
            if not value or not value.strip():
                raise ValueError("refresh missing field results first")
            update(item, span, value, True)
            parts.changes[path] = root
            count += 1
    if not count:
        raise ValueError("no matching reference field")
    return {"frozen": count}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("list", "add", "manual", "remove", "links", "snapshot"):
        cmd = commands.add_parser(name)
        cmd.add_argument("source", type=Path)
        if name == "list":
            continue
        cmd.add_argument("output", type=Path)
        if name in ("add", "manual", "links"):
            cmd.add_argument("paragraph", type=int, help="insert before this top-level paragraph")
            cmd.add_argument("--title", default="目录")
            if name == "manual":
                group = cmd.add_mutually_exclusive_group()
                group.add_argument("--entries", type=Path, help="JSON array of [level, title, page] rows")
                group.add_argument("--prompt", default="第 {level} 级标题", help="editable label with optional {level}")
            else:
                cmd.add_argument("--depth", choices=range(1, 10), type=int, default=3)
                if name == "links":
                    cmd.add_argument("--bookmark", default="Contents")
                    cmd.add_argument("--back", help="append this return link to each heading")
        elif name == "snapshot":
            cmd.add_argument("--bookmark", help="freeze only REF and PAGEREF for this bookmark")
        else:
            cmd.add_argument("--index", type=int)
    args = parser.parse_args()
    with ZipFile(args.source) as z:
        parts = Parts(z)
        if args.action == "list":
            pos = {p: i for i, p in enumerate(parts.doc.iter(W+"p"), 1)}
            for i, field in enumerate(directories(parts.doc), 1):
                if field.kind == "MANUAL":
                    pages = list(field.start.iter(W+"p"))
                    if not pages:
                        raise ValueError("empty manual contents")
                    print(json.dumps(dict(index=i, start=pos[pages[0]], end=pos[pages[-1]], code=field.code)))
                    continue
                print(json.dumps(dict(index=i, start=pos.get(ancestor(field.start, "p")),
                                      end=pos.get(ancestor(field.end, "p")), code=field.code), ensure_ascii=False))
            return
        require_untracked(settings(parts)[1])
        if args.action == "snapshot":
            result = snapshot(parts, args)
        elif args.action == "links":
            result = linked_contents(parts, args)
        elif args.action in ("add", "manual"):
            result = add(parts, args)
        else:
            found = directories(parts.doc)
            index = args.index if args.index is not None else 1
            if not 1 <= index <= len(found) or args.index is None and len(found) != 1:
                raise ValueError("select a unique TOC with --index")
            field = found[index-1]
            result = remove_manual(field.start) if field.kind == "MANUAL" else remove(parts, field)
        save(z, args.output, parts.changes)
        print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, BadZipFile, ET.XMLSyntaxError, OSError) as exc:
        raise SystemExit(str(exc)) from None
