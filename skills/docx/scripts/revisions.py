"""Handle plain text redlines while preserving unrelated authors and paragraph boundaries."""
from datetime import datetime, timezone

from lxml import etree as ET

from formatting import MC, field_paragraphs, put
from review import EDITS, SPACE, W, apply_span, text


def movable(root, author):
    """Move range IDs are distinct from the IDs on the moved runs."""
    moves = list(root.iter(W+"moveFrom", W+"moveTo"))
    if not moves or author is not None and not any(r.get(W+"author") == author for r in moves):
        return []
    if author is not None and any(r.get(W+"author") != author for r in moves):
        raise ValueError("resolve moves with multiple authors together")
    if {r.tag for r in moves} != {W+"moveFrom", W+"moveTo"}:
        raise ValueError("unpaired move revisions")
    markers, pairs = [], {}
    if next(root.iter(*(W+k+s for k in ("moveFrom", "moveTo")
                        for s in ("RangeStart", "RangeEnd"))), None) is None:
        if len(moves) != 2 or text(moves[0]) != text(moves[1]):
            raise ValueError("expected one matching pair of unmarked moved runs")
        return []
    for kind in ("moveFrom", "moveTo"):
        current, seen = None, set()
        groups = pairs[kind] = {}
        for n in root.iter(W+kind, W+kind+"RangeStart", W+kind+"RangeEnd"):
            if n.tag == W+kind:
                if current is None:
                    raise ValueError("moved run outside a named range")
                groups[name] += text(n)
                continue
            key = n.get(W+"id")
            if n.tag.endswith("Start"):
                name = n.get(W+"name")
                if (not key or key in seen or current is not None or not name or name in groups
                        or author is not None and n.get(W+"author", author) != author):
                    raise ValueError("ambiguous move range")
                seen.add(key)
                current = key
                groups[name] = ""
            else:
                if current is None or key != current or not groups[name]:
                    raise ValueError("unbalanced move markers")
                current = None
            markers.append(n)
        if current is not None:
            raise ValueError("unclosed move range")
    if pairs["moveFrom"] != pairs["moveTo"]:
        raise ValueError("moved text does not match its named destination")
    return markers


def paragraph_mark(rev):
    return (rev.tag in {W+"ins", W+"del"} and not len(rev) and rev.getparent().tag == W+"rPr"
            and rev.getparent().getparent().tag == W+"pPr"
            and rev.getparent().getparent().getparent().tag == W+"p")


def conflicting(node):
    return next(node.iter(W+"rPrChange", W+"pPrChange", W+"numberingChange", W+"sectPrChange"), None) is not None


def resolve(root, keep, author):
    markers = movable(root, author)
    revisions = [n for n in root.iter(*EDITS) if author is None or n.get(W+"author") == author]
    joins = []
    for rev in revisions:
        parent = rev.getparent()
        if paragraph_mark(rev):
            p = parent.getparent().getparent()
            if rev.tag != W+keep:
                joins.append(p)
            parent.remove(rev)
            if not len(parent) and not parent.attrib:
                parent.getparent().remove(parent)
            continue
        allowed = {W+s for s in ("rPr", "tab", "br", "cr", "t")}
        if rev.tag in (W+"del", W+"moveFrom"):
            allowed.add(W+"delText")
        if (parent.tag not in {W+"p", W+"hyperlink"} or not len(rev) or conflicting(rev)
                or any(r.tag != W+"r" or any(c.tag not in allowed for c in r) for r in rev)):
            raise ValueError("unsupported structural or nested revision")
        if (rev.tag in (W+"ins", W+"moveTo")) == (keep == "ins"):
            for t in rev.iter(W+"delText"):
                t.tag = W+"t"
            for r in list(rev):
                rev.addprevious(r)
        parent.remove(rev)
    for mark in markers:
        mark.getparent().remove(mark)
    # A deleted paragraph mark adopts the following paragraph's paragraph properties.
    for p in reversed(joins):
        tail = p.getnext()
        if (tail is None or tail.tag != W+"p" or p.find(W+"pPr/"+W+"sectPr") is not None
                or conflicting(p) or next(p.iter(*EDITS), None) is not None):
            raise ValueError("cannot join across a section, another revision, a table or a story end")
        offset = int(tail.find(W+"pPr") is not None)
        tail[offset:offset] = [c for c in p if c.tag != W+"pPr"]
        p.getparent().remove(p)
    return len(revisions)


def simple_run(r):
    return (r.tag == W+"r" and r.find(W+"t") is not None
            and all(c.tag in {W+"rPr", W+"t"} for c in r)
            and r.find(W+"rPr/"+W+"rPrChange") is None)


def delete_paragraph(root, args):
    from native import paragraph
    p = paragraph(root, args.paragraph)
    runs = [r for r in p if r.tag != W+"pPr"]
    if (not args.author.strip() or text(p) != args.expect or not runs or not all(map(simple_run, runs))
            or p.getnext() is None or p.getnext().tag != W+"p"
            or conflicting(p) or next(p.iter(W+"sectPr", *EDITS), None) is not None):
        raise ValueError("choose ordinary body text followed by another paragraph and confirm its text")
    rid = 1+max((int(v) for n in root.iter() if (v := n.get(W+"id", "")).isdigit()), default=0)
    attrs = {W+"author": args.author, W+"date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    pr = put(put(p, "pPr"), "rPr")
    pr.insert(0, ET.Element(W+"del", {**attrs, W+"id": str(rid)}))
    deleted = ET.SubElement(p, W+"del", {**attrs, W+"id": str(rid+1)})
    deleted.extend(runs)
    for t in deleted.iter(W+"t"):
        t.tag = W+"delText"


def revise_insertion(root, args):
    """Accept one named insertion as the baseline for the new author's replacement."""
    found = [n for n in root.iter(W+"ins") if n.get(W+"id") == args.id]
    if len(found) != 1 or not args.author.strip():
        raise ValueError("select one insertion and provide the new reviewer")
    old, = found
    p = old.getparent()
    if (p.tag != W+"p" or p in field_paragraphs(root) or not args.expect or text(old) != args.expect
            or not all(simple_run(r) and len(r.findall(W+"t")) == 1 and text(r) for r in old)
            or next(p.iterancestors(MC+"AlternateContent", W+"sdt", W+"fldSimple", *EDITS), None) is not None):
        raise ValueError("expected a simple insertion with matching text")
    runs = list(old)
    for run in runs:
        old.addprevious(run)
    args.old = args.expect
    apply_span(p, [(r, text(r), 0, len(text(r))) for r in runs], args, None)
    p.remove(old)


def coalesce(root):
    """Join only plain adjacent spans with identical run attributes and direct properties."""
    fields = set(field_paragraphs(root))
    count = 0
    for p in root.iter(W+"p"):
        if p in fields or next(p.iterancestors(*EDITS, W+"sdt", W+"fldSimple"), None) is not None:
            continue
        prev = key = None
        for r in list(p):
            if not simple_run(r) or any(set(n.attrib)-{SPACE} or ((n.text or "").strip() != (n.text or "")
                                        and n.get(SPACE) != "preserve") for n in r.findall(W+"t")):
                prev = key = None
                continue
            props = r.find(W+"rPr")
            sig = (dict(r.attrib), ET.tostring(props, method="c14n", exclusive=True) if props is not None else None)
            if prev is None or key != sig:
                prev, key = r, sig
                continue
            t = prev.find(W+"t")
            t.text = text(prev)+text(r)
            if t.text.strip() != t.text:
                t.set(SPACE, "preserve")
            for extra in prev.findall(W+"t")[1:]:
                prev.remove(extra)
            p.remove(r)
            count += 1
    return count
