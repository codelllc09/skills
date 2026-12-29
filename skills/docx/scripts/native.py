"""Insert Word notes, content controls, captions, references and editable charts."""
import argparse
import json
from pathlib import Path
import posixpath
import re
import unicodedata
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

from package_io import CT, REL, RID, TYPES, relpath, save, target, xml
from review import MAIN, SPACE, W, slice_run, span, text
from formatting import ALIGN, field_paragraphs, put, related, units
import tables
import table_style
import list_format

RELS = relpath(MAIN)


def element(parent, local, **attrs):
    return ET.SubElement(parent, W+local, {W+k: str(v) for k, v in attrs.items()})


def words(parent, value):
    node = element(element(parent, "r"), "t")
    if value != value.strip():
        node.set(SPACE, "preserve")
    node.text = value


def unique(root, tag):
    ids = [int(node.get(W+"id")) for node in root.iter(W+tag)]
    return max([0, *ids])+1


def paragraph(root, index):
    p = next((p for i, p in enumerate(root.iter(W+"p"), 1) if i == index), None)
    if p is None or p.getparent().tag != W+"body":
        raise ValueError("choose an existing top-level body paragraph")
    if p in field_paragraphs(root):
        raise ValueError("choose an anchor outside complex fields")
    return p


def drop_cap(parts, args):
    """Split one initial into an editable drop-cap frame immediately before its paragraph."""
    from sections import require_untracked, settings
    require_untracked(settings(parts)[1])
    p = paragraph(parts.doc, args.paragraph)
    prev = p.getprevious()
    if prev is not None and prev.find(W+"pPr/"+W+"framePr") is not None:
        raise ValueError("preceding frame may already contain a drop cap")
    if (any(n.tag not in (W+"pPr", W+"r") for n in p) or
            next(p.iter(*(W+k for k in ("framePr", "numPr", "sectPr", "pageBreakBefore", "pPrChange",
                                       "rPrChange", "vanish", "webHidden", "outlineLvl"))), None) is not None):
        raise ValueError("choose ordinary body prose without anchors, frames or numbering")
    first = p.find(W+"r")
    value = text(p)
    if (first is None or len(first.findall(W+"t")) != 1 or any(k.tag not in (W+"rPr", W+"t") for k in first)
            or not first.findtext(W+"t") or len(value) < 2 or not value[0].isalnum() or not value[1:].strip()
            or unicodedata.category(value[1]).startswith("M") or value[1] in "\u200c\u200d"
            or not args.expect or not value.startswith(args.expect)):
        raise ValueError("check --expect and choose a single, independent initial letter or number")
    distance = units(args.distance_pt, 20, 1584)
    run = slice_run(first, value[0])
    rpr = put(run, "rPr")
    if args.size is not None:
        size = units(args.size, 2, 1638, True)
    else:
        sz = rpr.find(W+"sz")
        if sz is None:
            sz = p.find(W+"pPr/"+W+"rPr/"+W+"sz")
        if sz is None:
            styles = xml(parts.package, related(parts.package, "styles"))
            sz = styles.find(W+"docDefaults/"+W+"rPrDefault/"+W+"rPr/"+W+"sz")
        if sz is None:
            raise ValueError("specify --size for the enlarged initial")
        size = round(int(sz.get(W+"val", "0"))*(args.lines*1.5-.5))
    if not 2 <= size <= 3276:
        raise ValueError("drop-cap size out of range")
    cap = ET.Element(W+"p")
    props = put(cap, "pPr")
    put(props, "framePr", dropCap=args.position, lines=args.lines, hSpace=distance,
        wrap="around", vAnchor="text", hAnchor="text")
    put(props, "spacing", before=0, after=0, line=size*10, lineRule="exact")
    for pr in (put(props, "rPr"), rpr):
        put(pr, "sz", val=size)
        put(pr, "szCs", val=size)
    cap.append(run)
    if len(text(first)) == 1:
        p.remove(first)
    else:
        p.replace(first, slice_run(first, text(first)[1:]))
    p.addprevious(cap)
    return dict(initial=value[0], lines=args.lines, size=size/2, body_paragraph=args.paragraph+1)


def splice(root, args, build):
    p, affected = span(root, args.paragraph, args.match)
    if next(p.iterancestors(W+"sdt", W+"fldSimple"), None) is not None:
        raise ValueError("selection is inside a protected object")
    first, last = affected[0], affected[-1]
    start, end = p.index(first[0]), p.index(last[0])+1
    if end-start != len(affected):
        raise ValueError("selection crosses a non-text element")
    nodes = build([slice_run(run, s[a:b]) for run, s, a, b in affected])
    if first[2]:
        nodes.insert(0, slice_run(first[0], first[1][:first[2]]))
    if last[3] < len(last[1]):
        nodes.append(slice_run(last[0], last[1][last[3]:]))
    p[start:end] = nodes


class Parts:
    def __init__(self, package):
        self.package = package
        self.doc = xml(package, MAIN)
        self.changes = {MAIN: self.doc}
        self.types = xml(package, TYPES)
        self.rels = xml(package, RELS) if RELS in package.namelist() else ET.Element(
            REL+"Relationships", nsmap={None: REL[1:-1]})

    def create(self, path, mime, data):
        if path in self.package.namelist() or any(n.get("PartName") == "/"+path for n in self.types):
            raise ValueError("part already exists: "+path)
        self.changes[path] = data
        ET.SubElement(self.types, CT+"Override", PartName="/"+path, ContentType=mime)
        self.changes[TYPES] = self.types

    def link(self, kind, path, *, external=False):
        taken = {r.get("Id") for r in self.rels}
        rid = next(f"rId{i}" for i in range(1, len(taken)+2) if f"rId{i}" not in taken)
        rel = ET.SubElement(self.rels, REL+"Relationship", Type=RID[1:-1]+"/"+kind, Id=rid,
                            Target=path if external else posixpath.relpath(path, "word"))
        if external:
            rel.set("TargetMode", "External")
        self.changes[RELS] = self.rels
        return rid


def order_notes(doc, notes, kind):
    """Keep ID-based and order-based note importers in agreement after middle insertions."""
    refs = list(doc.iter(W+kind+"Reference"))
    rows = [n for n in notes.findall(W+kind) if n.get(W+"type", "normal") == "normal"]
    ids = [r.get(W+"id") for r in refs]
    by_id = {n.get(W+"id"): n for n in rows}
    if (len(ids) != len(rows) or len(set(ids)) != len(rows) or set(ids) != set(by_id)
            or None in ids or len({int(k) for k in ids}) != len(ids)):
        raise ValueError("expected unique one-to-one note references in the document")
    ordered = sorted(ids, key=int)
    if ids == ordered and rows == [by_id[i] for i in ids]:
        return
    if any(next(r.iterancestors(W+"del", W+"ins", W+"moveTo", W+"moveFrom"), None) is not None for r in refs):
        raise ValueError("resolve tracked changes to note references before renumbering")
    for ref, old, new in zip(refs, ids, ordered):
        row = by_id[old]
        ref.set(W+"id", new)
        row.set(W+"id", new)
        notes.append(row)


def note_styles(parts, notes, kind):
    """Use live template IDs, including renamed and localized styles."""
    if not any(r.get("Type", "").endswith("/styles") for r in parts.rels):
        return None, None
    styles = xml(parts.package, related(parts.package, "styles"))
    ps = [n.find(W+"p") for n in notes.findall(W+kind) if n.get(W+"type", "normal") == "normal"]
    paragraphs = [p.find(W+"pPr/"+W+"pStyle") for p in ps if p is not None]
    marks = [e.getparent().find(W+"rPr/"+W+"rStyle") for e in notes.iter(W+kind+"Ref")]

    def resolve(role, suffix, used):
        definitions = {n.get(W+"styleId"): n for n in styles.findall(W+"style") if n.get(W+"type") == role}
        active = {n.get(W+"val") for n in used if n is not None}
        if len(active) == 1 and active <= definitions.keys():
            return active.pop()
        expected = kind+suffix
        for key, style in definitions.items():
            name = style.find(W+"name")
            label = name.get(W+"val", "") if name is not None else ""
            if key and (key.casefold() == expected or label.replace(" ", "").casefold() == expected):
                return key

    return resolve("paragraph", "text", paragraphs), resolve("character", "reference", marks)


def note_link(parts, path, args):
    if args.url is None and args.link_text is None:
        return
    from links import verify_url, label
    if not args.url or not args.link_text:
        raise ValueError("use --url with --link-text")
    verify_url(args.url)
    value = label(args.link_text)
    if (args.message.find(value) < 0 or args.message.find(value) != args.message.rfind(value)
            or not any(value in line for line in args.message.splitlines())):
        raise ValueError("link text must occur exactly once in a single note line")
    name = relpath(path)
    rels = (xml(parts.package, name) if name in parts.package.namelist()
            else ET.Element(REL+"Relationships", nsmap={None: REL[1:-1]}))
    if rels.tag != REL+"Relationships":
        raise ValueError("invalid note relationships")
    taken = {r.get("Id") for r in rels}
    rid = next(f"rId{i}" for i in range(1, len(taken)+2) if f"rId{i}" not in taken)
    ET.SubElement(rels, REL+"Relationship", Id=rid, Type=RID[1:-1]+"/hyperlink",
                  Target=args.url, TargetMode="External")
    parts.changes[name] = rels
    return rid


def note(parts, args):
    kind = args.kind
    if not args.message.strip():
        raise ValueError("empty note")
    if args.mark is not None and (len(args.mark) != 1 or not args.mark.isprintable() or args.mark.isspace()):
        raise ValueError("expected one visible mark")
    rels = [r for r in parts.rels if r.get("Type", "").endswith("/"+kind+"s")]
    if len(rels) > 1 or any(r.get("TargetMode") == "External" for r in rels):
        raise ValueError("invalid note relationship")
    if rels:
        path = target(MAIN, rels[0].get("Target"))
        notes = xml(parts.package, path)
        if notes.tag != W+kind+"s":
            raise ValueError("invalid notes part")
        parts.changes[path] = notes
    else:
        path = "word/"+kind+"s.xml"
        notes = ET.Element(W+kind+"s", nsmap={"w": W[1:-1]})
        parts.create(path, "application/vnd.openxmlformats-officedocument.wordprocessingml."+kind+"s+xml", notes)
        parts.link(kind+"s", path)
        for n, separator in ((-1, "separator"), (0, "continuationSeparator")):
            row = element(notes, kind, type=separator, id=n)
            element(element(element(row, "p"), "r"), separator)
    pstyle, refstyle = note_styles(parts, notes, kind)
    link = note_link(parts, path, args)
    number = max(unique(notes, kind), unique(parts.doc, kind+"Reference"))
    row = element(notes, kind, id=number)
    if args.after_ref:
        anchor = paragraph(parts.doc, args.paragraph)
        marks = [e for e in anchor.iter(W+kind+"Reference") if e.get(W+"id") == args.match]
        entries = [e for e in notes.findall(W+kind) if e is not row and e.get(W+"id") == args.match]
        if (len(marks) != 1 or len(entries) != 1 or marks[0].getparent().getparent() is not anchor
                or marks[0].getparent().tag != W+"r" or marks[0].getnext() is not None
                or marks[0].get(W+"customMarkFollows") in ("1", "true", "on")):
            raise ValueError("expected a unique automatic note reference in this paragraph")
    def style_mark(run, inside):
        props = element(run, "rPr")
        if refstyle:
            element(props, "rStyle", val=refstyle)
        else:
            if inside and not pstyle:
                element(props, "sz", val=20)
            element(props, "vertAlign", val="superscript")

    def add_text(parent, value, linked=False):
        if not value:
            return
        words(parent, value)
        if not pstyle or linked:
            props = put(parent[-1], "rPr")
            if not pstyle:
                put(props, "sz", val=20)
            if linked:
                put(props, "color", val="0563C1", themeColor="hyperlink")
                put(props, "u", val="single")

    for i, line in enumerate(args.message.splitlines()):
        p = element(row, "p")
        pp = element(p, "pPr")
        if pstyle:
            element(pp, "pStyle", val=pstyle)
        else:
            element(pp, "spacing", before=0, after=0, line=240, lineRule="auto")
        if not i:
            marker = element(p, "r")
            style_mark(marker, True)
            element(marker, kind+"Ref")
        prefix = "" if i else " "
        if link and args.link_text in line:
            before, linked, after = line.partition(args.link_text)
            add_text(p, prefix+before)
            node = ET.SubElement(p, W+"hyperlink", {RID+"id": link})
            add_text(node, linked, True)
            add_text(p, after)
        else:
            add_text(p, prefix+line)
    mark = ET.Element(W+"r")
    style_mark(mark, False)
    ref = element(mark, kind+"Reference", id=number)
    if args.mark:
        ref.set(W+"customMarkFollows", "1")
        element(mark, "t").text = args.mark
    if args.after_ref:
        marks[0].getparent().addnext(mark)
    else:
        splice(parts.doc, args, lambda runs: [*runs, mark])
    order_notes(parts.doc, notes, kind)
    return {kind: int(ref.get(W+"id")), "part": path}


def note_format(parts, args):
    from sections import require_untracked, sections
    if not (args.number or args.restart) or (args.kind == "endnote" and args.restart == "eachPage"):
        raise ValueError("choose a numbering format or restart rule valid for this note type")
    path = related(parts.package, "settings")
    settings = xml(parts.package, path)
    require_untracked(settings)
    items = sections(parts.doc)
    if args.section is not None:
        if not 1 <= args.section <= len(items):
            raise ValueError("section out of range")
        items = [items[args.section-1]]
    key = args.kind+"Pr"
    if settings.tag != W+"settings" or len(settings.findall(W+key)) > 1:
        raise ValueError("invalid note settings")
    default = settings.find(W+key)
    if default is None and args.section is None:
        following = set("""compat docVars rsids mathPr attachedSchema themeFontLang clrSchemeMapping
            doNotIncludeSubdocsInStats doNotAutoCompressPictures forceUpgrade captions readModeInkLockDown
            smartTagType schemaLibrary shapeDefaults doNotEmbedSmartTags decimalSymbol listSeparator""".split())
        if args.kind == "footnote":
            following.add("endnotePr")
        index = next((i for i, e in enumerate(settings) if isinstance(e.tag, str)
                      and ET.QName(e).localname in following), len(settings))
        default = ET.Element(W+key)
        settings.insert(index, default)
    # Word reads these properties on the section even when the settings part has a default.
    scopes = [put(section, key) for section in items]
    if args.section is None:
        parts.changes[path] = settings
        scopes.append(default)
    for name, value in (("numFmt", args.number), ("numRestart", args.restart)):
        if not value:
            continue
        for props in scopes:
            put(props, name, val=value, **({"format": None} if name == "numFmt" else {}))
    return {"kind": args.kind, "section_overrides": len(items)}


def controls(doc):
    for control in doc.iter(W+"sdt"):
        name = control.find(W+"sdtPr/"+W+"tag")
        if name is not None:
            yield name.get(W+"val"), control


def control_id(doc):
    taken = {int(e.get(W+"val", "")) for e in doc.iterfind(".//"+W+"sdtPr/"+W+"id")}
    return next(i for i in range(1, len(taken)+2) if i not in taken)


def placeholder_name(parts, prompt):
    """Store the prompt in the document's glossary without replacing template entries."""
    kind = "glossaryDocument"
    if any(r.get("Type", "").endswith("/"+kind) for r in parts.rels):
        path = related(parts.package, kind)
        doc = xml(parts.package, path)
        if doc.tag != W+kind or len(doc.findall(W+"docParts")) > 1:
            raise ValueError("unexpected glossary")
        parts.changes[path] = doc
    else:
        doc = ET.Element(W+kind, nsmap={"w": W[1:-1]})
        path = "word/glossary/document.xml"
        parts.create(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document.glossary+xml", doc)
        parts.link(kind, path)
    items = doc.find(W+"docParts")
    if items is None:
        items = element(doc, "docParts")
    used = {e.get(W+"val") for e in items.iterfind(W+"docPart/"+W+"docPartPr/"+W+"name")}
    name = next(f"DefaultPlaceholder_{i}" for i in range(1, len(used)+2) if f"DefaultPlaceholder_{i}" not in used)
    entry = element(items, "docPart")
    props = element(entry, "docPartPr")
    element(props, "name", val=name)
    category = element(props, "category")
    element(category, "name", val="General")
    element(category, "gallery", val="placeholder")
    element(element(props, "types"), "type", val="bbPlcHdr")
    words(element(element(entry, "docPartBody"), "p"), prompt)
    return name


def control(parts, args):
    if not args.tag.strip() or any(tag == args.tag for tag, _ in controls(parts.doc)):
        raise ValueError("choose a unique nonempty tag")
    node = ET.Element(W+"sdt")
    props = element(node, "sdtPr")
    element(props, "alias", val=args.tag)
    element(props, "tag", val=args.tag)
    element(props, "id", val=control_id(parts.doc))
    element(props, "text")
    def wrap(runs):
        element(node, "sdtContent").extend(runs)
        return [node]
    splice(parts.doc, args, wrap)
    return {"tag": args.tag}


def fill(parts, args):
    data = json.loads(args.values.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not data:
        raise ValueError("expected a nonempty tag-to-text object")
    by_tag = {}
    for tag, node in controls(parts.doc):
        by_tag.setdefault(tag, []).append(node)
    for tag, value in data.items():
        if len(by_tag.get(tag, [])) != 1:
            raise ValueError(f"{tag}: missing or ambiguous control")
        if not isinstance(value, str) or any(c in value for c in "\n\r\t"):
            raise ValueError(f"{tag}: expected single-line text")
        node = by_tag[tag][0]
        props, body = node.find(W+"sdtPr"), node.find(W+"sdtContent")
        allowed = {W+n for n in ("alias", "tag", "id", "text", "richText", "rPr", "placeholder",
                                 "showingPlcHdr", "lock")}
        lock = props.find(W+"lock")
        if (body is None or any(c.tag not in allowed for c in props) or
                lock is not None and lock.get(W+"val") not in ("unlocked", "sdtLocked") or
                next(node.iterancestors(W+"ins", W+"del", W+"sdt", W+"moveFrom", W+"moveTo"), None) is not None):
            raise ValueError(f"{tag}: locked, bound or unsupported control")
        parent = body[0] if len(body) == 1 and body[0].tag == W+"p" else body
        if any(c.tag not in (W+"r", W+"pPr") for c in parent) or any(
                c.tag not in (W+"rPr", W+"t") for r in parent.findall(W+"r") for c in r):
            raise ValueError(f"{tag}: control contains structured content")
        texts = parent.findall(W+"r/"+W+"t")
        if texts:
            for i, t in enumerate(texts):
                t.text = "" if i else value
                t.set(SPACE, "preserve")
        else:
            words(parent, value)
        for flag in props.findall(W+"showingPlcHdr"):
            props.remove(flag)
        if text(body) != value:
            raise ValueError(f"{tag}: content differs after fill")
    return {"filled": list(data)}


def field(instruction, value):
    node = ET.Element(W+"fldSimple", {W+"instr": " "+instruction+" ", W+"dirty": "true"})
    words(node, value)
    return node


def check_name(doc, name):
    if not re.fullmatch(r"[^\W\d_]\w{0,39}", name):
        raise ValueError("use a bookmark starting with a letter, no spaces, at most 40 characters")
    if any(e.get(W+"name", "").casefold() == name.casefold() for e in doc.iter(W+"bookmarkStart")):
        raise ValueError("duplicate bookmark")


def bookmark(parts, args):
    check_name(parts.doc, args.bookmark)
    key = str(unique(parts.doc, "bookmarkStart"))
    start = ET.Element(W+"bookmarkStart", {W+"id": key, W+"name": args.bookmark})
    end = ET.Element(W+"bookmarkEnd", {W+"id": key})
    splice(parts.doc, args, lambda runs: [start, *runs, end])
    return {"bookmark": args.bookmark}


def caption(parts, args):
    check_name(parts.doc, args.bookmark)
    if not re.fullmatch(r"[^\W\d_]\w*", args.label):
        raise ValueError("use a label starting with a letter, without spaces")
    if not args.title.strip() or any(c in args.title+args.separator for c in "\r\n\t"):
        raise ValueError("use a single-line caption with a title")
    anchor = tables.top_table(parts.doc, args.paragraph) if args.above_table else paragraph(parts.doc, args.paragraph)
    pattern = re.compile(r'\s*SEQ\s+"?'+re.escape(args.label)+r'(?=["\s]|$)', re.I)
    if any(pattern.match(e.text or "") for e in parts.doc.iter(W+"instrText")):
        raise ValueError("complex sequence fields require native renumbering")
    n = 1
    for f in parts.doc.iter(W+"fldSimple"):
        instr = f.get(W+"instr", "")
        if pattern.match(instr):
            if (anchor in f.iterpreceding(anchor.tag) or args.above_table and anchor in f.iterancestors()
                    or re.search(r"\\[rcs]\b", instr, re.I)):
                raise ValueError("insert after existing sequence fields without resets")
            n += 1
    p = ET.Element(W+"p")
    if args.above_table:
        anchor.addprevious(p)
    else:
        anchor.addnext(p)
    props = element(p, "pPr")
    element(props, "pStyle", val="Caption")
    if args.above_table:
        element(props, "keepNext")
    key = unique(parts.doc, "bookmarkStart")
    element(p, "bookmarkStart", id=key, name=args.bookmark)
    words(p, args.label+" ")
    p.append(field("SEQ "+args.label+r" \* ARABIC", str(n)))
    element(p, "bookmarkEnd", id=key)
    words(p, args.separator+args.title)
    return {"bookmark": args.bookmark, "sequence": n}


def reference(parts, args):
    matches = [b for b in parts.doc.iter(W+"bookmarkStart") if b.get(W+"name") == args.bookmark]
    if len(matches) != 1 or not re.fullmatch(r"\w+", args.bookmark):
        raise ValueError("unknown or ambiguous bookmark")
    start = matches[0]
    pair = [b for b in parts.doc.iter(W+"bookmarkStart", W+"bookmarkEnd") if b.get(W+"id") == start.get(W+"id")]
    if len(pair) != 2 or pair[0] is not start or pair[1].tag != W+"bookmarkEnd" or start.get(W+"id") is None:
        raise ValueError("unpaired bookmark")
    _, runs = span(parts.doc, args.paragraph, args.match)
    order = {n: i for i, n in enumerate(parts.doc.iter(W+"r", W+"bookmarkStart", W+"bookmarkEnd"))}
    if order[start] < order[runs[0][0]] < order[pair[1]]:
        raise ValueError("do not insert a reference inside its target")
    if args.page:
        splice(parts.doc, args, lambda _: [field("PAGEREF "+args.bookmark+r" \h", "")])
        return {"page_reference": args.bookmark}
    result = []
    for node in start.itersiblings():
        if node.tag == W+"bookmarkEnd" and node.get(W+"id") == start.get(W+"id"):
            break
        result.append(text(node))
    else:
        raise ValueError("expected a single-paragraph bookmark")
    value = "".join(result)
    if not value:
        raise ValueError("empty bookmark")
    splice(parts.doc, args, lambda runs: [field("REF "+args.bookmark+r" \h", value)])
    return {"reference": args.bookmark}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("note", "note-format", "control", "controls", "fill", "caption", "reference", "bookmark",
                   "chart", "merge", "unmerge", "layout", "cells", "table", "grid", "sort", "table-styles",
                   "drop-cap", "list"):
        cmd = commands.add_parser(action)
        cmd.add_argument("source", type=Path)
        if action not in ("controls", "table-styles"):
            cmd.add_argument("output", type=Path)
        if action in ("merge", "unmerge"):
            for attr in ("table", "row", "first"):
                cmd.add_argument(attr, type=int)
        if action == "merge":
            cmd.add_argument("last", type=int)
            cmd.add_argument("--through-row", type=int)
        if action == "layout":
            cmd.add_argument("table", type=int)
            cmd.add_argument("--outside", choices=tables.BORDERS)
            style = cmd.add_mutually_exclusive_group()
            style.add_argument("--clear-style", action="store_true")
            style.add_argument("--style", help="existing table style ID")
            style.add_argument("--preset", choices=table_style.PRESETS)
            cmd.add_argument("--accent", type=int, choices=range(1, 7))
            mode = cmd.add_mutually_exclusive_group()
            mode.add_argument("--distribute", choices=("rows", "columns"))
            mode.add_argument("--fit", choices=("window", "contents"))
        if action == "cells":
            for attr in ("table", "top", "left", "bottom", "right"):
                cmd.add_argument(attr, type=int)
            cmd.add_argument("--vertical", choices=("top", "middle", "bottom"))
            cmd.add_argument("--direction", choices=tables.DIRECTIONS)
            cmd.add_argument("--align", choices=ALIGN)
        if action == "grid":
            cmd.add_argument("table", type=int)
            cmd.add_argument("operation", choices=tables.OPERATIONS)
            cmd.add_argument("--at", type=int, help="one-based row or column")
            cmd.add_argument("--after", action="store_true", help="insert after the selected row or column")
            cmd.add_argument("--expect", help="expected table size as rowsxcolumns")
        if action == "sort":
            cmd.add_argument("table", type=int)
            cmd.add_argument("column", type=int)
            cmd.add_argument("--header-rows", type=int, required=True)
            cmd.add_argument("--expect-header")
            cmd.add_argument("--numeric", action="store_true")
            cmd.add_argument("--descending", action="store_true")
        if action not in ("controls", "fill", "merge", "unmerge", "layout", "cells", "note-format", "grid", "sort",
                          "table-styles"):
            cmd.add_argument("paragraph", type=int)
        if action == "table":
            cmd.add_argument("rows", type=int)
            cmd.add_argument("columns", type=int)
            cmd.add_argument("--data", type=Path, help="JSON array of rows of plain text")
        if action == "list":
            cmd.add_argument("preset", choices=list_format.PRESETS)
            cmd.add_argument("--through", type=int, help="last paragraph (inclusive)")
            cmd.add_argument("--levels", help="one comma-separated level per paragraph, starting at 1")
        if action == "drop-cap":
            cmd.add_argument("position", choices=("drop", "margin"))
            cmd.add_argument("--expect", required=True, help="unchanged beginning of the paragraph")
            cmd.add_argument("--lines", type=int, choices=range(2, 11), default=3)
            cmd.add_argument("--distance-pt", default="0")
            cmd.add_argument("--size", help="explicit initial size in points")
        if action in ("control", "note", "reference", "bookmark"):
            cmd.add_argument("match")
        if action == "control":
            cmd.add_argument("tag")
        if action == "note":
            cmd.add_argument("message")
            cmd.add_argument("--after-ref", action="store_true", help="match a note ID instead of text")
            cmd.add_argument("--mark", help="custom symbol instead of an automatic number")
            cmd.add_argument("--link-text", help="unique phrase within the note")
            cmd.add_argument("--url", help="hyperlink target in this note only")
        if action == "note-format":
            cmd.add_argument("--section", type=int)
            cmd.add_argument("--number", choices=("decimal", "lowerLetter", "upperLetter", "lowerRoman", "upperRoman"))
            cmd.add_argument("--restart", choices=("continuous", "eachSect", "eachPage"))
        if action in ("note", "note-format"):
            cmd.add_argument("--kind", choices=("footnote", "endnote"), default="footnote")
        if action in ("chart", "fill"):
            cmd.add_argument("values", type=Path)
        if action == "caption":
            cmd.add_argument("title")
            cmd.add_argument("--label", default="图")
            cmd.add_argument("--bookmark", required=True)
            cmd.add_argument("--separator", default="  ")
            cmd.add_argument("--above-table", action="store_true", help="use a one-based table number instead")
        if action in ("reference", "bookmark"):
            cmd.add_argument("bookmark")
        if action == "reference":
            cmd.add_argument("--page", action="store_true")
    args = parser.parse_args()
    with ZipFile(args.source) as package:
        parts = Parts(package)
        if args.action == "table-styles":
            for key, style in table_style.styles(parts)[2].items():
                if style.get(W+"type") == "table":
                    print(json.dumps(dict(id=key, name=table_style.name(style)), ensure_ascii=False))
            return
        if args.action == "controls":
            for tag, node in controls(parts.doc):
                print(json.dumps({"tag": tag, "text": text(node)}, ensure_ascii=False))
            return
        if args.action == "chart":
            from word_chart import chart
            result = chart(parts, paragraph(parts.doc, args.paragraph), args.values)
        elif args.action == "table":
            result = tables.insert(paragraph(parts.doc, args.paragraph), args)
        else:
            result = {"note": note, "note-format": note_format, "control": control, "fill": fill, "drop-cap": drop_cap,
                      "caption": caption, "merge": tables.merge, "unmerge": tables.unmerge, "layout": tables.layout,
                      "reference": reference, "bookmark": bookmark, "cells": tables.cells,
                      "grid": tables.structure, "sort": tables.sort_rows, "list": list_format.apply}[args.action](parts, args)
        save(package, args.output, parts.changes)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, KeyError, ValueError, OSError, ET.XMLSyntaxError) as exc:
        raise SystemExit(str(exc)) from None
