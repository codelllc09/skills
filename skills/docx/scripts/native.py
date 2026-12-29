"""Insert Word notes, content controls, captions, references and editable charts."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import posixpath
import re
import unicodedata
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

from package_io import CT, REL, RID, TYPES, relpath, save, target, xml
from review import EDITS, MAIN, SPACE, W, slice_run, span, stories, text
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


def insert_after_text(root, args, block):
    """Split plain body prose around a new block without copying ranges or section breaks."""
    p = paragraph(root, args.paragraph)
    _, affected = span(root, args.paragraph, args.match)
    last, value, _, stop = affected[-1]
    if (any(n.tag not in {W+"pPr", W+"r"} for n in p) or
            any(n.tag not in {W+"rPr", W+"t"} for r in p.findall(W+"r") for n in r) or
            next(p.iter(*(W+k for k in ("sectPr", "pPrChange", "rPrChange", "numPr", "framePr"))), None) is not None):
        raise ValueError("insert after ordinary body text without numbering, section breaks or anchors")
    suffix = list(p)[p.index(last)+1:]
    if stop < len(value):
        suffix.insert(0, slice_run(last, value[stop:]))
        p.replace(last, slice_run(last, value[:stop]))
    p.addnext(block)
    if suffix:
        tail = ET.Element(W+"p")
        props = p.find(W+"pPr")
        if props is not None:
            copied = deepcopy(props)
            for n in copied.findall(W+"pageBreakBefore"):
                copied.remove(n)
            tail.append(copied)
        tail.extend(suffix)
        block.addnext(tail)
    return dict(after=args.match, split=bool(suffix))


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


def control_ids(parts):
    """Allocate a group of inline controls without reusing IDs from running text."""
    taken = {int(n.get(W+"val", "")) for n in parts.doc.iterfind(".//"+W+"sdtPr/"+W+"id")}
    for path in parts.package.namelist():
        if re.fullmatch(r"word/(header|footer|footnotes|endnotes)\d*\.xml", path):
            taken.update(int(n.get(W+"val", "")) for n in xml(parts.package, path).iterfind(".//"+W+"sdtPr/"+W+"id"))
    return (n for n in range(1, 2**31) if n not in taken)


def text_slot(p, key, value, placeholder=None):
    control = element(p, "sdt")
    pr = element(control, "sdtPr")
    element(pr, "id", val=key)
    if placeholder is not None:
        element(element(pr, "placeholder"), "docPart", val=placeholder)
        element(pr, "showingPlcHdr")
    element(pr, "text")
    content = element(control, "sdtContent")
    words(content, value)
    return content[0]


def placeholder_name(parts, prompt):
    """Store the prompt in the document's glossary without replacing template entries."""
    kind = "glossaryDocument"
    bindings = [r for r in parts.rels if r.get("Type", "").endswith("/"+kind)]
    if bindings:
        if len(bindings) != 1 or bindings[0].get("TargetMode", "Internal") != "Internal":
            raise ValueError("expected one local glossary")
        path = target(MAIN, bindings[0].get("Target", ""))
        doc = parts.changes[path] if path in parts.changes else xml(parts.package, path)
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
    element(props, "id", val=next(control_ids(parts)))
    element(props, "text")
    def wrap(runs):
        element(node, "sdtContent").extend(runs)
        return [node]
    splice(parts.doc, args, wrap)
    return {"tag": args.tag}


def control_parts(parts, include_running):
    yield MAIN, parts.doc
    if include_running:
        for name in stories(parts.package, ("header", "footer")):
            if name != MAIN:
                yield name, xml(parts.package, name)


def fill(parts, args):
    from sections import require_untracked, settings
    require_untracked(settings(parts)[1])
    data = json.loads(args.values.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not data:
        raise ValueError("expected a nonempty tag-to-text object")
    by_tag = {}
    for name, root in control_parts(parts, args.running):
        depth = 0
        protected = set()
        for obj in root.iter(W+"sdt", W+"fldChar"):
            if obj.tag == W+"fldChar":
                depth += {"begin": 1, "end": -1}.get(obj.get(W+"fldCharType"), 0)
            elif depth or next(obj.iterancestors(W+"fldSimple"), None) is not None:
                protected.add(obj)
        for tag, node in controls(root):
            if tag in data and node in protected:
                raise ValueError(f"{tag}: refusing to fill a field result")
            by_tag.setdefault(tag, []).append((name, root, node))
    count = 0
    parts.changes = {}
    for tag, value in data.items():
        if tag not in by_tag or (not args.all_matches and len(by_tag[tag]) != 1):
            raise ValueError(f"{tag}: missing or ambiguous control")
        if not isinstance(value, str) or any(c in value for c in "\n\r\t"):
            raise ValueError(f"{tag}: expected single-line text")
        for name, root, node in by_tag[tag]:
            fill_control(node, tag, value)
            parts.changes[name] = root
            count += 1
    return {"filled": list(data), "count": count}


def fill_control(node, tag, value):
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
    from sections import require_untracked, settings
    require_untracked(settings(parts)[1])
    check_name(parts.doc, args.bookmark)
    key = str(unique(parts.doc, "bookmarkStart"))
    start = ET.Element(W+"bookmarkStart", {W+"id": key, W+"name": args.bookmark})
    end = ET.Element(W+"bookmarkEnd", {W+"id": key})
    splice(parts.doc, args, lambda runs: [start, *runs, end])
    return {"bookmark": args.bookmark}


def roman(value):
    """Cached display for a Word SEQ field with the uppercase ROMAN switch."""
    if not 1 <= value <= 3999:
        raise ValueError("Roman caption numbers must be between 1 and 3999")
    result = []
    for n, digits in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"),
                      (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
                      (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        count, value = divmod(value, n)
        result.append(digits*count)
    return "".join(result)


def caption(parts, args):
    from format_checks import fields
    from sections import require_untracked, settings
    from sequences import fixed_captions, renumber
    require_untracked(settings(parts)[1])
    check_name(parts.doc, args.bookmark)
    label = args.label if args.label is not None else ("表" if args.above_table else "图")
    if not re.fullmatch(r"[^\W\d_]\w*\.?", label):
        raise ValueError("use a label starting with a letter, without spaces, optionally ending in a period")
    sequence = label.removesuffix(".")
    if not args.title.strip() or any(c in args.title+args.separator for c in "\r\n\t"):
        raise ValueError("use a single-line caption with a title")
    anchor = tables.top_table(parts.doc, args.paragraph) if args.above_table else paragraph(parts.doc, args.paragraph)
    pattern = re.compile(r'\s*SEQ\s+"?'+re.escape(sequence)+r'(?=["\s]|$)', re.I)
    preceding = set(anchor.itersiblings(preceding=True))
    if not args.above_table:
        preceding.add(anchor)
    n = args.fixed_number if args.fixed_number is not None else 1
    fixed = set(fixed_captions(parts.doc, sequence))
    if args.fixed_number is not None:
        if args.renumber or n < 1 or (roman(n) if args.number == "upperRoman" else str(n)) in fixed:
            raise ValueError("choose a unique positive static number without --renumber")
    elif fixed:
        raise ValueError("do not mix fixed and automatic caption numbers")
    adjacent = anchor.getprevious() if args.above_table else anchor.getnext()
    if (adjacent is not None and adjacent.find(W+"pPr/"+W+"pStyle[@"+W+"val='Caption']") is not None
            and any(pattern.match(item.code) for item in fields(adjacent))):
        raise ValueError("a matching caption already occupies this position")
    for existing in fields(parts.doc):
        f, instr = existing.start, existing.code
        if pattern.match(instr):
            if args.fixed_number is not None:
                raise ValueError("do not mix fixed numbers with an existing SEQ series")
            if args.renumber:
                n += int(any(parent in preceding for parent in f.iterancestors()))
                continue
            if existing.depth or f.tag != W+"fldSimple":
                raise ValueError("complex sequence fields require native renumbering")
            if (not any(parent in preceding for parent in f.iterancestors())
                    or re.search(r"\\[rcs]\b", instr, re.I)):
                raise ValueError("insert at the end or use --renumber for ordinary bookmarked captions")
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
    if args.title_below:
        element(props, "keepLines")
    if args.align:
        element(props, "jc", val=ALIGN[args.align])
    key = unique(parts.doc, "bookmarkStart")
    if args.number_only:
        words(p, label+" ")
    element(p, "bookmarkStart", id=key, name=args.bookmark)
    if not args.number_only:
        words(p, label+" ")
    switch, display = ("ROMAN", roman(n)) if args.number == "upperRoman" else ("ARABIC", str(n))
    if args.fixed_number is None:
        p.append(field("SEQ "+sequence+r" \* "+switch, display))
    else:
        words(p, display)
    element(p, "bookmarkEnd", id=key)
    if args.title_below:
        element(element(p, "r"), "br")
    words(p, args.title if args.title_below else args.separator+args.title)
    if args.renumber:
        renumber(parts.doc, label=label)
    return {"bookmark": args.bookmark, "sequence": n}


def renumber_captions(parts, args):
    from sections import require_untracked, settings
    from sequences import renumber
    require_untracked(settings(parts)[1])
    if len({s.removesuffix(".").casefold() for s in args.label}) != len(args.label):
        raise ValueError("choose each caption sequence once")
    return {label: renumber(parts.doc, label=label, require_order=args.require_order, freeze=args.freeze)
            for label in args.label}


def bookmark_pair(doc, name):
    matches = [b for b in doc.iter(W+"bookmarkStart") if b.get(W+"name", "").casefold() == name.casefold()]
    if len(matches) != 1 or not re.fullmatch(r"\w+", name):
        raise ValueError("unknown or ambiguous bookmark")
    start = matches[0]
    pair = [b for b in doc.iter(W+"bookmarkStart", W+"bookmarkEnd") if b.get(W+"id") == start.get(W+"id")]
    if len(pair) != 2 or pair[0] is not start or pair[1].tag != W+"bookmarkEnd" or start.get(W+"id") is None:
        raise ValueError("unpaired bookmark")
    if any(next(b.iterancestors(*EDITS), None) is not None for b in pair):
        raise ValueError("resolve revisions around the bookmark first")
    return pair


def label_guard(package):
    """Do not make revised or hidden source text visible in a generated label."""
    from sections import enabled
    hidden = (W+"vanish", W+"webHidden", W+"specVanish")
    styles = xml(package, related(package, "styles"))
    blocked = {s.get(W+"styleId") for s in styles.findall(W+"style") if any(enabled(n) for n in s.iter(*hidden))}
    while blocked:
        children = {s.get(W+"styleId") for s in styles.findall(W+"style")
                    if any(b.get(W+"val") in blocked for b in s.findall(W+"basedOn"))}
        if children <= blocked:
            break
        blocked.update(children)
    default = any(enabled(t) for s in styles.findall(W+"docDefaults") for t in s.iter(*hidden))

    def check(node):
        if (default or next(node.iter(*EDITS, W+"delText", W+"rPrChange", W+"pPrChange"), None) is not None
                or any(enabled(n) for n in node.iter(*hidden))
                or any(n.get(W+"val") in blocked for n in node.iter(W+"pStyle", W+"rStyle"))):
            raise ValueError("resolve hidden text or revisions before copying a label")
    return check


def reference(parts, args):
    from sections import require_untracked, sections, settings, story_uses
    require_untracked(settings(parts)[1])
    start, end = bookmark_pair(parts.doc, args.bookmark)
    name = start.get(W+"name")
    root = parts.doc
    path = getattr(args, "part", MAIN)
    if path != MAIN:
        if path not in stories(parts.package, ("header", "footer")):
            raise ValueError("select a header or footer used by this document")
        uses = story_uses(parts, sections(parts.doc))[path]
        if not uses:
            raise ValueError("selected header or footer is not referenced by a section")
        if uses > 1 and not args.all_linked:
            raise ValueError("shared story: use --all-linked to edit every occurrence")
        root = xml(parts.package, path)
        parts.changes = {path: root}
    else:
        _, runs = span(root, args.paragraph, args.match)
        order = {n: i for i, n in enumerate(root.iter(W+"r", W+"bookmarkStart", W+"bookmarkEnd"))}
        if order[start] < order[runs[-1][0]] and order[runs[0][0]] < order[end]:
            raise ValueError("do not insert a reference inside its target")
    if getattr(args, "link", False):
        def internal(runs):
            node = ET.Element(W+"hyperlink", {W+"anchor": name, W+"history": "1"})
            node.extend(runs)
            return [node]
        splice(root, args, internal)
        return {"link": args.bookmark}
    if args.page:
        splice(root, args, lambda _: [field("PAGEREF "+name+r" \h", "")])
        return {"page_reference": args.bookmark}
    result = []
    check = label_guard(parts.package)
    for props in start.getparent().findall(W+"pPr"):
        check(props)
    for node in start.itersiblings():
        if node is end:
            break
        check(node)
        if args.plain and (node.tag != W+"r" or any(c.tag not in (W+"rPr", W+"t") for c in node)):
            raise ValueError("plain references require a plain-text bookmark")
        result.append(text(node))
    else:
        raise ValueError("expected a single-paragraph bookmark")
    value = "".join(result)
    if not value:
        raise ValueError("empty bookmark")
    if args.plain:
        splice(root, args, lambda runs: [slice_run(runs[0], value)])
    else:
        splice(root, args, lambda runs: [field("REF "+name+r" \h", value)])
    return {"reference": args.bookmark}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("note", "note-format", "control", "controls", "fill", "caption", "reference", "bookmark",
                   "chart", "merge", "unmerge", "layout", "cells", "table", "grid", "sort", "table-styles",
                   "table-note", "drop-cap", "list", "renumber"):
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
        if action in ("table", "layout"):
            table_style.options(cmd, inserting=action == "table")
        if action == "layout":
            cmd.add_argument("table", type=int)
            cmd.add_argument("--outside", choices=tables.BORDERS)
            mode = cmd.add_mutually_exclusive_group()
            mode.add_argument("--distribute", choices=("rows", "columns"))
            mode.add_argument("--fit", choices=("window", "contents"))
            mode.add_argument("--width-mm", help="scale a rectangular table to a fixed width in this column")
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
        if action == "table-note":
            cmd.add_argument("table", type=int)
            cmd.add_argument("message")
            cmd.add_argument("--cell", type=int, nargs=2, metavar=("ROW", "COLUMN"))
            cmd.add_argument("--expect", help="complete, unchanged cell text")
            cmd.add_argument("--mark", help="superscript letter, asterisks or dagger")
        if action not in ("controls", "fill", "merge", "unmerge", "layout", "cells", "note-format", "grid", "sort",
                          "table-styles", "table-note", "renumber"):
            cmd.add_argument("paragraph", type=int)
        if action == "table":
            cmd.add_argument("rows", type=int)
            cmd.add_argument("columns", type=int)
            cmd.add_argument("--data", type=Path, help="JSON array of rows of plain text")
            cmd.add_argument("--width-mm", help="fixed width in mm within the current column")
        if action == "list":
            cmd.add_argument("preset", nargs="?", choices=list_format.PRESETS)
            source = cmd.add_mutually_exclusive_group()
            source.add_argument("--like", type=int, help="start an independent copy of this paragraph's list")
            source.add_argument("--continue-from", type=int, help="join this earlier paragraph's numbering instance")
            cmd.add_argument("--start", type=int, help="new sequence's initial value at its first selected level")
            cmd.add_argument("--through", type=int, help="last paragraph (inclusive)")
            levels = cmd.add_mutually_exclusive_group()
            levels.add_argument("--levels", help="one comma-separated level per paragraph, starting at 1")
            levels.add_argument("--from-indents", action="store_true", help="infer levels from direct left indents")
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
        if action in ("fill", "controls"):
            cmd.add_argument("--running", action="store_true", help="include headers and footers")
        if action == "fill":
            cmd.add_argument("--all-matches", action="store_true", help="fill repeated tags in the selected stories")
        if action == "chart":
            cmd.add_argument("--width-mm", help="chart width, up to the available column width")
            cmd.add_argument("--height-mm", help="chart height, up to the available page height")
            cmd.add_argument("--align", choices=("left", "center", "right"))
        if action == "caption":
            cmd.add_argument("title")
            cmd.add_argument("--label", help="defaults to 表 above a table, 图 otherwise")
            cmd.add_argument("--bookmark", required=True)
            cmd.add_argument("--number", choices=("decimal", "upperRoman"), default="decimal")
            cmd.add_argument("--fixed-number", type=int, help="write this number as plain text, without a SEQ field")
            cmd.add_argument("--renumber", action="store_true", help="also refresh existing numbers and REF fields")
            cmd.add_argument("--number-only", action="store_true", help="bookmark only the sequence number")
            cmd.add_argument("--align", choices=ALIGN)
            separator = cmd.add_mutually_exclusive_group()
            separator.add_argument("--separator", default="  ")
            separator.add_argument("--title-below", action="store_true", help="title on the next line")
            cmd.add_argument("--above-table", action="store_true", help="use a one-based table number instead")
        if action == "renumber":
            cmd.add_argument("--label", required=True, action="append", help="caption sequence to update, repeatable")
            cmd.add_argument("--require-order", action="store_true", help="require a first REF for each caption in order")
            cmd.add_argument("--freeze", action="store_true", help="write selected numbers and references as plain text")
        if action in ("reference", "bookmark"):
            cmd.add_argument("bookmark")
        if action == "reference":
            cmd.add_argument("--part", default=MAIN)
            cmd.add_argument("--all-linked", action="store_true")
            mode = cmd.add_mutually_exclusive_group()
            mode.add_argument("--link", action="store_true", help="keep the selected label as a bookmark link")
            mode.add_argument("--page", action="store_true")
            mode.add_argument("--plain", action="store_true", help="copy a plain bookmark without a REF field")
    args = parser.parse_args()
    with ZipFile(args.source) as package:
        parts = Parts(package)
        if args.action == "table-styles":
            for key, style in table_style.styles(parts)[2].items():
                if style.get(W+"type") == "table":
                    print(json.dumps(dict(id=key, name=table_style.name(style)), ensure_ascii=False))
            return
        if args.action == "controls":
            for name, root in control_parts(parts, args.running):
                for tag, node in controls(root):
                    row = {"tag": tag, "text": text(node)}
                    if args.running:
                        row["part"] = name
                    print(json.dumps(row, ensure_ascii=False))
            return
        if args.action == "chart":
            from word_chart import chart
            result = chart(parts, paragraph(parts.doc, args.paragraph), args.values,
                           width_mm=args.width_mm, height_mm=args.height_mm, align=args.align)
        elif args.action == "table":
            result = tables.insert(parts, paragraph(parts.doc, args.paragraph), args)
        else:
            result = {"note": note, "note-format": note_format, "control": control, "fill": fill, "drop-cap": drop_cap,
                      "caption": caption, "merge": tables.merge, "unmerge": tables.unmerge, "layout": tables.layout,
                      "reference": reference, "bookmark": bookmark, "cells": tables.cells, "renumber": renumber_captions,
                      "grid": tables.structure, "sort": tables.sort_rows, "table-note": tables.table_note,
                      "list": list_format.apply}[args.action](parts, args)
        save(package, args.output, parts.changes)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, KeyError, ValueError, OSError, ET.XMLSyntaxError) as exc:
        raise SystemExit(str(exc)) from None
