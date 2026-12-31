"""Edit selected slide text, table cells or notes with one package write."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET
from format_checks import slide_index, unsigned
from package_io import REL, RID, TYPES, relpath, save, target, xml
from presentation_types import MAIN, template_types

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
LINK = RID[1:-1]+"/hyperlink"


class Parts:
    """Parse only the selected parts. Batch edits share the same XML trees."""
    def __init__(self, package):
        self.package = package
        self.cache = {}
        self.changes = {}
        self.ids, self.slides = slide_index(self.read(MAIN), self.read(relpath(MAIN)))

    def read(self, name):
        if name not in self.cache:
            self.cache[name] = xml(self.package, name)
        return self.cache[name]

    def related(self, name, role):
        paths = [target(name, r.get("Target")) for r in self.read(relpath(name))
                 if r.get("Type", "").endswith("/"+role) and r.get("TargetMode") != "External"]
        if len(paths) != 1:
            raise ValueError("expected one existing "+role+" relationship")
        return paths[0]

    def slide_path(self, number):
        if not 1 <= number <= len(self.ids):
            raise ValueError("slide out of range")
        return target(MAIN, self.slides[self.ids[number-1].get(RID+"id")].get("Target"))

    def locate(self, args):
        page = self.slide_path(args.slide)
        part = self.related(page, "notesSlide") if args.notes else page
        if args.notes and self.related(part, "slide") != page:
            raise ValueError("invalid notes backlink")
        tree = self.read(part).find(P+"cSld/"+P+"spTree")
        if tree is None:
            raise ValueError("missing shape tree")
        if args.shape is not None:
            matches = [p.getparent().getparent() for p in tree.iter(P+"cNvPr")
                       if unsigned(p.get("id")) == args.shape]
        else:
            kinds = {"body"} if args.notes else {"title", "ctrTitle"}
            matches = [s for s in tree.findall(P+"sp")
                       if any(ph.get("type") in kinds for ph in s.findall(P+"nvSpPr/"+P+"nvPr/"+P+"ph"))]
        if len(matches) != 1:
            if args.title:
                raise ValueError(f"--title requires one title placeholder (found {len(matches)}). "
                                 f"Inspect with deck.py FILE --slide {args.slide} --objects top "
                                 "and use --shape ID for the intended text box.")
            raise ValueError("expected a unique target")
        obj = matches[0]
        if any(ET.QName(p).localname == "AlternateContent" for p in obj.iterancestors()):
            raise ValueError("compatibility branches require manual review")
        body = cell_body(obj, args.cell) if args.cell else obj.find(P+"txBody")
        if body is None:
            raise ValueError("expected editable text")
        return part, body, int(obj.find("./*/"+P+"cNvPr").get("id"))

    def add_link(self, part, url):
        path = relpath(part)
        rels = self.read(path)
        used = {r.get("Id") for r in rels}
        rid = next(f"rId{i}" for i in range(1, len(used)+2) if f"rId{i}" not in used)
        ET.SubElement(rels, REL+"Relationship", Id=rid, Type=LINK, TargetMode="External", Target=url)
        self.changes[path] = rels
        return rid


def cell_body(frame, spec):
    if not re.fullmatch(r"[1-9]\d*,[1-9]\d*", spec):
        raise ValueError("expected one-based row,column")
    row, col = map(int, spec.split(","))
    try:
        table, = frame.findall(A+"graphic/"+A+"graphicData/"+A+"tbl")
        cell = table.findall(A+"tr")[row-1].findall(A+"tc")[col-1]
    except (ValueError, IndexError):
        raise ValueError("expected a table and valid cell coordinates") from None
    if any(cell.get(k) in ("true", "1") for k in ("hMerge", "vMerge")):
        raise ValueError("select the top-left cell of a merged region")
    return cell.find(A+"txBody")


def runs(parts, path, body):
    links = None
    for i, para in enumerate(body.findall(A+"p"), 1):
        for run in para.findall(A+"r"):
            info = dict(paragraph=i, text=run.findtext(A+"t", ""))
            prop = run.find(A+"rPr")
            if prop is not None:
                if prop.get("sz"):
                    info["size"] = int(prop.get("sz"))/100
                for key, name in (("b", "bold"), ("i", "italic")):
                    if prop.get(key) is not None:
                        info[name] = prop.get(key) in ("1", "true")
                color = prop.find(A+"solidFill/"+A+"srgbClr")
                if color is not None:
                    info["color"] = color.get("val")
                link = prop.find(A+"hlinkClick")
                if link is not None and link.get(RID+"id"):
                    if links is None:
                        links = {r.get("Id"): r.get("Target") for r in parts.read(relpath(path))
                                 if r.get("Type") == LINK}
                    info["link"] = links.get(link.get(RID+"id"))
                for tag in ("latin", "ea"):
                    face = prop.find(A+tag)
                    if face is not None:
                        info[tag] = face.get("typeface")
            yield info


def select(body, args):
    """Match once in reading order. Keep the original run styles on each side."""
    spans, text = [], []
    pos = 0
    for para in body.findall(A+"p"):
        props = para.find(A+"pPr")
        level = int(props.get("lvl", "0")) if props is not None else 0
        if args.level is not None and level != args.level:
            continue
        for node in para:
            if node.tag == A+"r":
                value = node.findtext(A+"t", "")
                spans.append((node, pos, pos+len(value)))
            elif node.tag == A+"br":
                value = "\n"
            elif not isinstance(node.tag, str) or node.tag in (A+"pPr", A+"endParaRPr"):
                continue
            else:
                raise ValueError("select ordinary text without fields or embedded content")
            text.append(value)
            pos += len(value)
        text.append("\n")
        pos += 1
    if not spans:
        raise ValueError("no ordinary text at selected level")
    if args.text is None:
        return [run for run, _, _ in spans]
    joined = "".join(text)
    start = joined.find(args.text)
    if not args.text or start < 0 or start != joined.rfind(args.text) or "\n" in args.text:
        raise ValueError("text must be unique and within one line")
    stop = start+len(args.text)
    selected = []
    for run, a, b in spans:
        if b <= start or a >= stop or a == b:
            continue
        t = run.find(A+"t")
        lo, hi = max(0, start-a), min(b-a, stop-a)
        for side, value in ((run.addprevious, t.text[:lo]), (run.addnext, t.text[hi:])):
            if value:
                piece = deepcopy(run)
                piece.find(A+"t").text = value
                side(piece)
        t.text = t.text[lo:hi]
        selected.append(run)
    return selected


def replace(selected, old, new):
    if len(old) == len(new):
        for run in selected:
            t = run.find(A+"t")
            size = len(t.text)
            t.text, new = new[:size], new[size:]
        return
    # Unequal lengths have no unique mapping to different runs or hyperlinks.
    props = [r.find(A+"rPr") for r in selected]
    if len({ET.tostring(p, method="c14n") if p is not None else None for p in props}) > 1:
        raise ValueError("replacement would merge different formats or links")
    selected[0].find(A+"t").text = new
    for run in selected[1:]:
        run.getparent().remove(run)
    del selected[1:]


def set_color(props, color):
    # CT_TextCharacterProperties places the fill immediately after the line.
    rgb = props.find(A+"solidFill/"+A+"srgbClr")
    if rgb is None:
        for child in list(props.iterchildren(*(A+k for k in (
                "noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill")))):
            props.remove(child)
        fill = ET.Element(A+"solidFill")
        props.insert(1 if props.find(A+"ln") is not None else 0, fill)
        rgb = ET.SubElement(fill, A+"srgbClr")
    rgb.set("val", color.upper())


def change(parts, path, body, args):
    if args.replace is not None and (not args.text or any(c in args.replace for c in "\t\r\n")):
        raise ValueError("replacement needs --text and inline text")
    if args.color is not None and not re.fullmatch("[0-9A-Fa-f]{6}", args.color):
        raise ValueError("color must be RRGGBB")
    if args.size is not None and not 1 <= args.size <= 4000:
        raise ValueError("size must be 1 to 4000 pt")
    selected = select(body, args)
    if args.replace is not None:
        replace(selected, args.text, args.replace)
    if args.link is not None:
        url = urlsplit(args.link)
        if (not args.text or args.replace == "" or url.scheme not in ("https", "http") or not url.hostname
                or url.username is not None or re.search(r"[\s\x00-\x1f\\]", args.link)):
            raise ValueError("provide --text and an absolute HTTP(S) link")
        if any(r.find(A+"rPr/"+A+"hlinkClick") is not None for r in selected):
            raise ValueError("selected text already has a click action")
        rid = parts.add_link(path, args.link)
    if any(v is not None for v in (args.bold, args.italic, args.size, args.color, args.link)):
        for run in selected:
            props = run.find(A+"rPr")
            if props is None:
                props = ET.Element(A+"rPr")
                run.insert(0, props)
            for key, flag in (("b", args.bold), ("i", args.italic)):
                if flag is not None:
                    props.set(key, str(int(flag)))
            if args.size is not None:
                props.set("sz", str(round(args.size*100)))
            if args.link is not None:
                node = ET.Element(A+"hlinkClick", {RID+"id": rid})
                later = next(props.iterchildren(A+"hlinkMouseOver", A+"rtl", A+"extLst"), None)
                if later is None:
                    props.append(node)
                else:
                    later.addprevious(node)
            if args.color is not None:
                set_color(props, args.color)
    parts.changes[path] = parts.read(path)


def options(parser):
    parser.add_argument("--slide", type=int)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--shape", type=int, help="one object ID from deck.py, including a text-box heading")
    group.add_argument("--title", action="store_true", help="select the single title placeholder")
    group.add_argument("--notes", action="store_true")
    parser.add_argument("--cell", help="one-based row,column of a table shape")
    parser.add_argument("--level", type=int, choices=range(9), help="paragraph level, 0 for top-level")
    parser.add_argument("--text", help="limit the edit to one unique phrase")
    parser.add_argument("--replace")
    parser.add_argument("--bold", action=argparse.BooleanOptionalAction)
    parser.add_argument("--italic", action=argparse.BooleanOptionalAction)
    parser.add_argument("--size", type=float, help="points")
    parser.add_argument("--color", help="RRGGBB")
    parser.add_argument("--link", help="create a link on the selected text")


def jobs(args):
    if args.batch is None:
        return [args]
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    options(parser)
    if any(getattr(args, key) != value for key, value in vars(parser.parse_args([])).items()):
        raise ValueError("use either --batch or a single selection")
    rows = json.loads(args.batch.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list) or not rows or not all(
            isinstance(row, list) and all(isinstance(v, str) for v in row) for row in rows):
        raise ValueError("expected a nonempty JSON array of argument lists")
    return [parser.parse_args(row) for row in rows]


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("source", type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("-o", "--output", type=Path)
    action.add_argument("--verify", type=Path, help="check an existing result against the same edit arguments")
    parser.add_argument("--batch", type=Path, help="JSON array of argument lists, applied in order")
    options(parser)
    args = parser.parse_args()
    tasks = jobs(args)
    dest = args.output or args.verify
    targets = {}
    with ZipFile(args.source) as package:
        parts = Parts(package)
        if dest and args.source.suffix.lower() != dest.suffix.lower():
            if args.source.suffix.lower() != ".potx" or dest.suffix.lower() != ".pptx":
                raise ValueError("keep the file type or use a POTX template to create a PPTX")
            parts.changes[TYPES] = template_types(package)
        for index, job in enumerate(tasks, 1):
            if job.slide is None or (job.shape is None and not job.title and not job.notes):
                raise ValueError("provide --slide and one of --shape, --title, --notes")
            if job.cell is not None and (not job.cell or job.shape is None):
                raise ValueError("--cell requires a table shape")
            edits = any(v is not None for v in (job.bold, job.italic, job.size, job.color, job.replace, job.link))
            if edits != bool(dest) or not edits and (job.text is not None or job.level is not None or args.batch):
                raise ValueError("provide an edit with -o or --verify, or neither to inspect")
            try:
                path, body, sid = parts.locate(job)
                if edits:
                    targets[path] = (job.slide, "notes" if job.notes else "slide")
                    change(parts, path, body, job)
            except ValueError as exc:
                raise ValueError(f"edit {index}, slide {job.slide}: {exc}") from None
        if args.verify:
            from edit_check import verify
            if args.source.samefile(args.verify):
                raise ValueError("supply a separate file to verify")
            with ZipFile(args.verify) as saved:
                result = verify(parts, saved, targets)
            print(json.dumps(dict(edits=len(tasks), **result), ensure_ascii=False))
            if not result["verified"]:
                raise SystemExit(1)
            return
        if args.output:
            save(package, args.output, parts.changes)
        if args.batch:
            result = dict(edits=len(tasks), parts=list(parts.changes),
                          checked_slides=sorted({job.slide for job in tasks}))
        elif args.output:
            with ZipFile(args.output) as saved:
                parts = Parts(saved)
                path, body, sid = parts.locate(args)
                result = dict(slide=args.slide, shape=sid, runs=list(runs(parts, path, body)))
        else:
            result = dict(slide=args.slide, shape=sid, runs=list(runs(parts, path, body)))
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, KeyError, OSError, ValueError, ET.XMLSyntaxError) as exc:
        raise SystemExit(str(exc)) from None
