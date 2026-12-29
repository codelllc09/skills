"""Find accessibility and style issues or make an explicit, scoped cleanup on a copy."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

from contents import heading_level
from drawing_layout import WP
from formatting import field_paragraphs, put, related, resolve_style, units
from native import Parts
from package_io import save, xml
from review import EDITS, MAIN, SPACE, W, describe, stories, text
from sections import enabled, require_untracked, settings

RUN = {W+k for k in "rFonts color sz szCs kern spacing highlight".split()}
PARA = {W+k for k in "ind spacing jc contextualSpacing".split()}


def report(package):
    definitions = xml(package, related(package, "styles"))
    styles = {s.get(W+"styleId"): s for s in definitions.findall(W+"style") if s.get(W+"type") == "paragraph"}
    findings, fonts = [], Counter()
    para = run = 0
    for name in stories(package):
        root = xml(package, name)
        def flag(issue, index):
            findings.append({"part": name, "issue": issue, "index": index})
        last = 0
        for i, p in enumerate(root.iter(W+"p"), 1):
            level = heading_level(p, styles)
            label = text(p).strip()
            if level:
                if level > last+1:
                    flag("heading-level-jump", i)
                if not label:
                    flag("empty-heading", i)
                last = level
            elif (name == MAIN and 0 < len(label) <= 80 and p.getparent().tag == W+"body"
                  and p.find(W+"pPr/"+W+"pStyle") is None and p.findall(W+"r")
                  and all(enabled(r.find(W+"rPr/"+W+"b")) for r in p.findall(W+"r"))):
                flag("possible-unstyled-heading", i)
            para += int(any(n.tag in PARA for n in p.findall(W+"pPr/*")))
        for r in root.iter(W+"r"):
            value = text(r)
            if value:
                run += int(any(n.tag in RUN or n.tag in {W+"b", W+"i", W+"u"} for n in r.findall(W+"rPr/*")))
                font = r.find(W+"rPr/"+W+"rFonts")
                if font is not None:
                    for key in {font.get(W+a) for a in ("ascii", "hAnsi", "eastAsia", "cs")} - {None}:
                        fonts[key] += 1
        for i, prop in enumerate(root.iter(WP+"docPr"), 1):
            if not any(prop.get(k, "").strip() for k in ("descr", "title")):
                flag("missing-alt-text", i)
        for i, table in enumerate(root.iter(W+"tbl"), 1):
            first = table.find(W+"tr")
            if first is None or not enabled(first.find(W+"trPr/"+W+"tblHeader")):
                flag("check-table-header", i)
        for i, link in enumerate(root.iter(W+"hyperlink"), 1):
            label = " ".join(text(link).split()).casefold()
            if not label or label in {"click", "here", "link", "click here", "more", "read more", "这里", "点击这里",
                                       "這裡", "點此", "詳情", "详情"} or re.match(r"^(https?://|www\.)", label):
                flag("check-link-text", i)
    return {"findings": findings, "paragraph_overrides": para, "run_overrides": run, "direct_fonts": dict(fonts)}


def normalize(parts, args):
    defs = xml(parts.package, related(parts.package, "styles"))
    styles = {s.get(W+"styleId"): s for s in defs.findall(W+"style") if s.get(W+"type") == "paragraph"}
    style_id = resolve_style(defs, args.style) if args.style else None
    default = next((s for s, n in styles.items() if n.get(W+"default") in ("1", "true", "on")), None)
    edits = skipped = 0
    protected = set(field_paragraphs(parts.doc))
    if not (args.runs or args.paragraphs or args.heading_after_pt is not None):
        raise ValueError("choose the direct overrides to clear or specify heading spacing")
    for p in parts.doc.findall(W+"body/"+W+"p"):
        style = p.find(W+"pPr/"+W+"pStyle")
        if style_id and style_id != (style.get(W+"val") if style is not None else default):
            continue
        if p in protected or next(p.iter(*EDITS, W+"sdt", W+"fldSimple", W+"pPrChange", W+"rPrChange"), None) is not None:
            skipped += 1
            continue
        if args.runs:
            for r in p.findall(W+"r"):
                if r.find(W+"t") is None or any(n.tag not in (W+"rPr", W+"t") for n in r):
                    continue
                rp = r.find(W+"rPr")
                if rp is not None:
                    for child in list(rp):
                        if child.tag in RUN:
                            rp.remove(child)
                            edits += 1
        if args.paragraphs:
            for prop in p.findall(W+"pPr/*"):
                if prop.tag in PARA:
                    prop.getparent().remove(prop)
                    edits += 1
        if args.heading_after_pt is not None and heading_level(p, styles):
            put(put(p, "pPr"), "spacing", after=units(args.heading_after_pt, 20, 1584),
                afterLines=None, afterAutospacing=0)
            edits += 1
    if not edits:
        raise ValueError("no supported direct format in scope")
    return {"properties": edits, "skipped_paragraphs": skipped}


def repair(parts):
    from comments import CID, CEX, paths
    parts.changes = {}
    counts = Counter()
    for name in stories(parts.package, ("header", "footer", "footnotes", "endnotes", "comments")):
        story = xml(parts.package, name)
        for t in story.iter(W+"t", W+"delText", W+"instrText"):
            if t.text and t.text.strip(" \n\r\t") != t.text and t.get(SPACE) != "preserve":
                t.set(SPACE, "preserve")
                counts["spaces"] += 1
                parts.changes[name] = story
    linked = paths(parts.package)
    mappings = {}
    for role, ns in (("commentsIds", CID), ("commentsExtensible", CEX)):
        if role in linked:
            root = xml(parts.package, linked[role])
            nodes = [n for n in root.iter() if ns+"durableId" in n.attrib]
            lookup = {n.get(ns+"durableId").upper(): n for n in nodes}
            if len(lookup) != len(nodes):
                raise ValueError("duplicate comment identifiers need manual review")
            mappings[role] = (root, ns, lookup)
    if mappings:
        if "commentsIds" not in mappings:
            raise ValueError("missing comment identifier mapping")
        keys = set(mappings["commentsIds"][2])
        if any(not set(data[2]) <= keys for data in mappings.values()):
            raise ValueError("comment identifier sets disagree")
        free = (f"{i:08X}" for i in range(1, len(keys)+1) if f"{i:08X}" not in keys)
        for key in sorted(keys):
            if not re.fullmatch(r"[0-9A-F]{8}", key) or int(key, 16) >= 0x7FFFFFFF:
                fresh = next(free)
                for role, (root, ns, lookup) in mappings.items():
                    if key not in lookup:
                        continue
                    lookup[key].set(ns+"durableId", fresh)
                    parts.changes[linked[role]] = root
                counts["comment_ids"] += 1
    return dict(counts)


def mask(parts, args):
    from blind import mask_text
    pattern = re.compile(args.pattern)
    if not args.pattern or pattern.search("") is not None:
        raise ValueError("choose a nonempty pattern")
    roles = ["header", "footer", "footnotes", "endnotes"]
    if args.comments:
        roles.append("comments")

    def views(root):
        for p in root.iter(W+"p"):
            yield text(p)
            if next(p.iter(*EDITS), None) is not None:
                pieces = describe(p, False)
                for removed in (("del", "moveFrom"), ("ins", "moveTo")):
                    yield "".join(t["text"] for t in pieces if t.get("change") not in removed)

    def cover(match):
        if not match[0]:
            raise ValueError("zero-length matches are not supported")
        return "█"*len(match[0])

    parts.changes = {}
    changed = {}
    for name in stories(parts.package, roles):
        root = xml(parts.package, name)
        expected = [pattern.sub(cover, value) for value in views(root)]
        count = mask_text(root, pattern)
        if expected != list(views(root)) or any(pattern.search(t) for t in expected):
            raise ValueError("check matches near protected text, revisions or run boundaries")
        if count:
            parts.changes[name] = root
            changed[name] = count
    if not changed:
        raise ValueError("no matching ordinary text")
    return {"masked": changed}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    actions = p.add_subparsers(dest="action", required=True)
    for action in ("audit", "normalize", "repair", "mask"):
        cmd = actions.add_parser(action)
        cmd.add_argument("source", type=Path)
        if action != "audit":
            cmd.add_argument("output", type=Path)
        if action == "normalize":
            cmd.add_argument("--style", help="only top-level paragraphs with this style")
            cmd.add_argument("--runs", action="store_true")
            cmd.add_argument("--paragraphs", action="store_true")
            cmd.add_argument("--heading-after-pt")
        if action == "mask":
            cmd.add_argument("--pattern", required=True)
            cmd.add_argument("--comments", action="store_true", help="also mask text in comments")
    args = p.parse_args()
    with ZipFile(args.source) as package:
        if args.action == "audit":
            result = report(package)
        else:
            parts = Parts(package)
            require_untracked(settings(parts)[1])
            if args.action == "repair":
                result = repair(parts)
            else:
                result = (normalize if args.action == "normalize" else mask)(parts, args)
            save(package, args.output, parts.changes)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, BadZipFile, ET.LxmlError, re.error) as exc:
        raise SystemExit(str(exc)) from None
