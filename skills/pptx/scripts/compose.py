"""Select, reorder and duplicate slides with independent charts, data and notes."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import posixpath
import re
from urllib.parse import quote, unquote
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET
from format_checks import MAX_AXIS_ID, P14, chart_issues, sections, slide_id
from package_io import CT, REL, RID, TYPES, editable, parse, relpath, save, target, template_main, xml

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
APP = "{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
MAIN = "ppt/presentation.xml"
SLIDE = RID[1:-1]+"/slide"


def append_slide(deck, layout_part):
    """Append a python-pptx slide to the last section, using the exact layout part."""
    layout, = (l for m in deck.slide_masters for l in m.slide_layouts
               if str(l.part.partname).lstrip("/") == layout_part)
    listing, _ = sections(deck._element)
    if listing is not None:
        members = listing.findall(P14+"section")[-1].find(P14+"sldIdLst")
        if any(node.tag != P14+"sldId" for node in members):
            raise ValueError("extended section membership requires the native editor")
    page = deck.slides.add_slide(layout)
    if listing is not None:
        ET.SubElement(members, P14+"sldId", id=str(page.slide_id))
        sections(deck._element)
    return page


def selection(spec, count):
    if not spec:
        return list(range(1, count+1))
    numbers = []
    for token in spec.split(","):
        m = re.fullmatch(r"([1-9]\d*)(?:-([1-9]\d*))?", token.strip())
        if not m:
            raise ValueError("expected one-based slides, e.g. 3,1-2,3")
        a, b = int(m[1]), int(m[2] or m[1])
        if not a <= b <= count:
            raise ValueError("slide out of range")
        numbers.extend(range(a, b+1))
    return numbers


class Deck:
    def __init__(self, package, args):
        editable(package)
        self.source = package
        self.names = set(package.namelist())
        if args.source.suffix.lower() not in (".pptx", ".potx") or args.output.suffix.lower() != ".pptx":
            raise ValueError("expected a PPTX or POTX input and PPTX output")
        types = (template_main(package, args.source, args.output) if args.source.suffix.lower() == ".potx"
                 else xml(package, TYPES))
        self.main = xml(package, MAIN)
        self.links = xml(package, relpath(MAIN))
        self.changes = {MAIN: self.main, relpath(MAIN): self.links, TYPES: types}
        self.types = types
        self.overrides = {e.get("PartName").lstrip("/"): e for e in types.findall(CT+"Override")}
        if (any(n.lower().startswith(("ppt/comments/", "ppt/vbaproject", "ppt/threadedcomments/"))
                for n in self.names) or self.main.find(P+"custShowLst") is not None):
            raise ValueError("comments, custom shows or macros require the native editor")
        self.reserved = set(self.names)
        self.counter = {}
        self.slide_paths = set()
        self.omitted_layouts = set()

    def read(self, path):
        if path in self.changes:
            value = self.changes[path]
            return parse(value) if isinstance(value, bytes) else value
        return xml(self.source, path)

    def allocate(self, old):
        stem, suffix = posixpath.splitext(old)
        prefix = re.sub(r"\d+$", "", stem)
        number = self.counter.get((prefix, suffix), 0)+1
        while prefix+str(number)+suffix in self.reserved:
            number += 1
        self.counter[prefix, suffix] = number
        new = prefix+str(number)+suffix
        self.reserved.add(new)
        if old in self.overrides:
            entry = deepcopy(self.overrides[old])
            entry.set("PartName", "/"+new)
            self.types.append(entry)
        return new

    def clone(self, old, copied):
        if old in copied:
            return copied[old]
        new = self.allocate(old)
        copied[old] = new
        self.changes[new] = self.source.read(old)
        if relpath(old) not in self.names:
            return new
        rels = xml(self.source, relpath(old))
        self.changes[relpath(new)] = rels
        for rel in rels.findall(REL+"Relationship"):
            if rel.get("TargetMode") == "External":
                continue
            dest = target(old, rel.get("Target"))
            # Notes point back to their owner. Links to other slides keep their target.
            if dest in copied:
                dest = copied[dest]
            elif (dest.startswith(("ppt/slideLayouts/", "ppt/slideMasters/", "ppt/notesMasters/",
                                  "ppt/theme/", "ppt/media/", "ppt/slides/"))):
                continue
            elif dest.startswith(("ppt/notesSlides/", "ppt/charts/", "ppt/embeddings/",
                                  "ppt/diagrams/", "ppt/drawings/", "ppt/tags/")):
                dest = self.clone(dest, copied)
            else:
                raise ValueError("unsupported slide dependency: "+dest)
            rel.set("Target", quote(posixpath.relpath(dest, posixpath.dirname(new)), safe="/"))
        return new

    def update_sections(self, listing, owners, wanted, slides):
        # Keep section identities and extensions. A section cannot occur in
        # two separate blocks without creating a new section identity.
        groups = listing.findall(P14+"section")
        if set(groups) != set(owners) or len(groups) != len(listing):
            raise ValueError("empty or extended section list requires the native editor")
        for group in groups:
            listing.remove(group)
            members = group.find(P14+"sldIdLst")
            for member in list(members):
                if member.tag != P14+"sldId" or len(member) or set(member.attrib) != {"id"}:
                    raise ValueError("extended section membership requires the native editor")
                members.remove(member)
        previous = None
        for index, slide in zip(wanted, slides, strict=True):
            group = owners[index-1]
            if group is not previous:
                if group.getparent() is not None:
                    raise ValueError("requested order would split a section")
                listing.append(group)
                previous = group
            ET.SubElement(group.find(P14+"sldIdLst"), P14+"sldId", id=slide.get("id"))
        sections(self.main)

    def arrange(self, spec):
        listing = self.main.find(P+"sldIdLst")
        if listing is None or not len(listing):
            raise ValueError("empty presentation")
        original = listing.findall(P+"sldId")
        slides = {r.get("Id"): r for r in self.links if r.get("Type") == SLIDE}
        wanted = selection(spec, len(original))
        # Removing a slide does not remove its layout from the master. Report only
        # layouts that lose their last example, not the template's original blanks.
        for i in set(range(1, len(original)+1)).difference(wanted):
            path = target(MAIN, slides[original[i-1].get(RID+"id")].get("Target"))
            if relpath(path) in self.names:
                for rel in self.read(relpath(path)).findall(REL+"Relationship"):
                    if rel.get("TargetMode") != "External" and rel.get("Type", "").endswith("/slideLayout"):
                        self.omitted_layouts.add(target(path, rel.get("Target")))
        section_list, owners = sections(self.main)
        reserved_ids = {slide_id(e) for e in original}
        if len(reserved_ids) != len(original) or None in reserved_ids:
            raise ValueError("invalid or duplicate slide ID")
        available = (i for i in range(256, 2**31) if i not in reserved_ids)
        used = {r.get("Id") for r in self.links}
        next_rid = 1
        for item in original:
            listing.remove(item)
        for item in slides.values():
            self.links.remove(item)
        order = []
        for i in wanted:
            item = original[i-1]
            rel = slides[item.get(RID+"id")]
            path = target(MAIN, rel.get("Target"))
            if path in self.slide_paths:
                path = self.clone(path, {})
                while "rId"+str(next_rid) in used:
                    next_rid += 1
                rid = "rId"+str(next_rid)
                used.add(rid)
                rel = ET.Element(REL+"Relationship", Id=rid, Type=SLIDE,
                                 Target=posixpath.relpath(path, "ppt"))
                item = ET.Element(P+"sldId", {"id": str(next(available)), RID+"id": rid})
            self.links.append(rel)
            listing.append(item)
            self.slide_paths.add(path)
            order.append(path)
        if wanted != list(range(1, len(original)+1)):
            if section_list is not None:
                self.update_sections(section_list, owners, wanted, listing.findall(P+"sldId"))
            self.metadata(order, wanted[0] != 1)
            self.refresh_numbers(order)
        return wanted

    def refresh_numbers(self, paths):
        # Hidden slides still occupy a position. Never change literal page labels.
        notes = set()
        for number, slide in enumerate(paths, int(self.main.get("firstSlideNum", "1"))):
            parts = [slide]
            if relpath(slide) in self.names or relpath(slide) in self.changes:
                for r in self.read(relpath(slide)):
                    if r.get("Type", "").endswith("/notesSlide") and r.get("TargetMode") != "External":
                        path = target(slide, r.get("Target"))
                        if path in notes:
                            raise ValueError("slides have a shared notes part")
                        notes.add(path)
                        parts.append(path)
            for path in parts:
                root = self.read(path)
                for field in root.iter(A+"fld"):
                    if field.get("type", "").lower() != "slidenum":
                        continue
                    value = field.find(A+"t")
                    if value is not None and re.fullmatch(r"-?\d+", value.text or "") and int(value.text) != number:
                        value.text = str(number)
                        self.changes[path] = root

    def metadata(self, paths, changed_cover):
        if changed_cover:
            links = xml(self.source, relpath(""))
            for rel in list(links):
                if rel.get("Type", "").endswith("/thumbnail"):
                    links.remove(rel)
            self.changes[relpath("")] = links
        name = "docProps/app.xml"
        if name not in self.names:
            return
        app = xml(self.source, name)
        hidden = sum(self.read(p).get("show") in ("0", "false", "off") for p in paths)
        notes = sum(any(r.get("Type", "").endswith("/notesSlide") for r in self.read(relpath(p)))
                    for p in paths if relpath(p) in self.names or relpath(p) in self.changes)
        for tag, value in (("Slides", len(paths)), ("HiddenSlides", hidden), ("Notes", notes)):
            node = app.find(APP+tag)
            if node is not None:
                node.text = str(value)
        for node in list(app):
            if node.tag in (APP+"HeadingPairs", APP+"TitlesOfParts"):
                app.remove(node)
        self.changes[name] = app

    def reachable(self):
        keep = {TYPES}
        stack = [""]
        while stack:
            part = stack.pop()
            link = relpath(part)
            if link not in self.changes and link not in self.names:
                continue
            keep.add(link)
            for rel in self.read(link).findall(REL+"Relationship"):
                if rel.get("TargetMode") == "External":
                    continue
                dest = target(part, rel.get("Target"))
                if part in self.slide_paths and rel.get("Type", "").endswith("/slideLayout"):
                    self.omitted_layouts.discard(dest)
                if dest not in self.changes and dest not in self.names:
                    raise ValueError("missing dependency: "+dest)
                if dest.startswith("ppt/slides/") and dest not in self.slide_paths:
                    raise ValueError("a retained slide or layout links to an omitted slide")
                if dest not in keep:
                    keep.add(dest)
                    stack.append(dest)
        if MAIN not in keep or not self.slide_paths.issubset(keep):
            raise ValueError("invalid presentation links")
        for e in self.types.findall(CT+"Override"):
            if e.get("PartName").lstrip("/") not in keep:
                self.types.remove(e)
        return keep

    def charts(self, keep):
        for entry in self.types.findall(CT+"Override"):
            if not entry.get("ContentType", "").endswith(".drawingml.chart+xml"):
                continue
            part = unquote(entry.get("PartName", "").lstrip("/"))
            if part in keep:
                yield part, self.read(part)

    def repair_label_extensions(self, keep):
        """Remove only empty MS-ODRAWXML data label extensions left by desktop saves."""
        count = 0
        for part, root in self.charts(keep):
            for node in list(root.iter(C+"ext")):
                if (node.attrib != {"uri": "{CE6537A1-D6FC-4f65-9D91-7224C49458BB}"}
                        or len(node) or (node.text or "").strip()):
                    continue
                listing = node.getparent()
                if listing.tag != C+"extLst" or listing.getparent().tag not in (C+"dLbl", C+"dLbls"):
                    continue
                listing.remove(node)
                if not len(listing) and not listing.attrib and not (listing.text or "").strip():
                    listing.getparent().remove(listing)
                self.changes[part] = root
                count += 1
        return count

    def repair_axes(self, keep):
        """Keep every axis reference in the range shared by the schema and PowerPoint."""
        count = 0
        for part, root in self.charts(keep):
            axes = list(root.iter(C+"axId", C+"crossAx"))
            ids = {int(el.get("val", "")) for el in axes}
            if any(n < -(2**31) or n >= 2**32 for n in ids):
                raise ValueError("invalid chart axis ID in "+part)
            # Do not wrap negatives modulo 2**32. That can make the entire file unopenable.
            available = (n for n in range(1, MAX_AXIS_ID+1) if n not in ids)
            remap = {n: next(available) for n in sorted(ids) if not 1 <= n <= MAX_AXIS_ID}
            if not remap:
                continue
            for el in axes:
                old = int(el.get("val"))
                if old in remap:
                    el.set("val", str(remap[old]))
            for issue in chart_issues(root):
                if "axis" in issue[0]:
                    raise ValueError(f"{part}: {issue[0]}")
            self.changes[part] = root
            count += len(remap)
        return count

    def repair_themes(self):
        """Keep the first owner's theme and give each additional master a private copy."""
        seen, count = set(), 0
        masters = {"slideMaster", "notesMaster", "handoutMaster"}
        owners = sorted((target(MAIN, r.get("Target")) for r in self.links
                         if r.get("Type", "").rsplit("/", 1)[-1] in masters
                         and r.get("TargetMode") != "External"), key=lambda n: not n.startswith("ppt/slideMasters/"))
        for part in owners:
            name = relpath(part)
            if name not in self.names:
                continue
            rels = self.read(name)
            for entry in rels.findall(REL+"Relationship"):
                if not entry.get("Type", "").endswith("/theme") or entry.get("TargetMode") == "External":
                    continue
                path = target(part, entry.get("Target"))
                if path in seen:
                    dest = self.allocate(path)
                    self.changes[dest] = self.source.read(path)
                    if relpath(path) in self.names:
                        self.changes[relpath(dest)] = self.source.read(relpath(path))
                    entry.set("Target", quote(posixpath.relpath(dest, posixpath.dirname(part)), safe="/"))
                    self.changes[name] = rels
                    count += 1
                seen.add(path)
        listing = self.main.find(P+"sldIdLst")
        notes = self.main.find(P+"notesMasterIdLst")
        if listing is not None and notes is not None and self.main.index(notes) > self.main.index(listing):
            anchor = self.main.find(P+"handoutMasterIdLst")
            (anchor if anchor is not None else listing).addprevious(notes)
        return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--slides", help="one-based order, e.g. 2,1,2 or 3-6; defaults to all")
    parser.add_argument("--repair-axes", action="store_true", help="assign PowerPoint-compatible chart axis IDs")
    parser.add_argument("--repair-label-extensions", action="store_true",
                        help="remove empty PowerPoint data label extensions from charts")
    parser.add_argument("--repair-themes", action="store_true", help="separate shared master themes in the output")
    args = parser.parse_args()
    with ZipFile(args.source) as source:
        deck = Deck(source, args)
        chart_repair = args.repair_axes or args.repair_label_extensions
        if chart_repair and not args.slides and not args.repair_themes and args.source.suffix.lower() == ".pptx":
            # A chart repair must not reorder relationships or prune unrelated parts.
            numbers = selection(None, len(deck.main.findall(P+"sldIdLst/"+P+"sldId")))
            if not numbers:
                raise ValueError("empty presentation")
            deck.changes.clear()
            keep, split = deck.names, 0
        else:
            numbers = deck.arrange(args.slides)
            split = deck.repair_themes() if args.repair_themes else 0
            keep = deck.reachable()
        fixed = deck.repair_axes(keep) if args.repair_axes else 0
        removed = deck.repair_label_extensions(keep) if args.repair_label_extensions else 0
        save(source, args.output, deck.changes, keep=keep)
        result = dict(slides=numbers, axes_fixed=fixed, themes_split=split, label_extensions_removed=removed,
                      dropped_parts=sum(n not in keep and not n.endswith("/") for n in deck.names))
        if retained := sorted(deck.omitted_layouts & keep):
            result["review_unused_layouts"] = retained
        print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, KeyError, ValueError, OSError, ET.XMLSyntaxError) as exc:
        raise SystemExit(str(exc)) from None
