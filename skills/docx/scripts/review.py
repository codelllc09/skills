"""Inspect, edit or track selected passages in a Word story."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET
from package_io import RID, relpath, target, xml, save as save_package
from formatting import MC, W14, format_run, has_format, options, paragraphs, put, related, uses_effects

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SPACE = "{http://www.w3.org/XML/1998/namespace}space"
MAIN = "word/document.xml"
STORY = re.compile(r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml")
TEXT = (W+"t", W+"delText", W+"tab", W+"ptab", W+"br", W+"cr")
EDITS = (W+"ins", W+"del", W+"moveFrom", W+"moveTo")
OBJECTS = {W+name: "\ufffc" for name in ("drawing", "pict", "object", "sym", "footnoteReference", "endnoteReference")}
OBJECTS.update({W+"noBreakHyphen": "\u2011", W+"softHyphen": "\u00ad",
                "{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath": "\ufffc"})
VISIBLE = (*TEXT, *OBJECTS)


def save(package, output, changes, *, keep=None, verify=None):
    """Read back the closed Word copy in this process. Never clean up a failed exclusive create."""
    save_package(package, output, changes, keep=keep)
    if verify is None:
        return
    path = Path(output)
    written = path.lstat()
    try:
        with ZipFile(path) as saved:
            verify(saved)
    except BaseException:
        if path.exists() and os.path.samestat(written, path.lstat()):
            path.unlink(missing_ok=True)
        raise


def text(node):
    tokens = {W+"tab": "\t", W+"ptab": "\t", W+"br": "\n", W+"cr": "\n"}
    return "".join(c.text or "" if c.tag in (W+"t", W+"delText") else tokens.get(c.tag, "")
                   for c in node.iter() if c.tag != W+"tab" or
                   (c.getparent() is not None and c.getparent().tag == W+"r"))


def properties(node):
    if node is None:
        return {}
    result = {ET.QName(k).localname: v for k, v in node.attrib.items()}
    if len(node) and node.tag.startswith(W14):
        result["children"] = [{ET.QName(n).localname: properties(n)} for n in node if isinstance(n.tag, str)]
    return result


def token(node):
    return OBJECTS[node.tag] if node.tag in OBJECTS else text(node)


def describe(p, detail, *, search=False):
    pieces = []
    tags = VISIBLE if search else TEXT
    for node in p.iter(*tags):
        if next(node.iterancestors(W+"p")) is not p or node.tag == W+"tab" and node.getparent().tag != W+"r":
            continue
        rev = next(node.iterancestors(*EDITS), None)
        piece = {"text": token(node)}
        if rev is not None:
            piece.update(change=ET.QName(rev).localname, author=rev.get(W+"author"), id=rev.get(W+"id"))
        if detail:
            run = next(node.iterancestors(W+"r"), None)
            rp = run.find(W+"rPr") if run is not None else None
            if rp is not None:
                piece["format"] = {ET.QName(c).localname: properties(c) for c in rp if isinstance(c.tag, str)}
        pieces.append(piece)
    return pieces


def stories(package, roles=("header", "footer", "footnotes", "endnotes")):
    """Resolve story targets from the Word relationships, including non-default part names."""
    names = {MAIN: "document"}
    path = relpath(MAIN)
    if path in package.namelist():
        for link in xml(package, path):
            role = link.get("Type", "").removeprefix(RID[1:-1]+"/")
            if role not in roles:
                continue
            if link.get("TargetMode") == "External":
                raise ValueError("external Word story")
            dest = target(MAIN, link.get("Target", ""))
            if dest not in package.namelist() or names.get(dest, role) != role:
                raise ValueError("missing or ambiguous Word story")
            names[dest] = role
    return names


def selected(package, part):
    if part == MAIN:
        return [MAIN]
    names = list(stories(package))
    if part == "all":
        return names
    if part not in names:
        raise ValueError("expected a Word text part present in this file")
    return [part]


def final_text(pieces):
    return "".join(item["text"] for item in pieces if item.get("change") not in ("del", "moveFrom"))


def check_local(root, path, args):
    from local_check import compare
    with ZipFile(args.original) as original:
        return compare(xml(original, path), root, args)


def inspect(package, args):
    found = False
    part = args.part or (MAIN if args.paragraph is not None else "all")
    if args.original and (args.paragraph is None or part == "all"):
        raise ValueError("local checks require --paragraph and a single part")
    if args.original and args.original.samefile(args.source):
        raise ValueError("choose the separate unedited original")
    if args.expect_text is not None and not args.original:
        raise ValueError("--expect-text requires --original")
    if (bool(args.match) != has_format(args) or args.match is not None and
            (not args.match or not args.original or args.expect_text is not None)):
        raise ValueError("use --find TEXT to locate text; verify direct formatting with "
                         "--original FILE --paragraph N --match TEXT and e.g. --bold (without --expect-text)")
    if args.find is not None and (not args.find or args.original):
        raise ValueError("--find requires nonempty text and cannot be combined with --original")
    for path in selected(package, part):
        root = xml(package, path)
        for i, p in enumerate(root.iter(W+"p"), 1):
            if args.paragraph is not None and i != args.paragraph:
                continue
            found = True
            pieces = describe(p, args.paragraph is not None, search=args.find is not None)
            row = dict(part=path, paragraph=i)
            if args.find is not None:
                value = final_text(pieces)
                start = value.find(args.find)
                if start < 0:
                    continue
                # Count overlapping matches as ambiguous, just like span().
                row["matches"] = sum(1 for _ in re.finditer("(?="+re.escape(args.find)+")", value))
                row["context"] = value[max(0, start-32):start+len(args.find)+32]
            if args.find is None or args.paragraph is not None:
                row["pieces"] = pieces
            if args.original:
                row["checked_neighbors"] = check_local(root, path, args)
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
    if args.paragraph is None and part == "all" and args.find is None:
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


def fragments(run):
    """Split only the touched text run. Non-text children remain individual boundaries."""
    content = [n for n in run if n.tag != W+"rPr"]
    if len(content) == 1:
        return [run]
    props = run.find(W+"rPr")
    pieces = []
    for child in content:
        if child.tag == W+"t" and not child.text:
            continue
        piece = ET.Element(W+"r", run.attrib)
        if props is not None:
            piece.append(deepcopy(props))
        piece.append(deepcopy(child))
        pieces.append(piece)
    return pieces


def replacement_indices(old, new):
    """Map characters to source formatting, keeping a common suffix after an insertion/deletion."""
    suffix = 0
    if len(old) != len(new):
        limit = min(len(old), len(new))
        prefix = 0
        while prefix < limit and old[prefix] == new[prefix]:
            prefix += 1
        while suffix < limit-prefix and old[-suffix-1] == new[-suffix-1]:
            suffix += 1
    for i in range(len(new)-suffix):
        yield min(i, max(0, len(old)-suffix-1))
    yield from range(len(old)-suffix, len(old))


def replacement_runs(affected, new):
    if not new:
        return []
    if len(affected) == 1:
        return [slice_run(affected[0][0], new)]
    old = "".join(value[a:b] for _, value, a, b in affected)
    sources = [r for r, _, a, b in affected for _ in range(b-a)]
    result, start, last = [], 0, None
    for i, index in enumerate(replacement_indices(old, new)):
        run = sources[index]
        if last is not None and last is not run:
            result.append(slice_run(last, new[start:i]))
            start = i
        last = run
    result.append(slice_run(last, new[start:]))
    return result


def span(root, paragraph, old, *, paired=False, position=None):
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
        value = "".join(token(t) for t in item.iter(*VISIBLE)
                        if next(t.iterancestors(W+"p")) is p
                        and next(t.iterancestors(W+"del", W+"moveFrom"), None) is None)
        plain = (not depth and item.tag == W+"r" and item.find(W+"t") is not None
                 and all(c.tag in (W+"rPr", W+"t", W+"br", W+"cr", W+"tab", W+"ptab",
                                   W+"lastRenderedPageBreak") for c in item)
                 and item.find(W+"rPr/"+W+"rPrChange") is None)
        spans.append((item, value, plain))
        for field in item.iter(W+"fldChar"):
            if next(field.iterancestors(W+"p")) is p:
                depth += {"begin": 1, "end": -1}.get(field.get(W+"fldCharType"), 0)
    original = "".join(value for _, value, _ in spans)
    start = original.find(old) if position is None else position
    if start < 0 or (position is None and start != original.rfind(old)):
        raise ValueError("search text must occur exactly once in the selected paragraph")
    if not original.startswith(old, start):
        raise ValueError("selection no longer matches the original paragraph")
    end = start + len(old)
    offset = 0
    affected, splits = [], []
    for run, value, plain in spans:
        if start < offset + len(value) and offset < end:
            if not plain:
                raise ValueError("selection touches a field, link, revision or anchor")
            pieces = fragments(run)
            if len(pieces) != 1 or pieces[0] is not run:
                splits.append((run, pieces))
            pos = offset
            for piece in pieces:
                s = text(piece)
                if start < pos+len(s) and pos < end:
                    if piece.find(W+"t") is None:
                        raise ValueError("selection crosses a break or tab")
                    affected.append((piece, s, max(0, start-pos), min(len(s), end-pos)))
                pos += len(s)
        offset += len(value)
    for run, pieces in splits:
        where = p.index(run)
        p[where:where+1] = pieces
    return p, affected


def batch(root, args):
    """Resolve every selection against the original. Edit from right to left to keep offsets stable."""
    from local_check import replacements
    groups = {}
    for number, old, new in args.replace:
        if not re.fullmatch(r"[1-9][0-9]*", number):
            raise ValueError("expected a positive paragraph number for --replace")
        edit = argparse.Namespace(action="replace", paragraph=int(number), old=old, new=new, author=args.author)
        groups.setdefault(edit.paragraph, []).append(edit)
    targets = {n: p for n, p in enumerate(root.iter(W+"p"), 1) if n in groups}
    missing = groups.keys() - targets.keys()
    if missing:
        raise ValueError(f"paragraph {min(missing)} out of range")
    for n, p in targets.items():
        if next(p.iterancestors(W+"txbxContent", MC+"AlternateContent"), None) is not None:
            raise ValueError(f"paragraph {n}: use a single replace for a text box or compatibility branch")
    plans = {n: replacements(final_text(describe(targets[n], False, search=True)), edits) for n, edits in groups.items()}
    for n, plan in plans.items():
        for start, edit in reversed(plan):
            try:
                p, affected = span(root, n, edit.old, position=start)
                apply_span(p, affected, edit, None)
            except ValueError as exc:
                raise ValueError(f"paragraph {n}: {exc}") from None
    return groups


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
                            ("ins", replacement_runs(affected, args.new))):
            if values:
                change = ET.Element(W+tag, {W+"id": str(next_id), W+"author": args.author, W+"date": stamp})
                change.extend(values)
                changes.append(change)
                next_id += 1
    elif args.new:
        changes.extend(replacement_runs(affected, args.new))
    if last[3] < len(last[1]):
        changes.append(slice_run(last[0], last[1][last[3]:]))
    index = p.index(first[0])
    for run, *_ in affected:
        p.remove(run)
    p[index:index] = changes


def resolve(root, keep, author):
    from revisions import resolve as resolve_text
    return resolve_text(root, keep, author)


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
    for action in ("inspect", "replace", "batch", "insert", "format", "paragraph", "comment", "reply", "remove-comments",
                   "thread", "accept", "reject", "check", "edit-comment", "delete-paragraph",
                   "revise-insertion", "merge-runs"):
        cmd = commands.add_parser(action)
        cmd.add_argument("source", type=Path)
        if action not in ("inspect", "check"):
            cmd.add_argument("output", type=Path)
        if action in ("inspect", "replace", "batch", "insert", "format", "paragraph", "accept", "reject"):
            cmd.add_argument("--part", default=None if action == "inspect" else MAIN)
        if action == "inspect":
            cmd.add_argument("--paragraph", type=int, help="one-based paragraph, including direct formatting")
            cmd.add_argument("--original", type=Path, help="verify final text and unchanged adjacent paragraphs")
            cmd.add_argument("--expect-text", help="expected full paragraph after edits (default: unchanged)")
            cmd.add_argument("--find", help="find literal text in the final view and show matching paragraphs")
            cmd.add_argument("--match", help="verify formatting with --original FILE --paragraph N and e.g. --bold; "
                                             "use --find TEXT to locate text")
            options(cmd, "format")
        if action in ("accept", "reject"):
            cmd.add_argument("--author", help="resolve only this reviewer's revisions")
            cmd.add_argument("--stop-tracking", action="store_true")
        if action in ("replace", "insert", "format", "paragraph", "comment"):
            cmd.add_argument("paragraph", type=int)
            if action != "paragraph":
                cmd.add_argument("old")
        if action in ("replace", "batch", "insert", "format", "paragraph"):
            cmd.add_argument("--all-linked", action="store_true", help="edit every use of a shared header/footer")
        if action in ("replace", "insert", "format", "paragraph"):
            cmd.add_argument("--verify", action=argparse.BooleanOptionalAction,
                             help="check the saved selection and neighbors (default for ordinary single edits)")
        if action == "batch":
            cmd.add_argument("--replace", nargs=3, action="append", required=True, metavar=("PARAGRAPH", "OLD", "NEW"),
                             help="repeat for distinct literal selections in the original; save and verify together")
        if action in ("replace", "batch", "insert"):
            cmd.add_argument("--enable-tracking", action="store_true")
            if action != "batch":
                cmd.add_argument("new")
            mode = cmd.add_mutually_exclusive_group(required=True)
            mode.add_argument("--author", help="record a tracked edit with this author")
            mode.add_argument("--plain", action="store_true", help="edit without tracking")
        if action in ("format", "paragraph"):
            options(cmd, action)
        if action == "reply":
            cmd.add_argument("parent", help="existing comment id")
        if action in ("edit-comment", "revise-insertion", "delete-paragraph"):
            if action == "delete-paragraph":
                cmd.add_argument("paragraph", type=int)
            else:
                cmd.add_argument("id")
            cmd.add_argument("--expect", required=True)
            if action == "edit-comment":
                cmd.add_argument("message")
                cmd.add_argument("--append", action="store_true")
            else:
                cmd.add_argument("--author", required=True)
                if action == "revise-insertion":
                    cmd.add_argument("new")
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
            cmd.add_argument("--require-footnotes", action="store_true")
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
        if args.action == "edit-comment":
            from comments import edit_message
            changes = edit_message(package, args)
        elif args.action in ("delete-paragraph", "revise-insertion", "merge-runs"):
            from revisions import delete_paragraph, revise_insertion, coalesce
            root = changes[MAIN] = xml(package, MAIN)
            if args.action == "merge-runs":
                coalesce(root)
            elif args.action == "delete-paragraph":
                delete_paragraph(root, args)
            else:
                revise_insertion(root, args)
        elif args.action in ("comment", "reply"):
            from comments import add, anchor_reply
            identifier = add(package, changes, args)
            changes[MAIN] = xml(package, MAIN)
            if args.action == "comment":
                amend(changes[MAIN], args, identifier)
            else:
                anchor_reply(changes[MAIN], args.parent, identifier)
        elif args.action in ("replace", "batch", "insert", "format", "paragraph"):
            if args.part == "all":
                raise ValueError("target exactly one part")
            path, = selected(package, args.part)
            changes[path] = xml(package, path)
            if changes[path].tag in {W+"hdr", W+"ftr"}:
                from native import Parts
                from sections import sections, story_uses
                parts = Parts(package)
                uses = story_uses(parts, sections(parts.doc))[path]
                if not uses:
                    raise ValueError("selected header or footer is not referenced by a section")
                if uses > 1 and not args.all_linked:
                    raise ValueError("shared part: detach one section or choose --all-linked")
            if args.action == "paragraph":
                updated = paragraphs(package, changes[path], args)
            elif args.action == "batch":
                groups = batch(changes[path], args)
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
        verification = None
        if args.action == "batch":
            from local_check import compare_groups
            def verification(saved):
                compare_groups(xml(package, path), xml(saved, path), groups)
        elif getattr(args, "verify", False) is not False:
            from local_check import compare, supported_paragraph
            single = args.action != "paragraph" or (updated == [args.paragraph] and supported_paragraph(args))
            if args.verify and not single:
                raise ValueError("--verify requires a single ordinary paragraph or inline edit")
            if single:
                def verification(saved):
                    compare(xml(package, path), xml(saved, path), args)
        save(package, args.output, changes, verify=verification)
        if args.action == "paragraph":
            print(json.dumps(dict(part=path, count=len(updated), first=updated[0], last=updated[-1])))
        elif args.action == "batch":
            print(json.dumps(dict(part=path, count=len(args.replace), checked=sorted(groups))))


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, KeyError, OSError, ValueError, ET.LxmlError) as exc:
        raise SystemExit(str(exc)) from None
