"""Inspect author traces or prepare a separate review copy. Do not infer authors from citations."""
import argparse
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unicodedata
from urllib.parse import unquote
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

from chart_edit import unique_links
from format_checks import fields, STORIES
from package_io import CT, editable, REL, RID, TYPES, relpath, save, target, xml
from review import EDITS, MAIN, W
from sections import require_untracked

CP = "{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}"
DC = "{http://purl.org/dc/elements/1.1/}"
APP = "{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}"
IDENTITY = {CP+"coreProperties": {DC+"creator", CP+"lastModifiedBy"},
            APP+"Properties": {APP+"Company", APP+"Manager"}}
PERSONAL = {"AUTHOR", "LASTSAVEDBY", "USERNAME", "USERADDRESS", "USERINITIALS", "FILENAME", "DOCPROPERTY"}
RSIDS = {W+k for k in ("rsidR", "rsidRPr", "rsidDel", "rsidSect", "rsidP", "rsidRDefault", "rsidTr")}
CUSTOM = "docProps/custom.xml"
CUSTOM_LINK = RID[1:-1]+"/custom-properties"


def detach_custom(z, changes):
    """Remove the package-level user property list only, never custom XML or a bound source."""
    rels = xml(z, "_rels/.rels")
    links = [r for r in rels if r.get("Type") == CUSTOM_LINK]
    if not links and CUSTOM not in z.namelist():
        return set()
    types = xml(z, TYPES)
    entries = [t for t in types.findall(CT+"Override") if t.get("PartName") == "/"+CUSTOM]
    if (len(links) != 1 or links[0].get("TargetMode", "Internal") != "Internal"
            or target("", links[0].get("Target", "")) != CUSTOM or relpath(CUSTOM) in z.namelist()
            or len(entries) != 1 or entries[0].get("ContentType") !=
            "application/vnd.openxmlformats-officedocument.custom-properties+xml"
            or xml(z, CUSTOM).tag != "{http://schemas.openxmlformats.org/officeDocument/2006/custom-properties}Properties"):
        raise ValueError("unexpected custom property storage")
    unique_links(z, [CUSTOM])
    rels.remove(links[0])
    types.remove(entries[0])
    changes["_rels/.rels"], changes[TYPES] = rels, types
    return {CUSTOM}


def session_ids(root, remove):
    count = 0
    for n in root.iter():
        for key in RSIDS.intersection(n.attrib):
            count += 1
            if remove:
                del n.attrib[key]
    for n in list(root.iter(W+"rsids", W+"rsid")):
        if n.getparent() is not None and n.getparent().tag in (W+"settings", W+"style"):
            count += 1
            if remove:
                n.getparent().remove(n)
    return count


def normalized(value):
    value = unicodedata.normalize("NFKC", unquote(value)).casefold()
    return "".join(c for c in value if not c.isspace() and unicodedata.category(c) != "Cf")


def terms(path):
    if not path:
        return []
    items = json.loads(path.read_text(encoding="utf-8-sig"))
    if (not isinstance(items, list) or not 1 <= len(items) <= 128 or
            any(not isinstance(s, str) or not s.isprintable() or len(s) > 256 or not normalized(s)
                for s in items) or len(set(map(normalized, items))) != len(items)):
        raise ValueError("supply a JSON array of 1 to 128 distinct, nonempty literal strings")
    return items


def mask_text(root, pattern):
    """Mask only adjacent ordinary text runs. Leave fields, links and bound text for review."""
    protected = set()
    depth = 0
    for n in root.iter(W+"fldChar", W+"t"):
        if n.tag == W+"fldChar":
            depth += {"begin": 1, "end": -1}.get(n.get(W+"fldCharType"), 0)
        elif depth:
            protected.add(n)

    def mask(nodes):
        value = "".join(t.text or "" for t in nodes)
        replaced, count = pattern.subn(lambda m: "█"*len(m[0]), value)
        if count:
            start = 0
            for t in nodes:
                end = start+len(t.text or "")
                t.text = replaced[start:end]
                start = end
        return count

    total = 0
    for p in root.iter(W+"p"):
        if next(p.iterancestors(W+"sdt", W+"fldSimple", W+"customXml", *EDITS), None) is not None:
            continue
        group = []
        for run in p:
            if (run.tag == W+"r" and all(n.tag in (W+"t", W+"rPr") for n in run)
                    and all(t not in protected for t in run.findall(W+"t"))):
                group.extend(run.findall(W+"t"))
            else:
                total += mask(group)
                group = []
        total += mask(group)
    return total


def literal(value):
    # Do not black out a short family name inside a longer English word.
    left = r"(?<![A-Za-z0-9])" if value[0].isascii() and value[0].isalnum() else ""
    right = r"(?![A-Za-z0-9])" if value[-1].isascii() and value[-1].isalnum() else ""
    return left+re.escape(value)+right


def location(root, path, embedded):
    if embedded:
        return "workbook"
    if root.tag in IDENTITY:
        return "properties"
    if path.endswith(".rels"):
        return "relationships"
    if path.startswith("customxml/"):
        return "custom_xml"
    if path.startswith("word/charts/"):
        return "chart"
    return ET.QName(root).localname if root.tag in STORIES else "other_xml"


class Scan:
    def __init__(self, words, prepare=False, mask=False, drop_custom=False, remove_rsids=False):
        self.words = [normalized(s) for s in words]
        self.prepare = prepare
        self.drop_custom = drop_custom
        self.remove_rsids = remove_rsids
        self.removed = set()
        self.pattern = re.compile("|".join(map(literal, sorted(words, key=len, reverse=True))), re.I) if mask else None
        self.blocks = Counter()
        self.manual = Counter()
        self.changes = Counter()
        self.hits = set()

    def search(self, area, value):
        if self.words and value:
            flat = normalized(value)
            for i, word in enumerate(self.words, 1):
                if word in flat:
                    self.hits.add((area, i))

    def check_xml(self, root, area):
        changed = False
        if root.tag in IDENTITY:
            for node in list(root):
                if node.tag not in IDENTITY[root.tag] or not "".join(node.itertext()).strip():
                    continue
                if self.prepare:
                    root.remove(node)
                    self.changes[area+".identity"] += 1
                    changed = True
                else:
                    self.blocks[area+".identity"] += 1
        if root.tag == W+"settings":
            try:
                require_untracked(root)
            except ValueError:
                self.blocks["tracking_or_protection"] += 1
        if root.tag in STORIES:
            for f in fields(root):
                if f.kind in PERSONAL:
                    self.blocks["identity_field"] += 1
            if self.pattern:
                count = mask_text(root, self.pattern)
                if count:
                    self.changes[area+".masked"] += count
                    changed = True
        if next(root.iter(*EDITS, W+"comment", W+"commentReference"), None) is not None or any(
                n.get(W+"author") for n in root.iter()):
            self.blocks["comments_or_revisions"] += 1
        for n in root.iter(W+"dataBinding"):
            self.blocks["bound_control"] += 1
        for link in root.iter(REL+"Relationship"):
            if link.get("TargetMode") == "External":
                uri = unquote(link.get("Target", "")).strip().casefold()
                if uri.startswith(("mailto:", "file:", "\\\\", "/")) or not uri.startswith(("https:", "http:")):
                    self.blocks["contact_or_local_link"] += 1
                else:
                    self.manual["external_links"] += 1
        if self.words:
            # Match across adjacent runs, including field caches and deleted or hidden text.
            self.search(area, "".join(root.itertext()))
            for n in root.iter():
                for key, value in n.attrib.items():
                    # Schema enumerations and relationship types aren't authored strings.
                    if (key == W+"type" or (root.tag == REL+"Relationships" and key == "Type")
                            or (root.tag == CT+"Types" and key == "ContentType")):
                        continue
                    self.search(area, value)
                if not isinstance(n.tag, str):
                    self.search(area, n.text)
        return changed

    def package(self, z, embedded=False):
        editable(z)
        changes = {}
        if not embedded and (MAIN not in z.namelist() or xml(z, MAIN).tag != W+"document"):
            raise ValueError("expected a Word document")
        if self.drop_custom and not embedded:
            self.removed = detach_custom(z, changes)
            if self.removed:
                self.changes["custom_properties"] += 1
        self.search("archive", z.comment.decode("utf8", "replace"))
        for info in z.infolist():
            name = info.filename
            if not embedded and name in self.removed:
                continue
            path = name.lower()
            self.search("archive", name)
            self.search("archive", info.comment.decode("utf8", "replace"))
            if not embedded and path.startswith("word/embeddings/") and path.endswith(".xlsx"):
                self.manual["workbooks"] += 1
                if info.file_size > 32*1024*1024:
                    self.blocks["large_embedding"] += 1
                    continue
                with ZipFile(BytesIO(z.read(info))) as inner:
                    if sum(e.file_size for e in inner.infolist()) > 64*1024*1024:
                        self.blocks["large_embedding"] += 1
                        continue
                    edits = self.package(inner, embedded=True)
                    if edits:
                        with TemporaryDirectory() as folder:
                            tmp = Path(folder)/"chart.xlsx"
                            save(inner, tmp, edits)
                            from validate_docx import require_valid
                            changes[name] = require_valid(name, tmp.read_bytes())
                continue
            if "/embeddings/" in path or path.endswith((".bin", ".vba", ".exe")):
                self.blocks["unsupported_embedding"] += 1
            if "/media/" in path or path.startswith("docprops/thumbnail"):
                self.manual["media_or_thumbnail"] += 1
            if path.startswith(("word/people", "word/comments", "xl/persons/", "xl/comments", "xl/threadedcomments/")):
                self.blocks["review_part"] += 1
            if path.startswith("customxml/item") and not path.startswith("customxml/itemprops"):
                self.manual["custom_xml"] += 1
            if path == "docprops/custom.xml":
                self.manual["custom_properties"] += 1
            if not path.endswith((".xml", ".rels", ".vml")):
                continue
            root = changes[name] if name in changes else xml(z, name)
            if not embedded and path.startswith("word/") and path.endswith(".xml"):
                count = session_ids(root, self.remove_rsids)
                if count and self.remove_rsids:
                    self.changes["session_ids"] += count
                    changes[name] = root
                elif count:
                    self.manual["session_ids"] += count
            if self.check_xml(root, location(root, path, embedded)):
                changes[name] = root
        return changes

    def report(self):
        return dict(blocked=self.blocks, hits=sorted(self.hits), manual_review=self.manual, changes=self.changes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for action in ("audit", "prepare"):
        cmd = modes.add_parser(action)
        cmd.add_argument("source", type=Path)
        cmd.add_argument("--terms", type=Path, help="local JSON array of literal identity strings")
        if action == "prepare":
            cmd.add_argument("output", type=Path)
            cmd.add_argument("--mask", action="store_true", help="mask explicit terms in ordinary Word text only")
            cmd.add_argument("--drop-custom", action="store_true", help="delete all Word custom document properties")
            cmd.add_argument("--remove-rsids", action="store_true", help="remove Word editing session IDs")
        else:
            cmd.add_argument("--strict", action="store_true", help="fail on blockers or matches")
    args = parser.parse_args()
    prepare = args.mode == "prepare"
    words = terms(args.terms)
    if prepare and args.mask and not words:
        parser.error("--mask requires --terms")
    dest = args.output if prepare else args.source
    if any(p.suffix.lower() != ".docx" for p in (args.source, dest)):
        parser.error("use DOCX files")
    scan = Scan(words, prepare, prepare and args.mask, prepare and args.drop_custom, prepare and args.remove_rsids)
    scan.search("filename", dest.name)
    with ZipFile(args.source) as z:
        changes = scan.package(z)
        if prepare and not scan.blocks and not scan.hits:
            save(z, dest, changes, keep=set(z.namelist())-scan.removed)
        print(json.dumps({**scan.report(), "written": prepare and not (scan.blocks or scan.hits)}))
        if (prepare or args.strict) and (scan.blocks or scan.hits):
            raise SystemExit("review unresolved traces; no output written")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, BadZipFile, ET.XMLSyntaxError, KeyError, RuntimeError):
        raise SystemExit("check input, terms, package structure and unused output name") from None
