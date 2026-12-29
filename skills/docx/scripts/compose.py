"""Append a compatible body or apply a style pack, keeping the target file's section layout."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

from formatting import W14, related
from history import revisions
from links import verify_url
from native import Parts, unique
from package_io import REL, RID, relpath, save, xml
from review import MAIN, W, stories
from sections import CONTENT_TYPE, require_untracked, settings


def part(parts, role):
    if any(r.get("Type", "").endswith("/"+role) for r in parts.rels):
        return related(parts.package, role)


def no_dependencies(node):
    if any(k.startswith(RID) for c in node.iter() for k in c.attrib):
        raise ValueError("linked resources require separate import")


def import_lists(base, source, nodes, styles):
    """Copy only referenced definitions, assigning both abstract and instance IDs afresh."""
    refs = [r for n in nodes for r in n.iter(W+"numId") if r.get(W+"val") != "0"]
    if not refs:
        return
    donor = xml(source.package, related(source.package, "numbering"))
    path = part(base, "numbering")
    if path:
        nums = xml(base.package, path)
        base.changes[path] = nums
    else:
        path = "word/numbering.xml"
        nums = ET.Element(W+"numbering", nsmap={"w": W[1:-1]})
        base.create(path, CONTENT_TYPE+"numbering+xml", nums)
        base.link("numbering", path)
    def allocate(tag):
        return 1+max((int(n.get(W+tag+"Id")) for n in nums.findall(W+tag)), default=0)
    def find(tag, key):
        hits = [n for n in donor.findall(W+tag) if n.get(W+tag+"Id") == key]
        if len(hits) != 1:
            raise ValueError("missing or duplicate numbering definition")
        no_dependencies(hits[0])
        if any(ref.get(W+"val") not in styles for ref in hits[0].iter(W+"pStyle", W+"rStyle", W+"styleLink")):
            raise ValueError("apply the referenced numbering styles before appending")
        return deepcopy(hits[0])
    instances, definitions = {}, {}
    for ref in refs:
        key = ref.get(W+"val")
        if key not in instances:
            instance = find("num", key)
            abstract = instance.find(W+"abstractNumId")
            if abstract is None:
                raise ValueError("missing abstract number")
            old = abstract.get(W+"val")
            if old not in definitions:
                definition = find("abstractNum", old)
                if next(definition.iter(W+"lvlPicBulletId", W+"numStyleLink"), None) is not None:
                    raise ValueError("picture bullets and linked numbering styles require review")
                definitions[old] = str(allocate("abstractNum"))
                definition.set(W+"abstractNumId", definitions[old])
                for nsid in definition.findall(W+"nsid"):
                    definition.remove(nsid)
                index = next((i for i, n in enumerate(nums) if n.tag in (W+"num", W+"numIdMacAtCleanup")), len(nums))
                nums.insert(index, definition)
            instances[key] = str(allocate("num"))
            instance.set(W+"numId", instances[key])
            abstract.set(W+"val", definitions[old])
            index = next((i for i, n in enumerate(nums) if n.tag == W+"numIdMacAtCleanup"), len(nums))
            nums.insert(index, instance)
        ref.set(W+"val", instances[key])


def import_styles(base, source, nodes, replace):
    path, foreign = part(base, "styles"), part(source, "styles")
    if not path or not foreign:
        raise ValueError("both documents need style definitions")
    old, new = xml(base.package, path), xml(source.package, foreign)
    def catalog(root):
        items = root.findall(W+"style")
        indexed = {n.get(W+"styleId"): n for n in items}
        if None in indexed or len(indexed) != len(items):
            raise ValueError("missing or duplicate style ID")
        return indexed
    ours, theirs = catalog(old), catalog(new)
    if any(ours[k].get(W+"type") != theirs[k].get(W+"type") for k in ours.keys() & theirs.keys()):
        raise ValueError("style ID reused for a different type")
    if replace:
        adopted = list(theirs.values())
        no_dependencies(new)
        for k, node in ours.items():
            if k not in theirs:
                if node.get(W+"default") in ("1", "on", "true"):
                    raise ValueError("default style IDs differ")
                new.append(deepcopy(node))
        base.changes[path] = new
        for role in ("theme", "fontTable"):
            src, dst = part(source, role), part(base, role)
            if not src:
                continue
            value = xml(source.package, src)
            no_dependencies(value)
            if dst:
                no_dependencies(xml(base.package, dst))
                base.changes[dst] = value
            else:
                mime = ("application/vnd.openxmlformats-officedocument.theme+xml" if role == "theme"
                        else CONTENT_TYPE+"fontTable+xml")
                base.create(src, mime, value)
                base.link(role, src)
    else:
        adopted = []
        def numbered(style, catalog):
            seen = set()
            while style is not None:
                if style in seen:
                    raise ValueError("cyclic style dependency")
                seen.add(style)
                if style.find(W+"pPr/"+W+"numPr") is not None:
                    return True
                parent = style.find(W+"basedOn")
                style = catalog.get(parent.get(W+"val")) if parent is not None else None
            return False

        used = {c.get(W+"val") for c in base.doc.iter(W+"pStyle", W+"rStyle", W+"tblStyle")}
        pending = [c.get(W+"val") for n in nodes for c in n.iter(W+"pStyle", W+"rStyle", W+"tblStyle")]
        while pending:
            key = pending.pop()
            if key in ours:
                if key in theirs and numbered(ours[key], ours) != numbered(theirs[key], theirs):
                    raise ValueError("shared style has conflicting numbering")
                continue
            if key not in theirs:
                # Native built-in styles may be referenced before Word materializes their definitions.
                if key in used or key in {"Hyperlink", "FootnoteText", "FootnoteReference",
                                          "EndnoteText", "EndnoteReference", "Caption"}:
                    continue
                raise ValueError("undefined style "+str(key))
            style = deepcopy(theirs[key])
            if style.get(W+"default") in ("1", "on", "true"):
                raise ValueError("default style IDs differ")
            no_dependencies(style)
            adopted.append(style)
            old.append(style)
            ours[key] = style
            pending.extend(c.get(W+"val") for c in style.iter(W+"basedOn", W+"link", W+"next"))
        if adopted:
            base.changes[path] = old
    import_lists(base, source, [*nodes, *adopted], ours.keys() | (theirs.keys() if replace else set()))
    return len(adopted)


def rewire(base, source, incoming, oldpart, newpart):
    refs = [(n, k) for obj in incoming for n in obj.iter() for k in n.attrib if k.startswith(RID)]
    if not refs:
        return
    old = xml(source.package, relpath(oldpart))
    path = relpath(newpart)
    if newpart == MAIN:
        rels = base.rels
    elif path in base.package.namelist():
        rels = xml(base.package, path)
    else:
        rels = ET.Element(REL+"Relationships", nsmap={None: REL[1:-1]})
    base.changes[path] = rels
    taken = {r.get("Id") for r in rels}
    transferred = {}
    for n, attr in refs:
        key = n.get(attr)
        if key not in transferred:
            matches = [r for r in old if r.get("Id") == key]
            if len(matches) != 1:
                raise ValueError("unresolved or duplicate source relationship")
            rel = deepcopy(matches[0])
            if (rel.get("Type") != RID[1:-1]+"/hyperlink" or rel.get("TargetMode") != "External"
                    or attr != RID+"id" or n.tag != W+"hyperlink"):
                raise ValueError("append supports text hyperlinks, not other linked objects")
            verify_url(rel.get("Target", ""))
            rid = next(f"rId{i}" for i in range(1, len(taken)+2) if f"rId{i}" not in taken)
            taken.add(rid)
            rel.set("Id", rid)
            rels.append(rel)
            transferred[key] = rid
        n.set(attr, transferred[key])


def append_notes(base, source, body, kind):
    refs = list(body.iter(W+kind+"Reference"))
    if not refs:
        return []
    role = kind+"s"
    foreign = related(source.package, role)
    old = xml(source.package, foreign)
    path = part(base, role)
    if path:
        notes = xml(base.package, path)
        base.changes[path] = notes
    else:
        path = "word/"+role+".xml"
        notes = ET.Element(W+role, nsmap={"w": W[1:-1]})
        for n in old.findall(W+kind):
            if n.get(W+"type", "normal") != "normal":
                no_dependencies(n)
                notes.append(deepcopy(n))
        base.create(path, CONTENT_TYPE+role+"+xml", notes)
        base.link(role, path)
    copied = []
    seen = set()
    start = max(1, unique(notes, kind))
    for i, ref in enumerate(refs, start):
        key = ref.get(W+"id")
        matches = [n for n in old.findall(W+kind) if n.get(W+"id") == key and n.get(W+"type", "normal") == "normal"]
        if not key or key in seen or len(matches) != 1:
            raise ValueError("ambiguous or missing source note")
        seen.add(key)
        note = deepcopy(matches[0])
        note.set(W+"id", str(i))
        ref.set(W+"id", str(i))
        notes.append(note)
        copied.append(note)
    rewire(base, source, copied, foreign, path)
    return copied


def append(base, source):
    body = base.doc.find(W+"body")
    extra = deepcopy(source.doc.find(W+"body"))
    if body is None or extra is None:
        raise ValueError("missing document body")
    end = extra.find(W+"sectPr")
    if end is not None:
        extra.remove(end)
    if not len(extra) or any(n.tag not in (W+"p", W+"tbl") for n in extra):
        raise ValueError("append requires paragraphs and tables")
    notes = [n for kind in ("footnote", "endnote") for n in append_notes(base, source, extra, kind)]
    roots = [extra, *notes]
    protected = {W+k for k in ("sectPr", "fldSimple", "fldChar", "commentReference", "commentRangeStart",
                                "commentRangeEnd", "sdt", "drawing", "pict", "object", "customXml", "altChunk")}
    for root in roots:
        if next(root.iter(*protected), None) is not None or next(revisions(root), None) is not None:
            raise ValueError("resolve sections, fields, drawings, comments, controls and revisions before appending")
        for p in root.iter(W+"p"):
            for key in ("paraId", "textId"):
                p.attrib.pop(W14+key, None)
    names = set()
    identifier = 1
    for path in stories(base.package):
        current = base.doc if path == MAIN else xml(base.package, path)
        names.update(n.get(W+"name", "").casefold() for n in current.iter(W+"bookmarkStart"))
        identifier = max(identifier, unique(current, "bookmarkStart"))
    for root in roots:
        keys = {}
        for n in root.iter(W+"bookmarkStart", W+"bookmarkEnd"):
            key = n.get(W+"id")
            if n.tag == W+"bookmarkStart":
                label = n.get(W+"name", "").casefold()
                if not label or label in names or key is None or key in keys:
                    raise ValueError("ambiguous bookmark name or ID")
                names.add(label)
                keys[key] = str(identifier)
                identifier += 1
                n.set(W+"id", keys[key])
            elif key in keys:
                n.set(W+"id", keys.pop(key))
            else:
                raise ValueError("unmatched bookmark")
        if keys:
            raise ValueError("unclosed bookmark")
    for root in roots:
        if any(n.get(W+"anchor", "").casefold() not in names for n in root.iter(W+"hyperlink")
               if n.get(W+"anchor")):
            raise ValueError("unresolved internal link")
    rewire(base, source, [extra], MAIN, MAIN)
    styles = import_styles(base, source, roots, False)
    count = len(extra)
    where = body.index(body.find(W+"sectPr")) if body.find(W+"sectPr") is not None else len(body)
    if where and body[where-1].tag == extra[0].tag == W+"tbl":
        extra.insert(0, ET.Element(W+"p"))
    body[where:where] = list(extra)
    return {"blocks": count, "notes": len(notes), "styles": styles}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("append", "styles"))
    for name in ("document", "source", "output"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    with ZipFile(args.document) as dest, ZipFile(args.source) as donor:
        base, source = Parts(dest), Parts(donor)
        require_untracked(settings(base)[1])
        if args.action == "styles":
            base.changes = {}
            result = {"styles": import_styles(base, source, [], True)}
        else:
            result = append(base, source)
        save(dest, args.output, base.changes)
        print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, OSError, ValueError, KeyError, ET.LxmlError) as exc:
        raise SystemExit(str(exc)) from None
