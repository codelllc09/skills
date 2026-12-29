"""Anchored Word comments and replies linked by the last paragraph ID."""
from datetime import datetime, timezone
import re
from lxml import etree as ET

from package_io import CT, REL, TYPES, relpath, target, xml

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"
W15 = "{http://schemas.microsoft.com/office/word/2012/wordml}"
CID = "{http://schemas.microsoft.com/office/word/2016/wordml/cid}"
CEX = "{http://schemas.microsoft.com/office/word/2018/wordml/cex}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
MAIN = "word/document.xml"
COMMENTS = "word/comments.xml"
EXT = "word/commentsExtended.xml"
RELS = relpath(MAIN)
TYPES_PREFIX = "application/vnd.openxmlformats-officedocument.wordprocessingml."


def last(node):
    paragraphs = list(node.iter(W+"p"))
    if not paragraphs:
        raise ValueError("comment without a paragraph")
    return paragraphs[-1]


def paths(package):
    rels = xml(package, RELS) if RELS in package.namelist() else []
    linked = {}
    for rel in rels:
        kind = rel.get("Type", "").rsplit("/", 1)[-1]
        if kind not in ("comments", "commentsExtended", "commentsIds", "commentsExtensible"):
            continue
        if rel.get("TargetMode") == "External" or kind in linked:
            raise ValueError("ambiguous comment relationships")
        linked[kind] = target(MAIN, rel.get("Target"))
    return linked


def companions(package, linked, pids):
    """Validate the two optional mappings before editing modern comments."""
    if "commentsIds" not in linked:
        if "commentsExtensible" in linked:
            raise ValueError("commentsExtensible without commentsIds")
        return None, None
    ids = xml(package, linked["commentsIds"])
    rows = ids.findall(CID+"commentId")
    para = [r.get(CID+"paraId") for r in rows]
    stable = [r.get(CID+"durableId") for r in rows]
    if (ids.tag != CID+"commentsIds" or set(para) != set(pids) or len(set(para)) != len(para)
            or any(not re.fullmatch("[a-fA-F0-9]{8}", v or "") for v in para+stable)
            or len({v.upper() for v in stable}) != len(stable)):
        raise ValueError("inconsistent paragraph or durable comment IDs")
    extra = None
    if "commentsExtensible" in linked:
        extra = xml(package, linked["commentsExtensible"])
        used = [r.get(CEX+"durableId") for r in extra.findall(CEX+"commentExtensible")]
        if (extra.tag != CEX+"commentsExtensible" or not set(used) <= set(stable)
                or len(used) != len(set(used))):
            raise ValueError("invalid commentsExtensible links")
    return ids, extra


def read_comments(package):
    linked = paths(package)
    if "comments" not in linked:
        if COMMENTS in package.namelist():
            raise ValueError("unlinked comments part")
        return
    name = linked["comments"]
    comments = xml(package, name).findall(W+"comment")
    by_para = {last(c).get(W14+"paraId"): c.get(W+"id") for c in comments if last(c).get(W14+"paraId")}
    if len(by_para) != sum(bool(last(c).get(W14+"paraId")) for c in comments):
        raise ValueError("duplicate paragraph ID across comments")
    identifiers = [c.get(W+"id") for c in comments]
    if None in identifiers or len(set(identifiers)) != len(comments):
        raise ValueError("missing or duplicate comment ID")
    companions(package, linked, [last(c).get(W14+"paraId") for c in comments])
    links, resolved, seen_pids = {}, set(), set()
    if "commentsExtended" in linked:
        for ex in xml(package, linked["commentsExtended"]).findall(W15+"commentEx"):
            pid = ex.get(W15+"paraId")
            if pid not in by_para or pid in seen_pids:
                raise ValueError("unknown or duplicate commentsExtended paragraph")
            seen_pids.add(pid)
            parent = ex.get(W15+"paraIdParent")
            if pid in by_para and ex.get(W15+"done") in ("1", "true", "on"):
                resolved.add(by_para[pid])
            if parent:
                if parent not in by_para or pid not in by_para or pid == parent:
                    raise ValueError("invalid parent link in commentsExtended.xml")
                links[by_para[pid]] = by_para[parent]
    for child in links:
        seen = set()
        while child in links:
            if child in seen:
                raise ValueError("cyclic comment replies")
            seen.add(child)
            child = links[child]
    for c in comments:
        identifier = c.get(W+"id")
        message = "\n".join("".join(t.text or "" for t in p.iter(W+"t")) for p in c.iter(W+"p"))
        row = dict(part=name, comment=identifier, author=c.get(W+"author"), text=message)
        if identifier in links:
            row["parent"] = links[identifier]
        if identifier in resolved:
            row["resolved"] = True
        yield row


def ensure_part(package, changes, name, extended=False):
    kind = "commentsExtended" if extended else "comments"
    reltype = ("http://schemas.microsoft.com/office/2011/relationships/commentsExtended" if extended else
               "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments")
    if RELS not in changes:
        changes[RELS] = xml(package, RELS) if RELS in package.namelist() else ET.Element(
            REL+"Relationships", nsmap={None: REL[1:-1]})
        changes[TYPES] = xml(package, TYPES)
    rels = changes[RELS]
    existing = [target(MAIN, r.get("Target")) for r in rels if r.get("Type") == reltype]
    if existing:
        if existing != [name]:
            raise ValueError("nonstandard comment part path")
        root = xml(package, name)
    else:
        if name in package.namelist():
            raise ValueError("unlinked comments part")
        used = {r.get("Id") for r in rels}
        rid = next(f"rId{i}" for i in range(1, len(used)+2) if f"rId{i}" not in used)
        ET.SubElement(rels, REL+"Relationship", Id=rid, Type=reltype, Target=name.split("/")[-1])
        ET.SubElement(changes[TYPES], CT+"Override", PartName="/"+name, ContentType=TYPES_PREFIX+kind+"+xml")
        root = (ET.Element(W15+"commentsEx", nsmap={"w15": W15[1:-1]}) if extended
                else ET.Element(W+"comments", nsmap={"w": W[1:-1]}))
    changes[name] = root
    return root


def link_replies(comments, extended, new, parent):
    # Word links replies with paragraph IDs, not the numeric comment IDs.
    ns = {**comments.nsmap, "w14": W14[1:-1], "mc": MC[1:-1]}
    root = ET.Element(comments.tag, attrib=dict(comments.attrib), nsmap=ns)
    root.extend(list(comments))
    ignored = root.get(MC+"Ignorable", "").split()
    if "w14" not in ignored:
        root.set(MC+"Ignorable", " ".join([*ignored, "w14"]))
    ids = {p.get(W14+"paraId") for p in root.iter(W+"p")}
    used = {e.get(W15+"paraId"): e for e in extended.iter(W15+"commentEx")}
    links = {}
    next_id = 1
    for comment in root.findall(W+"comment"):
        p = last(comment)
        pid = p.get(W14+"paraId")
        if not pid:
            while f"{next_id:08X}" in ids or f"{next_id:08X}" in used:
                next_id += 1
            pid = f"{next_id:08X}"
            p.set(W14+"paraId", pid)
            ids.add(pid)
        if pid not in used:
            used[pid] = ET.SubElement(extended, W15+"commentEx", {W15+"paraId": pid, W15+"done": "0"})
        links[comment.get(W+"id")] = pid
    if parent is not None:
        if parent == new or parent not in links:
            raise ValueError("unknown parent comment")
        used[links[new]].set(W15+"paraIdParent", links[parent])
    return root


def thread_state(package, thread, state, expected):
    """Resolve or reopen a root comment without changing messages, authors or anchors."""
    linked = paths(package)
    rows = [r for r in read_comments(package) if r["comment"] == thread and "parent" not in r]
    if len(rows) != 1 or (expected is not None and rows[0]["text"] != expected):
        raise ValueError("choose a matching root comment")
    done = state == "resolve"
    if rows[0].get("resolved", False) == done:
        raise ValueError("comment already in requested state")
    name = linked["comments"]
    comments = xml(package, name)
    changes = {}
    ext = linked.get("commentsExtended", EXT)
    if "commentsExtended" in linked:
        extra = xml(package, ext)
        if extra.tag != W15+"commentsEx":
            raise ValueError("invalid commentsExtended")
        changes[ext] = extra
    else:
        extra = ensure_part(package, changes, ext, extended=True)
    root, = [c for c in comments.findall(W+"comment") if c.get(W+"id") == thread]
    pid = last(root).get(W14+"paraId")
    if not pid or not any(n.get(W15+"paraId") == pid for n in extra.findall(W15+"commentEx")):
        changes[name] = link_replies(comments, extra, None, None)
        pid = last(root).get(W14+"paraId")
    entry, = [n for n in extra.findall(W15+"commentEx") if n.get(W15+"paraId") == pid]
    entry.set(W15+"done", "1" if done else "0")
    return changes


def edit_message(package, args):
    """Edit an existing plain comment without changing the last paragraph ID used by replies."""
    rows = [row for row in read_comments(package) if row["comment"] == args.id]
    if (len(rows) != 1 or rows[0]["text"] != args.expect or not args.message.strip()
            or any(c in args.message for c in "\r\n\t")):
        raise ValueError("confirm the existing comment and provide one line of text")
    path = rows[0]["part"]
    root = xml(package, path)
    comment, = [n for n in root if n.get(W+"id") == args.id]
    if (any(n.tag != W+"p" for n in comment)
            or any(n.tag not in (W+"pPr", W+"r") for p in comment for n in p)
            or any(n.tag not in (W+"t", W+"rPr", W+"annotationRef") for r in comment.iter(W+"r") for n in r)
            or next(comment.iter(W+"rPrChange", W+"pPrChange"), None) is not None):
        raise ValueError("structured comment requires manual review")
    texts = list(comment[-1].iter(W+"t"))
    if not texts or not args.append and len(comment) != 1:
        raise ValueError("replace one plain paragraph or append to the last one")
    if args.append:
        node = texts[-1]
        node.text = (node.text or "")+args.message
    else:
        node = texts[0]
        node.text = args.message
        for t in texts[1:]:
            t.text = ""
    node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    return {path: root}


def add(package, changes, args):
    if not args.message.strip():
        raise ValueError("comment may not be empty")
    linked = paths(package)
    if "comments" in linked:
        list(read_comments(package))
    name = linked.get("comments", COMMENTS)
    comments = ensure_part(package, changes, name)
    mapping, extra = companions(package, linked, [last(c).get(W14+"paraId") for c in comments.findall(W+"comment")])
    ids = [int(c.get(W+"id")) for c in comments.findall(W+"comment")]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate comment ID")
    identifier = str(max(ids+[-1])+1)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    node = ET.SubElement(comments, W+"comment", {W+"id": identifier, W+"author": args.author,
                                               W+"date": stamp, W+"initials": ""})
    for i, line in enumerate(args.message.splitlines()):
        p = ET.SubElement(node, W+"p")
        ET.SubElement(ET.SubElement(p, W+"pPr"), W+"pStyle", {W+"val": "CommentText"})
        if i == 0:
            mark = ET.SubElement(p, W+"r")
            ET.SubElement(ET.SubElement(mark, W+"rPr"), W+"rStyle", {W+"val": "CommentReference"})
            ET.SubElement(mark, W+"annotationRef")
        t = ET.SubElement(ET.SubElement(p, W+"r"), W+"t")
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t.text = line
    if args.action == "reply" or "commentsExtended" in linked or "commentsIds" in linked:
        extended = ensure_part(package, changes, linked.get("commentsExtended", EXT), extended=True)
        changes[name] = link_replies(comments, extended, identifier, getattr(args, "parent", None))
    if mapping is not None:
        used = {int(e.get(CID+"durableId"), 16) for e in mapping.findall(CID+"commentId")}
        fresh = next(i for i in range(1, len(used)+2) if i not in used)
        stable = f"{fresh:08X}"
        ET.SubElement(mapping, CID+"commentId", {CID+"paraId": last(node).get(W14+"paraId"),
                                                CID+"durableId": stable})
        changes[linked["commentsIds"]] = mapping
        if extra is not None:
            ET.SubElement(extra, CEX+"commentExtensible", {CEX+"durableId": stable, CEX+"dateUtc": stamp})
            changes[linked["commentsExtensible"]] = extra
    return identifier


def anchor_reply(root, parent, identifier):
    """Keep the same range as the parent. A point comment only needs a reference."""
    def marks(tag):
        return [n for n in root.iter(W+tag) if n.get(W+"id") == parent]
    refs = marks("commentReference")
    starts, ends = marks("commentRangeStart"), marks("commentRangeEnd")
    if (len(refs) != 1 or len(starts) != len(ends) or len(starts) > 1
            or refs[0].getparent().tag != W+"r"):
        raise ValueError("missing or ambiguous parent anchor")
    attrs = {W+"id": identifier}
    if starts:
        if [m for m in root.iter(W+"commentRangeStart", W+"commentRangeEnd")
                if m.get(W+"id") == parent] != [starts[0], ends[0]]:
            raise ValueError("reversed comment range")
        starts[0].addnext(ET.Element(W+"commentRangeStart", attrs))
        ends[0].addprevious(ET.Element(W+"commentRangeEnd", attrs))
    run = ET.Element(W+"r")
    ET.SubElement(ET.SubElement(run, W+"rPr"), W+"rStyle", {W+"val": "CommentReference"})
    ET.SubElement(run, W+"commentReference", attrs)
    refs[0].getparent().addnext(run)


def unanchor(package, stories, changes, selected=None):
    for path in stories:
        root = xml(package, path)
        for mark in list(root.iter(W+"commentRangeStart", W+"commentRangeEnd", W+"commentReference")):
            if selected is not None and mark.get(W+"id") not in selected:
                continue
            parent = mark.getparent()
            parent.remove(mark)
            if parent.tag == W+"r" and all(c.tag == W+"rPr" for c in parent):
                parent.getparent().remove(parent)
            changes[path] = root


def remove_threads(package, linked, stories, thread):
    rows = list(read_comments(package))
    selected = {r["comment"] for r in rows if "parent" not in r
                and (r["comment"] == thread if thread is not None else r.get("resolved"))}
    if not selected:
        raise ValueError("no matching root comment or resolved thread")
    while True:
        children = {r["comment"] for r in rows if r.get("parent") in selected} - selected
        if not children:
            break
        selected.update(children)
    if len(selected) == len(rows):
        return remove_comments(package, stories)
    comments = xml(package, linked["comments"])
    nodes = comments.findall(W+"comment")
    ids, extra = companions(package, linked, [last(c).get(W14+"paraId") for c in nodes])
    changes = {linked["comments"]: comments}
    pids = set()
    for node in nodes:
        if node.get(W+"id") in selected:
            if any(k.startswith("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}")
                   for e in node.iter() for k in e.attrib):
                raise ValueError("selected thread has linked content; review attachments first")
            pids.add(last(node).get(W14+"paraId"))
            comments.remove(node)
    stable = set()
    if "commentsExtended" in linked:
        extended = xml(package, linked["commentsExtended"])
        for item in extended.findall(W15+"commentEx"):
            if item.get(W15+"paraId") in pids:
                extended.remove(item)
        changes[linked["commentsExtended"]] = extended
    if ids is not None:
        for item in ids.findall(CID+"commentId"):
            if item.get(CID+"paraId") in pids:
                stable.add(item.get(CID+"durableId"))
                ids.remove(item)
        changes[linked["commentsIds"]] = ids
    if extra is not None:
        for item in extra.findall(CEX+"commentExtensible"):
            if item.get(CEX+"durableId") in stable:
                extra.remove(item)
        changes[linked["commentsExtensible"]] = extra
    unanchor(package, stories, changes, selected)
    return changes, set(package.namelist())


def remove_comments(package, stories, thread=None, resolved=False):
    """Remove standard comment parts, their relationships and inline references."""
    names = set(package.namelist())
    linked = paths(package)
    if "comments" not in linked:
        raise ValueError("no linked comments part")
    if thread is not None or resolved:
        return remove_threads(package, linked, stories, thread)
    removed = set(linked.values())
    if not removed.issubset(names) or xml(package, linked["comments"]).tag != W+"comments":
        raise ValueError("invalid comments part")
    for name in list(removed):
        rel = relpath(name)
        if rel in names:
            if any(r.get("TargetMode") != "External" for r in xml(package, rel)):
                raise ValueError("comments contain attachments; review linked parts before removal")
            removed.add(rel)
    rels = xml(package, RELS)
    types = xml(package, TYPES)
    changes = {RELS: rels, TYPES: types}
    for rel in list(rels):
        if rel.get("TargetMode") != "External" and target(MAIN, rel.get("Target")) in removed:
            rels.remove(rel)
    for entry in list(types):
        if entry.get("PartName", "").lstrip("/") in removed:
            types.remove(entry)
    unanchor(package, stories, changes)
    return changes, names-removed
