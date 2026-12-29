"""Check stable paragraph text by undoing only newly recorded text revisions."""
from collections import Counter
import json
from zipfile import ZipFile

from lxml import etree as ET

from comments import COMMENTS, read_comments
from package_io import RID, relpath, target, xml
from review import EDITS, STORY, TEXT, W, text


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


def lines(root, omitted):
    result = []
    for p in root.iter(W+"p"):
        line = []
        for node in p.iter(*TEXT, W+"instrText", W+"delInstrText"):
            if next(node.iterancestors(W+"p")) is not p:
                continue
            if any(parent in omitted for parent in node.iterancestors(W+"ins")):
                continue
            if node.tag in (W+"instrText", W+"delInstrText"):
                line.append("\x00"+(node.text or "")+"\x00")
            else:
                line.append(text(node))
        result.append("".join(line))
    return result


def compare(part, root, original, author, issues):
    before = Counter(signature(node) for node in revisions(original)) if original is not None else Counter()
    omitted = set()
    new = 0
    for node in revisions(root):
        key = signature(node)
        if before[key]:
            before[key] -= 1
            continue
        new += 1
        if author is not None and node.get(W+"author") != author:
            issues.append([part, "unexpected author", node.get(W+"id")])
        if original is None:
            continue
        if (node.tag not in (W+"ins", W+"del") or node.getparent().tag != W+"p"
                or any(c.tag != W+"r" for c in node) or not len(node)):
            issues.append([part, "structural revision requires review", node.get(W+"id")])
        elif node.tag == W+"ins":
            omitted.add(node)
    if any(before.values()):
        issues.append([part, "existing revision removed or altered"])
    if original is not None:
        old = lines(original, set())
        restored = lines(root, omitted)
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


def check(package, args):
    from validate import audit
    issues = audit(args.source)[0]
    refs = Counter()
    count = new = 0
    baseline = {}
    if args.original:
        with ZipFile(args.original) as old:
            baseline = {n: xml(old, n) for n in old.namelist() if STORY.fullmatch(n)}
            links = {n: hyperlinks(old, n, root) for n, root in baseline.items()}
            original_comments = list(read_comments(old)) if not args.clean else []
    for path in package.namelist():
        if not STORY.fullmatch(path):
            continue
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
    for row in comments:
        if not refs[row["comment"]]:
            issues.append([row["part"], "unanchored comment", row["comment"]])
    for ref in refs:
        if ref not in ids:
            issues.append([COMMENTS, "missing comment", ref])
    if args.clean and (count or comments):
        issues.append(["review", "remaining revisions or comments"])
    print(json.dumps(dict(revisions=count, new_revisions=new, comments=len(comments), issues=issues),
                     ensure_ascii=False))
    return int(bool(issues))
