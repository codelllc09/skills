"""Word references, ranges and definitions shared by structural and review checks."""
from collections import Counter, defaultdict
import re
from typing import NamedTuple

from package_io import RID

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SPACE = "{http://www.w3.org/XML/1998/namespace}space"
MAIN = "word/document.xml"
CORE_TYPE = "application/vnd.openxmlformats-package.core-properties+xml"
STORIES = {W+n for n in ("document", "hdr", "ftr", "footnotes", "endnotes")}
KINDS = ("footnote", "endnote", "comment")


def preserves_space(node):
    """The nearest xml:space declaration wins, including an explicit reset to default."""
    while node is not None:
        if SPACE in node.attrib:
            return node.get(SPACE) == "preserve"
        node = node.getparent()
    return False


def unpreserved_space(node):
    return bool(node.text and node.text.strip(" \t\r\n") != node.text and not preserves_space(node))


class Field(NamedTuple):
    start: object
    end: object
    code: str
    depth: int

    @property
    def kind(self):
        return self.code.split(maxsplit=1)[0].upper() if self.code else ""


def fields(root):
    """Join split instructions and track nesting across paragraph boundaries."""
    stack = []
    for node in root.iter(W+"fldSimple", W+"fldChar", W+"instrText"):
        if next(node.iterancestors(W+"del", W+"moveFrom"), None) is not None:
            continue
        if node.tag == W+"fldSimple":
            yield Field(node, node, node.get(W+"instr", "").strip(), len(stack))
        elif node.tag == W+"instrText":
            if stack and not stack[-1][2]:
                stack[-1][1].append(node.text or "")
        else:
            kind = node.get(W+"fldCharType")
            if kind == "begin":
                stack.append([node, [], False])
            elif kind == "separate" and stack and not stack[-1][2]:
                stack[-1][2] = True
            elif kind == "end" and stack:
                begin, code, _ = stack.pop()
                yield Field(begin, node, "".join(code).strip(), len(stack))
            else:
                raise ValueError("unmatched field delimiter")
    if stack:
        raise ValueError("unterminated field")


def duplicates(name, rows, key, what):
    for identifier, count in Counter(row.get(W+key) for row in rows).items():
        if count > 1:
            yield (name, "duplicate "+what+" ID", identifier)


class Checks:
    media_types = {kind: "application/vnd.openxmlformats-officedocument.wordprocessingml."+kind+"+xml"
                   for kind in ("comments", "commentsExtended", "footnotes", "endnotes", "header", "footer")}
    media_types["core-properties"] = CORE_TYPE

    def __init__(self):
        self.defined = defaultdict(set)
        self.refs = set()
        self.bookmarks = set()
        self.fields = []
        self.running = []
        self.roots = {}

    def scan(self, name, root):
        self.roots[name] = root.tag
        if root.tag in STORIES or root.tag == W+"comments":
            positions = None
            for node in root.iter(W+"t", W+"delText"):
                if unpreserved_space(node):
                    if positions is None:
                        positions = {p: i for i, p in enumerate(root.iter(W+"p"), 1)}
                    p = next(node.iterancestors(W+"p"), None)
                    yield (name, "unpreserved leading or trailing whitespace", positions.get(p))
        if root.tag == W+"styles":
            yield from duplicates(name, root.findall(W+"style"), "styleId", "style")
        if root.tag == W+"numbering":
            for kind in ("num", "abstractNum"):
                rows = root.findall(W+kind)
                yield from duplicates(name, rows, kind+"Id", kind)
                self.defined[name, kind].update(row.get(W+kind+"Id") for row in rows)
            for node in root.findall(W+"num/"+W+"abstractNumId"):
                if node.get(W+"val") not in self.defined[name, "abstractNum"]:
                    yield (name, "unresolved abstract numbering", node.get(W+"val"))
        for kind in KINDS:
            if root.tag == W+kind+"s":
                rows = root.findall(W+kind)
                yield from duplicates(name, rows, "id", kind)
                self.defined[name, kind].update(node.get(W+"id") for node in rows
                                                if node.get(W+"type", "normal") == "normal")
        if root.tag in STORIES or root.tag == W+"styles":
            for node in root.iter(W+"numPr"):
                num = node.find(W+"numId")
                if num is not None and num.get(W+"val", "0") != "0":
                    self.refs.add((name, "num", num.get(W+"val")))
        if root.tag not in STORIES:
            return
        for kind in KINDS:
            for node in root.iter(W+kind+"Reference"):
                self.refs.add((name, kind, node.get(W+"id")))
        # Point comments have only a reference. A range must have both endpoints.
        ranges = defaultdict(list)
        for node in root.iter(W+"commentRangeStart", W+"commentRangeEnd"):
            ranges[node.get(W+"id")].append(node.tag)
        for cid, tags in ranges.items():
            if tags != [W+"commentRangeStart", W+"commentRangeEnd"] or (name, "comment", cid) not in self.refs:
                yield (name, "incomplete comment range", cid)
        anchors = defaultdict(list)
        for node in root.iter(W+"bookmarkStart", W+"bookmarkEnd"):
            anchors[node.get(W+"id")].append(node.tag)
            if node.tag == W+"bookmarkStart":
                self.bookmarks.add(node.get(W+"name", "").casefold())
        for key, tags in anchors.items():
            if key is None or tags != [W+"bookmarkStart", W+"bookmarkEnd"]:
                yield (name, "incomplete or duplicate bookmark range", key)
        try:
            for field in fields(root):
                token = re.match(r'(?:REF|PAGEREF|NOTEREF)\s+"?([^"\s\\]+)', field.code, re.I)
                if token:
                    self.fields.append((name, token.group(1)))
        except ValueError as exc:
            yield (name, str(exc))
        for section in root.iter(W+"sectPr"):
            for kind in ("header", "footer"):
                variants = set()
                for ref in section.findall(W+kind+"Reference"):
                    variant = ref.get(W+"type")
                    if variant not in ("default", "first", "even") or variant in variants:
                        yield (name, "invalid or duplicate "+kind+" variant", variant)
                    variants.add(variant)
                    self.running.append((name, kind, ref.get(RID+"id")))

    def finish(self, links):
        # A glossary may contain a second document.xml with unrelated references.
        linked = {dest for owner, items in links.items()
                  if owner == MAIN or self.roots.get(owner) == W+"glossaryDocument"
                  for role, dest in items.values() if role == "comments"}
        for name, tag in self.roots.items():
            if tag == W+"comments" and name not in linked and self.defined[name, "comment"]:
                yield (name, "unlinked comments part")
        related = links.get(MAIN, {}).values()
        stories = {MAIN} | {dest for role, dest in related if role in {"header", "footer", "footnotes", "endnotes"}}
        anchored = {key for name, kind, key in self.refs if name in stories and kind == "comment"}
        for role, part in related:
            if role == "comments" and part:
                for key in sorted(self.defined[part, "comment"] - anchored, key=str):
                    yield (part, "unanchored comment", key)
        for origin, kind, key in sorted(self.refs, key=str):
            role = "numbering" if kind == "num" else kind+"s"
            parts = [part for rel, part in links.get(MAIN, {}).values() if rel == role and part]
            if len(parts) != 1 or key is None or key not in self.defined.get((parts[0], kind), ()):
                yield (origin, "unresolved "+kind, key)
        for origin, key in self.fields:
            if key.casefold() not in self.bookmarks:
                yield (origin, "unresolved bookmark", key)
        for origin, kind, rid in self.running:
            role, path = links.get(origin, {}).get(rid, (None, None))
            if role != kind or self.roots.get(path) != W+{"header": "hdr", "footer": "ftr"}[kind]:
                yield (origin, "wrong "+kind+" relationship", rid)
