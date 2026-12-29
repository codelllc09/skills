"""Audit fonts in a PPTX against the local machine, a playback inventory or an exported PDF."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import subprocess
from zipfile import BadZipFile

from lxml import etree as ET
from pptx.package import Package

from font_inventory import inventory, key, missing_glyphs, read_inventory
from font_usage import spans, uses
from format_checks import partial_content


def pdf_pages(path):
    # Use only text and font names. No images or HTML files are written.
    raw = subprocess.check_output(["pdftohtml", "-xml", "-stdout", "-i", "-nomerge",
                                   "-fontfullname", str(path.resolve())], timeout=90)
    root = ET.fromstring(raw, ET.XMLParser(resolve_entities=False, no_network=True))
    fonts = {}
    for page in root.iter("page"):
        fonts.update((f.get("id"), re.sub(r"^[A-Z]{6}\+", "", f.get("family", "")))
                     for f in page.iter("fontspec"))
        chunks = defaultdict(set)
        for t in page.iter("text"):
            if not (font := fonts.get(t.get("font"))):
                continue
            for _, chunk in spans("".join(t.itertext())):
                chunks[chunk].add(font)
        yield chunks


def same_face(actual, expected):
    # Allow PostScript style suffixes, but not related families such as Arial Narrow.
    stem = "".join(c for c in expected.casefold() if c.isalnum())
    full = "".join(c for c in actual.casefold() if c.isalnum())
    return full.startswith(stem) and re.fullmatch(
        r"(?:ps)?(?:regular|roman|bold|semibold|medium|light)?(?:italic|oblique)?(?:mt)?", full[len(stem):])


def compare_pdf(records, chunks, names, issues):
    origins = defaultdict(set)
    for ref, parts in records.items():
        for chunk in parts:
            if len(chunk) >= 2 and any(c.isalnum() for c in chunk):
                origins[chunk].add(ref)
    matched, changes = 0, set()
    for chunk, refs in origins.items():
        seen = chunks.get(chunk, set())
        if len(refs) != 1 or len(seen) != 1:
            continue
        shape, kind, face = next(iter(refs))
        if not face:
            continue
        actual = next(iter(seen))
        matched += 1
        if not same_face(actual, names.get(key(face), face)):
            changes.add((shape, kind, face, actual))
    for shape, kind, face, actual in sorted(changes):
        issues.append(dict(shape=shape, kind=kind, font=face, reason="rendered_font", actual=actual))
    return dict(matched=matched, candidates=len(origins))


def audit(slide, names, coverage, pdf=None):
    records = uses(slide)
    issues, unchecked, fonts = [], set(), set()
    for (shape, kind, face), chunks in records.items():
        entry = dict(shape=shape, kind=kind, font=face)
        if not face:
            issues.append(dict(**entry, reason="unresolved_font"))
            continue
        fonts.add(face)
        resolved = names.get(key(face))
        if not resolved:
            issues.append(dict(**entry, reason="missing_family"))
            continue
        charset = coverage.get(key(resolved))
        if charset is None:
            unchecked.add(face)
            continue
        missing = list(missing_glyphs(set("".join(chunks)), charset))
        if missing:
            issues.append(dict(**entry, reason="missing_glyphs", codepoints=missing[:24], count=len(missing)))
    result = dict(fonts=sorted(fonts), coverage_unknown=sorted(unchecked), issues=issues,
                  partial=list(partial_content(slide.element)))
    if pdf is not None:
        result["pdf"] = compare_pdf(records, pdf, names, issues)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?")
    parser.add_argument("--slide", type=int, help="one slide in presentation order")
    parser.add_argument("--inventory", type=Path, help="export local families to a new file and exit")
    parser.add_argument("--target", type=Path, help="JSON font inventory from a playback device")
    parser.add_argument("--pdf", type=Path, help="compare unique text with a matching PDF export")
    args = parser.parse_args()
    if args.inventory:
        if args.source or args.slide is not None or args.target or args.pdf:
            parser.error("--inventory is a separate export command")
        data = inventory()
        with args.inventory.open("x", encoding="utf-8") as out:
            json.dump(data, out, ensure_ascii=False)
        print(json.dumps(dict(families=len(data["families"]), coverage=len(data["coverage"]))))
        return
    if not args.source:
        parser.error("supply a presentation or --inventory")
    deck = Package.open(args.source).main_document_part.presentation
    if args.slide is not None and not 1 <= args.slide <= len(deck.slides):
        parser.error("slide out of range")
    names, coverage = read_inventory(args.target)
    selected = [args.slide] if args.slide else list(range(1, len(deck.slides)+1))

    def hidden(n):
        return deck.slides[n-1].element.get("show") in ("0", "false", "off")

    rendered = {}
    if args.pdf:
        pages = list(pdf_pages(args.pdf))
        visible = [i for i in range(1, len(deck.slides)+1) if not hidden(i)]
        if args.slide and len(pages) == 1:
            visible = selected
        if len(pages) != len(visible):
            parser.error("PDF page count does not match visible slides")
        rendered = dict(zip(visible, pages))
    failed = False
    for n in selected:
        row = audit(deck.slides[n-1], names, coverage, rendered.get(n))
        if args.pdf and n not in rendered:
            row["pdf"] = {"skipped": "hidden"}
        print(json.dumps(dict(slide=n, hidden=hidden(n), **row), ensure_ascii=False))
        failed |= bool(row["issues"])
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, KeyError, OSError, ValueError, ET.XMLSyntaxError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from None
