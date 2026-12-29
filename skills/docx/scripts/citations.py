"""Use the current DOCX's embedded source list. No access to the application-wide library."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

from format_checks import fields
from formatting import related
from native import Parts, control_id, element, paragraph, splice, words
from package_io import RID, save, target, xml
from review import MAIN, W, slice_run, span
from sections import field_runs, require_untracked, settings

B = "{http://schemas.openxmlformats.org/officeDocument/2006/bibliography}"
# Each selection is local to this DOCX. Never assign Word.Options.BibliographyStyle.
STYLES = {"APA": (r"\APASixthEditionOfficeOnline.xsl", "6"),
          "MLA": (r"\MLASeventhEditionOfficeOnline.xsl", "7"),
          "IEEE": (r"\IEEE2006OfficeOnline.xsl", None)}


def sources(parts):
    candidates = []
    for rel in parts.rels:
        if rel.get("Type") != RID[1:-1]+"/customXml":
            continue
        if rel.get("TargetMode", "Internal") != "Internal":
            raise ValueError("external source data is unsupported")
        path = target(MAIN, rel.get("Target", ""))
        root = xml(parts.package, path)
        if root.tag == B+"Sources":
            candidates.append((path, root))
    if len(candidates) != 1:
        raise ValueError("expected one embedded Word bibliography source list")
    path, root = candidates[0]
    records = {}
    used = set()
    for node in root.findall(B+"Source"):
        keys = node.findall(B+"Tag")
        tag = (keys[0].text or "") if len(keys) == 1 else ""
        if not tag.strip() or tag.casefold() in used:
            raise ValueError("empty or ambiguous source tag")
        used.add(tag.casefold())
        records[tag] = node
    if not records:
        raise ValueError("the document contains no bibliography sources")
    return path, root, records


def cite(parts, args, records):
    if args.tag not in records or not re.fullmatch(r"[\w.:-]{1,255}", args.tag):
        raise ValueError("choose an existing single-token source tag")
    runs = field_runs("CITATION "+args.tag)
    if args.before is not None:
        anchor = paragraph(parts.doc, args.before)
        p = ET.Element(W+"p")
        p.extend(runs)
        anchor.addprevious(p)
    else:
        if not args.match or args.paragraph is None:
            raise ValueError("choose --before or a unique --match and --paragraph")
        paragraph(parts.doc, args.paragraph)
        splice(parts.doc, args, lambda old: [*old, *runs] if args.after else runs)
    return dict(tag=args.tag, needs_refresh=True)


def after_match(root, args, runs):
    """Isolate generated paragraphs so their hanging indent never reaches the surrounding prose."""
    p = paragraph(root, args.paragraph)
    _, affected = span(root, args.paragraph, args.match)
    last, text, _, stop = affected[-1]
    if (any(n.tag not in {W+"pPr", W+"r"} for n in p) or
            any(n.tag not in {W+"rPr", W+"t"} for r in p.findall(W+"r") for n in r) or
            next(p.iter(*(W+k for k in ("sectPr", "pPrChange", "rPrChange", "numPr", "framePr"))), None) is not None):
        raise ValueError("insert after ordinary body text without numbering, section breaks or anchors")
    suffix = list(p)[p.index(last)+1:]
    if stop < len(text):
        suffix.insert(0, slice_run(last, text[stop:]))
        p.replace(last, slice_run(last, text[:stop]))
    field = ET.Element(W+"p")
    field.extend(runs)
    p.addnext(field)
    if suffix:
        tail = ET.Element(W+"p")
        props = p.find(W+"pPr")
        if props is not None:
            copied = deepcopy(props)
            for n in copied.findall(W+"pageBreakBefore"):
                copied.remove(n)
            tail.append(copied)
        tail.extend(suffix)
        field.addnext(tail)
    return dict(after=args.match, split=bool(suffix), needs_refresh=True)


def bibliography(parts, args):
    if any(f.kind == "BIBLIOGRAPHY" for f in fields(parts.doc)):
        raise ValueError("bibliography already present; refresh the existing field")
    runs = field_runs("BIBLIOGRAPHY")
    if args.match is not None:
        if args.title is not None or args.before is not None or args.paragraph is None:
            raise ValueError("use --paragraph and --match alone to insert after selected text")
        return after_match(parts.doc, args, runs)
    if args.paragraph is not None:
        raise ValueError("--paragraph requires --match")
    title = "参考文献" if args.title is None else args.title
    if not title.strip() or any(c in title for c in "\r\n\t"):
        raise ValueError("choose a single-line bibliography title")
    styles = xml(parts.package, related(parts.package, "styles"))
    available = {s.get(W+"styleId") for s in styles.findall(W+"style") if s.get(W+"type") == "paragraph"}
    body = parts.doc.find(W+"body")
    block = ET.Element(W+"sdt")
    props = element(block, "sdtPr")
    element(props, "id", val=control_id(parts.doc))
    gallery = element(props, "docPartObj")
    element(gallery, "docPartGallery", val="Bibliographies")
    element(gallery, "docPartUnique")
    if args.before is not None:
        paragraph(parts.doc, args.before).addprevious(block)
    elif body.find(W+"sectPr") is not None:
        body.find(W+"sectPr").addprevious(block)
    else:
        body.append(block)
    content = element(block, "sdtContent")
    heading = element(content, "p")
    pr = element(heading, "pPr")
    if "Heading1" in available:
        element(pr, "pStyle", val="Heading1")
    element(pr, "keepNext")
    words(heading, title)
    inner = element(content, "sdt")
    props = element(inner, "sdtPr")
    element(props, "id", val=control_id(parts.doc))
    element(props, "bibliography")
    p = element(element(inner, "sdtContent"), "p")
    if "Bibliography" in available:
        element(element(p, "pPr"), "pStyle", val="Bibliography")
    p.extend(runs)
    return dict(title=title, needs_refresh=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("list", "cite", "add", "style"):
        cmd = commands.add_parser(name)
        cmd.add_argument("source", type=Path)
        if name == "list":
            continue
        cmd.add_argument("output", type=Path)
        if name == "style":
            cmd.add_argument("style", choices=STYLES)
            continue
        if name == "cite":
            cmd.add_argument("tag")
            cmd.add_argument("--after", action="store_true")
        else:
            cmd.add_argument("--title")
        cmd.add_argument("--before", type=int)
        cmd.add_argument("--paragraph", type=int)
        cmd.add_argument("--match")
    args = parser.parse_args()
    with ZipFile(args.source) as package:
        parts = Parts(package)
        path, root, records = sources(parts)
        if args.action == "list":
            for tag, record in records.items():
                print(json.dumps(dict(tag=tag, title=record.findtext(B+"Title"), year=record.findtext(B+"Year"),
                                      style=root.get("StyleName")), ensure_ascii=False))
            return
        require_untracked(settings(parts)[1])
        if args.action == "cite":
            if args.before is not None and (args.after or args.paragraph is not None or args.match is not None):
                raise ValueError("choose exactly one citation location")
            result = cite(parts, args, records)
        elif args.action == "add":
            result = bibliography(parts, args)
        else:
            name, version = STYLES[args.style]
            root.attrib.update(dict(SelectedStyle=name, StyleName=args.style))
            if version is not None:
                root.set("Version", version)
            else:
                root.attrib.pop("Version", None)
            root.attrib.pop("URI", None)
            parts.changes = {path: root}
            result = dict(style=args.style, version=version, needs_refresh=True)
        save(package, args.output, parts.changes)
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, BadZipFile, ET.XMLSyntaxError, OSError) as exc:
        raise SystemExit(str(exc)) from None
