"""Use the current DOCX's embedded source list. No access to the application-wide library."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import subprocess
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

from format_checks import fields
from formatting import related
from native import Parts, control_ids, element, insert_after_text, paragraph, splice, words
from package_io import RID, save, target, xml
from review import MAIN, W, span
from sections import field_runs, require_untracked, settings
from source_list import B, TAG, append_sources, new_list

# Each selection is local to this DOCX. Never assign Word.Options.BibliographyStyle.
STYLES = {"APA": (r"\APASixthEditionOfficeOnline.xsl", "6"),
          "MLA": (r"\MLASeventhEditionOfficeOnline.xsl", "7"),
          "IEEE": (r"\IEEE2006OfficeOnline.xsl", None)}


def sources(parts, *, create=False, allow_empty=False):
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
    if not candidates and create:
        path, root = new_list(parts)
        return path, root, {}
    if not candidates and allow_empty:
        return None, None, {}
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
    if not records and not (allow_empty or create):
        raise ValueError("the document contains no bibliography sources")
    return path, root, records


def cite(parts, args, records):
    tags = [args.tag, *args.also]
    if len(tags) != len(set(tags)) or any(tag not in records or not TAG.fullmatch(tag) for tag in tags):
        raise ValueError("choose distinct, existing, single-token source tags")
    instruction = "CITATION "+r" \m ".join(tags)
    if args.page is not None:
        if len(tags) != 1 or not re.fullmatch(r"\d{1,6}(?:[-–]\d{1,6})?", args.page):
            raise ValueError("a page or page range requires one citation")
        instruction += r" \p "+args.page
    runs = field_runs(instruction)
    if args.before is not None:
        anchor = paragraph(parts.doc, args.before)
        p = ET.Element(W+"p")
        p.extend(runs)
        anchor.addprevious(p)
    else:
        if not args.match or args.paragraph is None:
            raise ValueError("choose --before or a unique --match and --paragraph")
        # span() guards the selected runs, including results of earlier fields.
        p, selection = span(parts.doc, args.paragraph, args.match)
        if p.getparent().tag != W+"body":
            raise ValueError("choose ordinary body text for the citation")
        style = selection[0][0].find(W+"rPr")
        if style is not None:
            for run in runs:
                run.insert(0, deepcopy(style))
        splice(parts.doc, args, lambda old: [*old, *runs] if args.after else runs)
    return dict(tag=args.tag, needs_refresh=True)


def bibliography(parts, args):
    if any(f.kind == "BIBLIOGRAPHY" for f in fields(parts.doc)):
        raise ValueError("bibliography already present; refresh the existing field")
    runs = field_runs("BIBLIOGRAPHY")
    if args.match is not None:
        if args.title is not None or args.before is not None or args.paragraph is None:
            raise ValueError("use --paragraph and --match alone to insert after selected text")
        field = ET.Element(W+"p")
        field.extend(runs)
        return dict(insert_after_text(parts.doc, args, field), needs_refresh=True)
    if args.paragraph is not None:
        raise ValueError("--paragraph requires --match")
    title = "参考文献" if args.title is None else args.title
    if not title.strip() or any(c in title for c in "\r\n\t"):
        raise ValueError("choose a single-line bibliography title")
    styles = xml(parts.package, related(parts.package, "styles"))
    available = {s.get(W+"styleId") for s in styles.findall(W+"style") if s.get(W+"type") == "paragraph"}
    body = parts.doc.find(W+"body")
    ids = control_ids(parts)
    block = ET.Element(W+"sdt")
    props = element(block, "sdtPr")
    element(props, "id", val=next(ids))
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
    element(props, "id", val=next(ids))
    element(props, "bibliography")
    p = element(element(inner, "sdtContent"), "p")
    if "Bibliography" in available:
        element(element(p, "pPr"), "pStyle", val="Bibliography")
    p.extend(runs)
    return dict(title=title, needs_refresh=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("list", "import", "cite", "add", "style", "check", "render", "freeze"):
        cmd = commands.add_parser(name)
        cmd.add_argument("source", type=Path)
        if name in ("list", "check"):
            continue
        cmd.add_argument("output", type=Path)
        if name == "import":
            cmd.add_argument("data", type=Path, help="CSL JSON array or BibTeX .bib")
            continue
        if name in ("render", "freeze"):
            cmd.add_argument("--all-sources", action="store_true", help="also list uncited sources from this document")
            mode = cmd.add_mutually_exclusive_group(required=True)
            mode.add_argument("--numeric", action="store_true", help="number in citation order")
            mode.add_argument("--author-date", action="store_true", help="Pandoc's default author-date style")
            mode.add_argument("--csl", type=Path, help="local independent CSL style")
            continue
        if name == "style":
            cmd.add_argument("style", choices=STYLES)
            continue
        if name == "cite":
            cmd.add_argument("tag")
            cmd.add_argument("--after", action="store_true")
            cmd.add_argument("--also", action="append", default=[], help="another source in this field, repeatable")
            cmd.add_argument("--page", help="page number or range for a single source")
        else:
            cmd.add_argument("--title")
        cmd.add_argument("--before", type=int)
        cmd.add_argument("--paragraph", type=int)
        cmd.add_argument("--match")
    args = parser.parse_args()
    with ZipFile(args.source) as package:
        parts = Parts(package)
        path, root, records = sources(parts, create=args.action == "import", allow_empty=args.action in ("list", "check"))
        if args.action == "list":
            for tag, record in records.items():
                print(json.dumps(dict(tag=tag, title=record.findtext(B+"Title"), year=record.findtext(B+"Year"),
                                      style=root.get("StyleName")), ensure_ascii=False))
            return
        if args.action == "check":
            from citation_render import inventory
            result = inventory(parts, records)
            print(json.dumps(result, ensure_ascii=False))
            if result["missing"]:
                raise SystemExit("unresolved source tags")
            return
        require_untracked(settings(parts)[1])
        if args.action == "import":
            result = append_sources(root, records, args.data)
            parts.changes.pop(MAIN, None)
            parts.changes[path] = root
        elif args.action in ("render", "freeze"):
            from citation_render import format_references
            result = format_references(parts, records, args)
        elif args.action == "cite":
            if args.before is not None and (args.after or args.paragraph is not None or args.match is not None):
                raise ValueError("choose exactly one citation location")
            result = cite(parts, args, records)
        elif args.action == "add":
            result = bibliography(parts, args)
        else:
            name, version = STYLES[args.style]
            root.attrib.update(dict(SelectedStyle=name, StyleName=args.style))
            if version is not None and "Version" in root.attrib:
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
    except (ValueError, KeyError, BadZipFile, ET.XMLSyntaxError, OSError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from None
