"""Check stable paragraph text by undoing only newly recorded text revisions."""
from collections import Counter
import json
from zipfile import ZipFile

from lxml import etree as ET

from comments import COMMENTS, read_comments
from package_io import RID, relpath, target, xml
from review import EDITS, TEXT, W, stories, text


def revisions(root):
    other = {"cellIns", "cellDel", "cellMerge", "delText", "delInstrText",
             "moveFromRangeStart", "moveToRangeStart", "numberingChange"}
    for node in root.iter():
        if not isinstance(node.tag, str) or not node.tag.startswith(W):
            continue
        local = ET.QName(node).localname
        if local in {"delText", "delInstrText"} and next(node.iterancestors(W+"del", W+"moveFrom"), None) is not None:
            continue
        if node.tag in EDITS or local in other or local.endswith("PrChange") or local == "tblGridChange":
            yield node


def signature(rev):
    return (rev.tag, rev.get(W+"id"), rev.get(W+"author"), rev.get(W+"date"), text(rev))


def lines(root, omitted, existing):
    result = []
    anchors = []
    for p in root.iter(W+"p"):
        line = []
        pos = 0
        for node in p.iterdescendants():
            if node not in existing and node.tag not in (*TEXT, W+"instrText", W+"delInstrText"):
                continue
            if next(node.iterancestors(W+"p"), None) is not p:
                continue
            if any(parent in omitted for parent in node.iterancestors(W+"ins")):
                continue
            if node in existing:
                anchors.append((len(result), pos, ET.tostring(node, method="c14n", exclusive=True)))
                if node.tag not in (*TEXT, W+"instrText", W+"delInstrText"):
                    continue
            if node.tag in (W+"instrText", W+"delInstrText"):
                line.append("\x00"+(node.text or "")+"\x00")
            else:
                line.append(text(node))
            pos += len(line[-1])
        result.append("".join(line))
    return result, anchors


def compare(part, root, original, author, issues):
    from revisions import paragraph_mark
    before = Counter(signature(node) for node in revisions(original)) if original is not None else Counter()
    omitted, retained = set(), set()
    new = 0
    for node in revisions(root):
        key = signature(node)
        if before[key]:
            before[key] -= 1
            retained.add(node)
            continue
        new += 1
        if author is not None and node.get(W+"author") != author:
            issues.append([part, "unexpected author", node.get(W+"id")])
        if original is None:
            continue
        if node.tag == W+"del" and paragraph_mark(node):
            continue
        if (node.tag not in (W+"ins", W+"del") or node.getparent().tag != W+"p"
                or any(c.tag != W+"r" for c in node) or not len(node)):
            issues.append([part, "structural revision requires review", node.get(W+"id")])
        elif node.tag == W+"ins":
            omitted.add(node)
    if any(before.values()):
        issues.append([part, "existing revision removed or altered"])
    if original is not None:
        old, anchors = lines(original, set(), set(revisions(original)))
        restored, kept = lines(root, omitted, retained)
        if anchors != kept:
            issues.append([part, "existing revision moved or reformatted"])
        if len(old) != len(restored):
            issues.append([part, "paragraph count differs", len(old), len(restored)])
        for i, (left, right) in enumerate(zip(old, restored), 1):
            if left != right:
                issues.append([part, "text does not revert", i])
    return new


def hyperlinks(package, part, root):
    links = {}
    if relpath(part) in package.namelist():
        for r in xml(package, relpath(part)):
            if not r.get("Type", "").endswith("/hyperlink"):
                continue
            ref = r.get("Target")
            links[r.get("Id")] = ref if r.get("TargetMode") == "External" else target(part, ref)
    return [(links.get(h.get(RID+"id")), h.get(W+"anchor"), h.get(W+"docLocation"))
            for h in root.iter(W+"hyperlink")]


def note_issues(package, require):
    from formatting import related
    from review import MAIN
    root = xml(package, MAIN)
    for kind in ("footnote", "endnote"):
        refs = Counter(n.get(W+"id") for n in root.iter(W+kind+"Reference")
                       if next(n.iterancestors(W+"del", W+"moveFrom"), None) is None)
        if require and kind == "footnote" and not refs:
            yield [MAIN, "missing requested footnotes"]
        if not refs and "word/"+kind+"s.xml" not in package.namelist():
            continue
        for key, count in refs.items():
            if count > 1:
                yield [MAIN, "repeated "+kind+" reference", key]
        try:
            name = related(package, kind+"s")
            notes = xml(package, name)
        except (KeyError, ValueError):
            yield [MAIN, "missing or ambiguous "+kind+" part"]
            continue
        for note in notes.findall(W+kind):
            if note.get(W+"type", "normal") != "normal":
                continue
            kept = "".join(n.text or "" for n in note.iter(W+"t")
                           if next(n.iterancestors(W+"del", W+"moveFrom"), None) is None)
            if not kept.strip() and next(note.iter(W+"drawing", W+"pict"), None) is None:
                yield [name, "empty "+kind, note.get(W+"id")]


def check(package, args):
    from validate_docx import audit, part_types
    issues = audit(args.source)[0]
    issues.extend(note_issues(package, getattr(args, "require_footnotes", False)))
    refs = Counter()
    count = new = 0
    baseline = {}
    if args.original:
        with ZipFile(args.original) as old:
            baseline = {n: xml(old, n) for n in stories(old)}
            links = {n: hyperlinks(old, n, root) for n, root in baseline.items()}
            original_comments = list(read_comments(old)) if not args.clean else []
    for path in stories(package):
        root = xml(package, path)
        refs.update(r.get(W+"id") for r in root.iter(W+"commentReference"))
        count += sum(1 for _ in revisions(root))
        original = baseline.pop(path, None)
        if args.original and original is None:
            issues.append([path, "new text part"])
        if original is not None and links[path] != hyperlinks(package, path, root):
            issues.append([path, "hyperlink target or order changed"])
        new += compare(path, root, original, args.author, issues)
    for path in baseline:
        issues.append([path, "removed text part"])
    comments = list(read_comments(package))
    ids = {row["comment"] for row in comments}
    if args.original:
        by_id = {row["comment"]: row for row in comments}
        for old in original_comments:
            current = by_id.get(old["comment"])
            if current is None or any(current.get(key) != old.get(key) for key in ("text", "author", "parent")):
                issues.append([old["part"], "comment lost or changed", old["comment"]])
    if len(ids) != len(comments):
        issues.append([COMMENTS, "duplicate comment ID"])
    for ref in refs:
        if ref not in ids:
            issues.append([COMMENTS, "missing comment", ref])
    total = len(comments)
    if args.clean:
        from comments import paths, TYPES_PREFIX
        main = paths(package).get("comments")
        for name, mime in part_types(package).items():
            if mime == TYPES_PREFIX+"comments+xml" and name != main and name in package.NameToInfo:
                total += len(xml(package, name).findall(W+"comment"))
        if count or total:
            issues.append(["review", "remaining revisions or comments"])
    print(json.dumps(dict(revisions=count, new_revisions=new, comments=total, issues=issues),
                     ensure_ascii=False))
    return int(bool(issues))
