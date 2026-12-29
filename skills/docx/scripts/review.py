"""Inspect, format, comment on or track a unique passage in a Word story."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET
from package_io import xml, save
from formatting import MC, W14, format_run, options, paragraphs, put, related, uses_effects

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SPACE = "{http://www.w3.org/XML/1998/namespace}space"
MAIN = "word/document.xml"
STORY = re.compile(r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml")
TEXT = (W+"t", W+"delText", W+"tab", W+"br", W+"cr")
EDITS = (W+"ins", W+"del", W+"moveFrom", W+"moveTo")


def text(node):
    tokens = {W+"tab": "\t", W+"br": "\n", W+"cr": "\n"}
    return "".join(c.text or "" if c.tag in (W+"t", W+"delText") else tokens.get(c.tag, "")
                   for c in node.iter())


def properties(node):
    if node is None:
        return {}
    result = {ET.QName(k).localname: v for k, v in node.attrib.items()}
    if len(node) and node.tag.startswith(W14):
        result["children"] = [{ET.QName(n).localname: properties(n)} for n in node if isinstance(n.tag, str)]
    return result


def describe(p, detail):
    pieces = []
    for node in p.iter(*TEXT):
        if next(node.iterancestors(W+"p")) is not p:
            continue
        rev = next(node.iterancestors(*EDITS), None)
        piece = {"text": text(node)}
        if rev is not None:
            piece.update(change=ET.QName(rev).localname, author=rev.get(W+"author"), id=rev.get(W+"id"))
        if detail:
            run = next(node.iterancestors(W+"r"), None)
            rp = run.find(W+"rPr") if run is not None else None
            if rp is not None:
                piece["format"] = {ET.QName(c).localname: properties(c) for c in rp if isinstance(c.tag, str)}
        pieces.append(piece)
    return pieces


def selected(package, part):
    names = [p for p in package.namelist() if STORY.fullmatch(p)]
    if part == "all":
        return names
    if part not in names:
        raise ValueError("expected a Word text part present in this file")
    return [part]


def inspect(package, args):
    found = False
    part = args.part or (MAIN if args.paragraph is not None else "all")
    for path in selected(package, part):
        root = xml(package, path)
        for i, p in enumerate(root.iter(W+"p"), 1):
            if args.paragraph is not None and i != args.paragraph:
                continue
            found = True
            row = dict(part=path, paragraph=i, pieces=describe(p, args.paragraph is not None))
            branch = next(p.iterancestors(MC+"Choice", MC+"Fallback"), None)
            if branch is not None:
                row["branch"] = ET.QName(branch).localname
            anchors = [r.get(W+"id") for r in p.iter(W+"commentReference")]
            if anchors:
                row["comments"] = anchors
            if args.paragraph is not None:
                row["paragraph_format"] = {ET.QName(c).localname: properties(c)
                                           for c in p.findall(W+"pPr/*") if isinstance(c.tag, str)}
            yield row
            if args.paragraph is not None:
                break
    if args.paragraph is not None and not found:
        raise ValueError("paragraph out of range")
    if args.paragraph is None and part == "all":
        from comments import read_comments
        yield from read_comments(package)


def slice_run(run, value, deleted=False):
    result = deepcopy(run)
    t = result.find(W+"t")
    t.tag = W + ("delText" if deleted else "t")
    t.text = value
    if value != value.strip():
        t.set(SPACE, "preserve")
    return result


def span(root, paragraph, old, *, paired=False):
    if not old or paragraph < 1:
        raise ValueError("expected nonempty text and a positive paragraph number")
    # Fields can begin in an earlier paragraph and continue into this paragraph.
    p, depth, index = None, 0, 0
    for node in root.iter(W+"p", W+"fldChar"):
        if node.tag == W+"p":
            index += 1
            if index == paragraph:
                p = node
                break
        else:
            depth += {"begin": 1, "end": -1}.get(node.get(W+"fldCharType"), 0)
    if p is None:
        raise ValueError("paragraph out of range")
    if not paired and next(p.iterancestors(MC+"AlternateContent"), None) is not None:
        raise ValueError("cannot edit a compatibility copy independently")
    if next(p.iterancestors(W+"del", W+"ins", W+"moveFrom", W+"moveTo", W+"sdt", W+"fldSimple"), None) is not None:
        raise ValueError("the selected paragraph belongs to a control, field or revision")
    spans = []
    for item in p:
        # Count visible text even inside a protected object, but never flatten it.
        value = "".join(text(t) for t in item.iter(*TEXT)
                        if next(t.iterancestors(W+"p")) is p
                        and next(t.iterancestors(W+"del", W+"moveFrom"), None) is None)
        plain = (not depth and item.tag == W+"r" and len(item.findall(W+"t")) == 1
                 and all(c.tag in (W+"rPr", W+"t") for c in item)
                 and item.find(W+"rPr/"+W+"rPrChange") is None)
        spans.append((item, value, plain))
        for field in item.iter(W+"fldChar"):
            if next(field.iterancestors(W+"p")) is p:
                depth += {"begin": 1, "end": -1}.get(field.get(W+"fldCharType"), 0)
    original = "".join(value for _, value, _ in spans)
    start = original.find(old)
    if start < 0 or start != original.rfind(old):
        raise ValueError("search text must occur exactly once in the selected paragraph")
    end = start + len(old)
    offset = 0
    affected = []
    for run, value, plain in spans:
        if start < offset + len(value) and offset < end:
            if not plain:
                raise ValueError("selection touches a field, link, revision or anchor")
            affected.append((run, value, max(0, start-offset), min(len(value), end-offset)))
        offset += len(value)
    return p, affected


def amend(root, args, comment_id=None):
    p, affected = span(root, args.paragraph, args.old, paired=True)
    alt = next(p.iterancestors(MC+"AlternateContent"), None)
    if alt is not None:
        if (args.action not in ("replace", "insert", "format") or getattr(args, "author", None) or
                next(alt.iterancestors(MC+"AlternateContent"), None) is not None):
            raise ValueError("use plain text or direct formatting for a mirrored text box")
        bodies = list(alt.iter(W+"txbxContent"))
        if (len(bodies) != 2 or len(alt.findall(MC+"Choice")) != 1 or
                next(bodies[0].iterancestors(MC+"Choice"), None) is None or
                next(bodies[1].iterancestors(MC+"Fallback"), None) is None or
                p.getparent() is not bodies[0] or any(n.tag != W+"p" for body in bodies for n in body) or
                any(next(body.iter(W+"pPrChange", W+"rPrChange", W+"tbl", *EDITS), None) is not None
                    for body in bodies) or [text(n) for n in bodies[0]] != [text(n) for n in bodies[1]]):
            raise ValueError("choose the primary paragraph of an unambiguous text box with matching fallback text")
        secondary = bodies[1][bodies[0].index(p)]
        number = next(i for i, n in enumerate(root.iter(W+"p"), 1) if n is secondary)
        _, other = span(root, number, args.old, paired=True)
        apply_span(secondary, other, args, None)
        # Older Office readers may otherwise display the cached pre-edit drawing.
        legacy = bodies[1].getparent().getparent()
        legacy.attrib.pop("{urn:schemas-microsoft-com:office:office}gfxdata", None)
    apply_span(p, affected, args, comment_id)


def apply_span(p, affected, args, comment_id):
    root = p.getroottree().getroot()
    first, last = affected[0], affected[-1]
    changes = []
    if first[2]:
        changes.append(slice_run(first[0], first[1][:first[2]]))
    if args.action == "format":
        if uses_effects(args) and not any(root.nsmap.get(ns) == W14[1:-1]
                                          for ns in root.get(MC+"Ignorable", "").split()):
            raise ValueError("text effects require an existing Word 2010 extension namespace")
        changes.extend(format_run(slice_run(r, v[a:b]), args) for r, v, a, b in affected)
    elif args.action == "insert":
        if not args.new or any(c in args.new for c in "\r\n\t"):
            raise ValueError("provide inline text to insert after the selection")
        changes.extend(slice_run(r, v[a:b]) for r, v, a, b in affected)
        added = slice_run(last[0], args.new)
        if args.author:
            rid = max((int(x) for n in root.iter() if (x := n.get(W+"id", "")).isdigit()), default=0)+1
            change = ET.Element(W+"ins", {W+"id": str(rid), W+"author": args.author,
                                          W+"date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
            change.append(added)
            changes.append(change)
        else:
            changes.append(added)
    elif args.action == "comment":
        attrs = {W+"id": comment_id}
        changes.append(ET.Element(W+"commentRangeStart", attrs))
        changes.extend(slice_run(r, v[a:b]) for r, v, a, b in affected)
        changes.append(ET.Element(W+"commentRangeEnd", attrs))
        run = ET.Element(W+"r")
        ET.SubElement(ET.SubElement(run, W+"rPr"), W+"rStyle", {W+"val": "CommentReference"})
        ET.SubElement(run, W+"commentReference", attrs)
        changes.append(run)
    elif args.old == args.new or any(c in args.new for c in "\r\n\t"):
        raise ValueError("provide distinct inline text")
    elif args.author:
        next_id = 1 + max((int(x) for node in root.iter() if (x := node.get(W+"id", "")).isdigit()), default=0)
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for tag, values in (("del", [slice_run(r, v[a:b], True) for r, v, a, b in affected]),
                            ("ins", [slice_run(first[0], args.new)] if args.new else [])):
            if values:
                change = ET.Element(W+tag, {W+"id": str(next_id), W+"author": args.author, W+"date": stamp})
                change.extend(values)
                changes.append(change)
                next_id += 1
    elif args.new:
        changes.append(slice_run(first[0], args.new))
    if last[3] < len(last[1]):
        changes.append(slice_run(last[0], last[1][last[3]:]))
    index = p.index(first[0])
    for run, *_ in affected:
        p.remove(run)
    p[index:index] = changes


def resolve(root, keep, author):
    revisions = [node for node in root.iter(W+"del", W+"ins")
                 if author is None or node.get(W+"author") == author]
    for rev in revisions:
        tag = W + ("delText" if rev.tag == W+"del" else "t")
        if (rev.getparent().tag != W+"p" or not len(rev) or
                any(r.tag != W+"r" or any(c.tag not in (W+"rPr", tag) for c in r) for r in rev)):
            raise ValueError("unsupported structural or nested revision")
        if rev.tag == W+keep:
            for t in rev.iter(W+"delText"):
                t.tag = W+"t"
            for r in list(rev):
                rev.addprevious(r)
        rev.getparent().remove(rev)
    return len(revisions)


def tracking(package, changes, enable):
    """Switch future Word tracking only on request, independently of recorded edits."""
    path = related(package, "settings")
    root = xml(package, path)
    if root.tag != W+"settings" or len(root.findall(W+"trackRevisions")) > 1:
        raise ValueError("invalid document settings")
    guard = root.find(W+"documentProtection")
    if guard is not None and guard.get(W+"enforcement") not in ("false", "off", "0"):
        raise ValueError("document protection prevents changing tracking")
    flag = root.find(W+"trackRevisions")
    if not enable:
        if flag is None:
            return
        root.remove(flag)
    else:
        put(root, "trackRevisions", val=1)
    changes[path] = root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("inspect", "replace", "insert", "format", "paragraph", "comment", "reply", "remove-comments",
                   "thread", "accept", "reject", "check"):
        cmd = commands.add_parser(action)
        cmd.add_argument("source", type=Path)
        if action not in ("inspect", "check"):
            cmd.add_argument("output", type=Path)
        if action in ("inspect", "replace", "insert", "format", "paragraph", "accept", "reject"):
            cmd.add_argument("--part", default=None if action == "inspect" else MAIN)
        if action == "inspect":
            cmd.add_argument("--paragraph", type=int, help="one-based paragraph, including direct formatting")
        if action in ("accept", "reject"):
            cmd.add_argument("--author", help="resolve only this reviewer's revisions")
            cmd.add_argument("--stop-tracking", action="store_true")
        if action in ("replace", "insert", "format", "paragraph", "comment"):
            cmd.add_argument("paragraph", type=int)
            if action != "paragraph":
                cmd.add_argument("old")
        if action in ("replace", "insert", "format", "paragraph"):
            cmd.add_argument("--all-linked", action="store_true", help="edit every use of a shared header/footer")
        if action in ("replace", "insert"):
            cmd.add_argument("--enable-tracking", action="store_true")
            cmd.add_argument("new")
            mode = cmd.add_mutually_exclusive_group(required=True)
            mode.add_argument("--author", help="record a tracked edit with this author")
            mode.add_argument("--plain", action="store_true", help="edit without tracking")
        if action in ("format", "paragraph"):
            options(cmd, action)
        if action == "reply":
            cmd.add_argument("parent", help="existing comment id")
        if action == "thread":
            cmd.add_argument("root", help="existing root comment id")
            cmd.add_argument("state", choices=("resolve", "reopen"))
            cmd.add_argument("--expect", help="expected full comment text")
        if action == "remove-comments":
            scope = cmd.add_mutually_exclusive_group()
            scope.add_argument("--thread", help="remove this root comment and its replies")
            scope.add_argument("--resolved", action="store_true", help="only remove resolved threads")
        if action in ("comment", "reply"):
            cmd.add_argument("message")
            cmd.add_argument("--author", required=True)
        if action == "check":
            cmd.add_argument("--original", type=Path, help="require reversible text edits against this file")
            cmd.add_argument("--author", help="only this author may introduce new revisions")
            cmd.add_argument("--clean", action="store_true", help="fail on remaining revisions and comments")
    args = parser.parse_args()
    if getattr(args, "author", None) is not None and not args.author.strip():
        raise ValueError("provide a reviewer's name")
    with ZipFile(args.source) as package:
        if args.action == "inspect":
            for row in inspect(package, args):
                print(json.dumps(row, ensure_ascii=False))
            return
        if args.action == "check":
            from history import check
            raise SystemExit(check(package, args))
        if args.action == "thread":
            from comments import thread_state
            save(package, args.output, thread_state(package, args.root, args.state, args.expect))
            return
        if args.action == "remove-comments":
            from comments import remove_comments
            changes, keep = remove_comments(package, selected(package, "all"), args.thread, args.resolved)
            save(package, args.output, changes, keep=keep)
            return
        changes = {}
        if args.action in ("comment", "reply"):
            from comments import add, anchor_reply
            identifier = add(package, changes, args)
            changes[MAIN] = xml(package, MAIN)
            if args.action == "comment":
                amend(changes[MAIN], args, identifier)
            else:
                anchor_reply(changes[MAIN], args.parent, identifier)
        elif args.action in ("replace", "insert", "format", "paragraph"):
            if args.part == "all":
                raise ValueError("target exactly one part")
            path, = selected(package, args.part)
            changes[path] = xml(package, path)
            if changes[path].tag in {W+"hdr", W+"ftr"} and not args.all_linked:
                from native import Parts
                from sections import sections, story_uses
                parts = Parts(package)
                if story_uses(parts, sections(parts.doc))[path] > 1:
                    raise ValueError("shared part: detach one section or choose --all-linked")
            if args.action == "paragraph":
                updated = paragraphs(package, changes[path], args)
            else:
                amend(changes[path], args)
        else:
            for path in selected(package, args.part):
                root = xml(package, path)
                if resolve(root, "ins" if args.action == "accept" else "del", args.author):
                    changes[path] = root
            if not changes:
                raise ValueError("no simple text revisions in selected parts")
        if getattr(args, "enable_tracking", False):
            if not args.author:
                raise ValueError("--enable-tracking requires --author")
            tracking(package, changes, True)
        elif getattr(args, "stop_tracking", False):
            tracking(package, changes, False)
        save(package, args.output, changes)
        if args.action == "paragraph":
            print(json.dumps(dict(part=path, count=len(updated), first=updated[0], last=updated[-1])))


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, KeyError, OSError, ValueError, ET.XMLSyntaxError) as exc:
        raise SystemExit(str(exc)) from None
