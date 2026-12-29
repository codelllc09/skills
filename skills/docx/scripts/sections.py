"""Inspect and edit sections, page numbers and running text in Word copies."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

from formatting import put, related, resolve_style
from native import Parts, RELS, element, paragraph, splice, words
from package_io import RID, TYPES, relpath, save, target, xml
from review import MAIN, SPACE, W, text

KINDS = {"header": "hdr", "footer": "ftr"}
VARIANTS = ("default", "first", "even")
BREAKS = ("nextPage", "oddPage", "evenPage", "continuous")
FORMATS = ("decimal", "lowerRoman", "upperRoman", "lowerLetter", "upperLetter", "decimalZero")
CID = RID+"id"
CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml."


def enabled(node):
    return node is not None and node.get(W+"val", "1") in {"true", "1", "on"}


def sections(doc):
    """The terminating paragraph owns the preceding section. Do not count historical copies."""
    body = doc.find(W+"body")
    if body is None or len(body.findall(W+"sectPr")) > 1:
        raise ValueError("expected one Word document body")
    end = body.find(W+"sectPr")
    if end is None:
        end = element(body, "sectPr")
    if end.getnext() is not None or next(body.iter(W+"sectPrChange"), None) is not None:
        raise ValueError("resolve changes to section boundaries first")
    items = body.findall(W+"p/"+W+"pPr/"+W+"sectPr")+[end]
    if items != list(body.iter(W+"sectPr")):
        raise ValueError("unsupported nested section break")
    for props in items:
        keys = [(r.tag, r.get(W+"type")) for r in props if r.tag in {W+k+"Reference" for k in KINDS}]
        if len(keys) != len(set(keys)) or any(kind not in VARIANTS for _, kind in keys):
            raise ValueError("ambiguous header/footer type")
    return items


def ref(section, kind, variant):
    return next((r for r in section.findall(W+kind+"Reference") if r.get(W+"type") == variant), None)


def effective(items, index, kind, variant):
    for origin in range(index, -1, -1):
        r = ref(items[origin], kind, variant)
        if r is not None:
            return origin, r
    return None, None


def story_path(parts, kind, r):
    links = [n for n in parts.rels if n.get("Id") == r.get(CID)]
    if (len(links) != 1 or links[0].get("Type") != RID[1:-1]+"/"+kind
            or links[0].get("TargetMode", "Internal") != "Internal"):
        raise ValueError("invalid "+kind+" relationship")
    return target(MAIN, links[0].get("Target", ""))


def story_uses(parts, items):
    """Count explicit references and implicit links, including dormant first/even variants."""
    paths = {}
    result = Counter()
    for section in items:
        for kind in KINDS:
            for r in section.findall(W+kind+"Reference"):
                paths[kind, r.get(W+"type")] = story_path(parts, kind, r)
        result.update(paths.values())
    return result


def settings(parts):
    if not any(n.get("Type", "").endswith("/settings") for n in parts.rels):
        return None, ET.Element(W+"settings", nsmap={"w": W[1:-1]})
    path = related(parts.package, "settings")
    root = xml(parts.package, path)
    if root.tag != W+"settings":
        raise ValueError("invalid settings")
    return path, root


def require_untracked(cfg):
    guard = cfg.find(W+"documentProtection")
    if enabled(cfg.find(W+"trackRevisions")) or (
            guard is not None and guard.get(W+"enforcement") not in {"0", "false", "off"}):
        raise ValueError("resolve tracking or document protection before changing layout")


def describe(parts, items, cfg):
    positions = {p: i for i, p in enumerate(parts.doc.iter(W+"p"), 1)}
    uses = story_uses(parts, items)
    for index, section in enumerate(items):
        first, even = enabled(section.find(W+"titlePg")), enabled(cfg.find(W+"evenAndOddHeaders"))
        stories = {}
        for kind in KINDS:
            for variant in VARIANTS:
                origin, r = effective(items, index, kind, variant)
                if r is None:
                    continue
                name = story_path(parts, kind, r)
                story = xml(parts.package, name)
                active = {"default": True, "first": first, "even": even}[variant]
                stories[kind+"."+variant] = dict(
                    part=name, from_section=origin+1, inherited=origin != index, active=active, uses=uses[name],
                    text=text(story), fields=[(f.get(W+"instr") or f.text or "").strip()
                                              for f in story.iter(W+"fldSimple", W+"instrText")])
        page = section.find(W+"pgNumType")
        size = section.find(W+"pgSz")
        typ = section.find(W+"type")
        yield dict(section=index+1, ends_at=positions.get(section.getparent().getparent()),
                   start_type=typ.get(W+"val") if typ is not None else "nextPage",
                   number=page.get(W+"fmt", "decimal") if page is not None else "decimal",
                   start=page.get(W+"start") if page is not None else None,
                   orientation=size.get(W+"orient", "portrait") if size is not None else None,
                   different_first=first, even_odd=even, stories=stories)


def split(parts, items, args):
    anchor = paragraph(parts.doc, args.paragraph)
    body = anchor.getparent()
    if anchor.find(W+"pPr/"+W+"sectPr") is not None or not any(
            n.tag in (W+"p", W+"tbl", W+"sdt") for n in anchor.itersiblings()):
        raise ValueError("choose a paragraph before more content, not an existing section boundary")
    if next(anchor.iter(W+"pPrChange", W+"ins", W+"del", W+"moveFrom", W+"moveTo"), None) is not None:
        raise ValueError("resolve paragraph revisions first")
    i = next(i for i, s in enumerate(items)
             if s.getparent() is body or body.index(s.getparent().getparent()) > body.index(anchor))
    following = items[i]
    ppr = put(anchor, "pPr")
    ppr.replace(put(ppr, "sectPr"), deepcopy(following))
    # The new section inherits the old running text, but must not repeat a page-number restart.
    for kind in KINDS:
        for node in following.findall(W+kind+"Reference"):
            following.remove(node)
    if following.find(W+"pgNumType") is not None:
        put(following, "pgNumType", start=None)
    put(following, "type", val=args.type)
    return dict(inserted_section=i+2, after=args.paragraph, start_type=args.type)


def configure(section, args):
    if all(getattr(args, k) is None for k in ("number", "start", "different_first", "type", "orientation", "paper")):
        raise ValueError("choose at least one section property")
    if args.number:
        put(section, "pgNumType", fmt=args.number, format=None)
    if args.start is not None:
        n = None if args.start == "continue" else int(args.start)
        if n is not None and not 0 <= n <= 32766:
            raise ValueError("choose a page number from 0 to 32766 or continue")
        put(section, "pgNumType", start=n)
    if args.different_first is not None:
        put(section, "titlePg", val=int(args.different_first))
    if args.type:
        put(section, "type", val=args.type)
    if args.orientation or args.paper:
        page = put(section, "pgSz")
        orientation = args.orientation or page.get(W+"orient", "portrait")
        if args.paper:
            w, h = {"a4": (11906, 16838), "letter": (12240, 15840)}[args.paper]
            page.attrib.pop(W+"code", None)
        else:
            w, h = sorted(int(page.get(W+k, "")) for k in ("w", "h"))
            if w <= 0:
                raise ValueError("missing page size, select --paper")
        if orientation == "landscape":
            w, h = h, w
        put(section, "pgSz", w=w, h=h, orient=orientation)
    return dict(section=args.section)


def field_runs(instruction, cached="", bold=False):
    """Build a native complex field for Word and other word processors."""
    runs = [ET.Element(W+"r") for _ in range(5)]
    if bold:
        for run in runs:
            element(element(run, "rPr"), "b")
    element(runs[0], "fldChar", fldCharType="begin", dirty="true")
    code = element(runs[1], "instrText")
    code.set(SPACE, "preserve")
    code.text = " "+instruction+" "
    element(runs[2], "fldChar", fldCharType="separate")
    element(runs[3], "t").text = cached
    element(runs[4], "fldChar", fldCharType="end")
    return runs


def core_control(parts, p, key, bold):
    """Bind to an existing core property. Never look up a local account or fallback author."""
    dc = "http://purl.org/dc/elements/1.1/"
    cp = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
    name = {"AUTHOR": "creator", "TITLE": "title"}[key]
    root = xml(parts.package, "docProps/core.xml")
    values = root.findall("{"+dc+"}"+name)
    if (root.tag != "{"+cp+"}coreProperties" or len(values) != 1 or not (values[0].text or "").strip()
            or any(c in values[0].text for c in "\t\r\n")):
        raise ValueError("expected a nonempty single-line "+key+" property in this document")
    control = element(p, "sdt")
    props = element(control, "sdtPr")
    element(props, "alias", val=key.title())
    # Word's reserved XML store for the package's core properties.
    element(props, "dataBinding", prefixMappings=f"xmlns:cp='{cp}' xmlns:dc='{dc}'",
            xpath=f"/cp:coreProperties[1]/dc:{name}[1]", storeItemID="{6C3C8BC8-F283-45AE-878A-BAB7291924A1}")
    element(props, "text")
    content = element(control, "sdtContent")
    words(content, values[0].text)
    if bold:
        put(put(content[0], "rPr"), "b")


def number_line(parts, p, args, section_index, section):
    """Build dynamic fields. Leave unknown pagination results empty until layout is available."""
    raw = args.text
    if any(c in raw for c in "\r\n") or not raw.strip():
        raise ValueError("provide one line, or choose --clear")
    chunks = re.split(r"(\{(?:PAGE|NUMPAGES|SECTION|SECTIONPAGES|TITLE|AUTHOR|FILENAME)\}|\t)", raw)
    if args.align:
        put(put(p, "pPr"), "jc", val=args.align)
    def run():
        r = element(p, "r")
        if args.bold:
            element(element(r, "rPr"), "b")
        return r
    for token in chunks:
        if not token:
            continue
        if token == "\t":
            element(run(), "tab")
        elif token in ("{TITLE}", "{AUTHOR}"):
            core_control(parts, p, token[1:-1], args.bold)
        elif token in ("{PAGE}", "{NUMPAGES}", "{SECTION}", "{SECTIONPAGES}", "{FILENAME}"):
            instruction = token[1:-1]
            value = ""
            if instruction == "SECTION":
                value = str(section_index+1)
            if instruction == "FILENAME":
                value = args.output.name
            if instruction == "PAGE":
                numbering = section.find(W+"pgNumType")
                if numbering is not None and numbering.get(W+"fmt", "decimal") == "decimal":
                    value = numbering.get(W+"start", "")
                elif numbering is None and not section_index:
                    value = "1"
            p.extend(field_runs(instruction, value, args.bold))
        else:
            if "{" in token or "}" in token:
                raise ValueError("unknown field in running text")
            t = element(run(), "t")
            t.set(SPACE, "preserve")
            t.text = token


def new_story(parts, kind, story, source=None):
    used = set(parts.package.namelist()) | set(parts.changes)
    path = next(f"word/{kind}{i}.xml" for i in range(1, len(used)+2)
                if f"word/{kind}{i}.xml" not in used and f"word/_rels/{kind}{i}.xml.rels" not in used)
    parts.create(path, CONTENT_TYPE+kind+"+xml", story)
    if source and relpath(source) in used:
        if Path(source).parent.as_posix() != "word":
            raise ValueError("cannot rebase linked header/footer content")
        parts.changes[relpath(path)] = parts.package.read(relpath(source))
    return parts.link(kind, path), path


def blank(kind):
    story = ET.Element(W+KINDS[kind], nsmap={"w": W[1:-1], "r": RID[1:-1]})
    element(story, "p")
    return story


def attach(section, kind, variant, rid):
    r = ET.Element(W+kind+"Reference", {W+"type": variant, CID: rid})
    section.insert(0, r)


def empty_story(root):
    return (len(root) == 1 and root[0].tag == W+"p" and not text(root) and
            all(n.tag == W+"pPr" or n.tag == W+"r" and all(c.tag in (W+"rPr", W+"t") for c in n)
                for n in root[0]))


def remove_watermarks(parts, items):
    """Only remove identifiable Word text watermarks, never ordinary WordArt or logos."""
    paths = {story_path(parts, "header", ref) for s in items for ref in s.findall(W+"headerReference")}
    parts.changes = {}
    v = "{urn:schemas-microsoft-com:vml}"
    count = 0
    for path in sorted(paths):
        header = xml(parts.package, path)
        for shape in list(header.iter(v+"shape")):
            if not re.fullmatch(r"PowerPlusWaterMarkObject\d*", shape.get("id", ""), re.I):
                continue
            picture = shape.getparent()
            if (header.tag != W+"hdr" or picture.tag != W+"pict" or shape.find(v+"textpath") is None
                    or next(shape.iterancestors(W+"ins", W+"del", W+"moveFrom", W+"moveTo"), None) is not None
                    or any(c.find(W+"sdtPr/"+W+"lock") is not None for c in shape.iterancestors(W+"sdt"))
                    or any(k.startswith(RID) for n in shape.iter() for k in n.attrib)):
                raise ValueError("unsupported or protected watermark")
            picture.remove(shape)
            if not len(picture):
                picture.getparent().remove(picture)
            parts.changes[path] = header
            count += 1
    if not count:
        raise ValueError("no recognized Word text watermark")
    return {"removed": count, "headers": sorted(parts.changes)}


def edit_story(parts, items, cfg, args):
    i, kind, variant = args.section-1, args.kind, args.variant
    section = items[i]
    if args.link and not i:
        raise ValueError("no previous section")
    if (args.replace or args.align or args.bold or args.style) and not args.text:
        raise ValueError("use --replace, --style, --align or --bold with --text")
    if args.text and ((variant == "first" and not enabled(section.find(W+"titlePg"))) or
                      (variant == "even" and not enabled(cfg.find(W+"evenAndOddHeaders")))):
        raise ValueError("enable a different first page or even/odd pages before writing this variant")
    origin, old = effective(items, i, kind, variant)
    path = story_path(parts, kind, old) if old is not None else None
    original = xml(parts.package, path) if path else blank(kind)
    if original.tag != W+KINDS[kind]:
        raise ValueError("unexpected story type")
    if args.text is not None and not args.replace and not empty_story(original):
        raise ValueError("existing running content, choose --replace to replace the whole variant")
    if args.detach and (old is None or story_uses(parts, items)[path] < 2):
        raise ValueError("choose a shared header or footer")
    if args.link and origin != i:
        raise ValueError("already linked to the previous section")
    # Pin the following section to its original effective story before breaking inheritance.
    if not args.follow and i+1 < len(items) and ref(items[i+1], kind, variant) is None:
        rid = old.get(CID) if old is not None else new_story(parts, kind, blank(kind))[0]
        attach(items[i+1], kind, variant, rid)
    if origin == i:
        section.remove(old)
    result = None
    if not args.link:
        story = blank(kind)
        if args.detach:
            if next(original.iter(W+"sdt", W+"bookmarkStart", W+"commentRangeStart", W+"ins", W+"del"), None) is not None:
                raise ValueError("cannot duplicate ranges, controls or revisions")
            story = original
        if args.text is not None:
            if args.style:
                styles = xml(parts.package, related(parts.package, "styles"))
                put(put(story[0], "pPr"), "pStyle", val=resolve_style(styles, args.style))
            number_line(parts, story[0], args, i, section)
        rid, result = new_story(parts, kind, story, path if args.detach else None)
        attach(section, kind, variant, rid)
    removed = set()
    if origin == i and not any(n.get(CID) == old.get(CID) for n in parts.doc.iter()):
        parts.rels.remove(next(n for n in parts.rels if n.get("Id") == old.get(CID)))
        parts.changes[RELS] = parts.rels
        if not any(target(MAIN, n.get("Target")) == path for n in parts.rels if n.get("TargetMode") != "External"):
            if relpath(path) in parts.package.namelist():
                raise ValueError("running part contains related content, edit its text in place on a copy")
            removed.add(path)
            for n in parts.types.findall("*"):
                if n.get("PartName") == "/"+path:
                    parts.types.remove(n)
            parts.changes[TYPES] = parts.types
    return dict(section=i+1, part=result, kind=kind, variant=variant, follow=args.follow), removed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("list", "split", "set", "even-odd", "story", "break", "body-number", "remove-watermarks"):
        cmd = sub.add_parser(action)
        cmd.add_argument("source", type=Path)
        if action != "list":
            cmd.add_argument("output", type=Path)
        if action in ("set", "story"):
            cmd.add_argument("section", type=int)
        if action in ("break", "split", "body-number"):
            cmd.add_argument("paragraph", type=int)
        if action == "break":
            cmd.add_argument("match")
            cmd.add_argument("--blank", action="store_true")
        if action == "even-odd":
            cmd.add_argument("state", choices=("on", "off"))
        if action in ("set", "split"):
            cmd.add_argument("--type", choices=BREAKS, default="nextPage" if action == "split" else None)
        if action == "set":
            cmd.add_argument("--number", choices=FORMATS)
            cmd.add_argument("--start", help="integer or continue")
            cmd.add_argument("--different-first", action=argparse.BooleanOptionalAction)
            cmd.add_argument("--paper", choices=("a4", "letter"))
            cmd.add_argument("--orientation", choices=("portrait", "landscape"))
        if action == "story":
            cmd.add_argument("kind", choices=KINDS)
            cmd.add_argument("--style", help="existing header/footer paragraph style")
            cmd.add_argument("--variant", choices=VARIANTS, default="default")
            cmd.add_argument("--follow", action="store_true", help="also affect subsequent sections linked to this one")
            cmd.add_argument("--replace", action="store_true", help="replace existing content of this variant")
            content = cmd.add_mutually_exclusive_group(required=True)
            for flag in ("link", "detach", "clear"):
                content.add_argument("--"+flag, action="store_true")
            content.add_argument("--text")
        if action in ("story", "body-number"):
            if action == "body-number":
                cmd.add_argument("--text", default="{PAGE}")
            cmd.add_argument("--align", choices=("left", "center", "right"))
            cmd.add_argument("--bold", action="store_true")
    args = parser.parse_args()
    with ZipFile(args.source) as z:
        parts = Parts(z)
        items = sections(parts.doc)
        key, cfg = settings(parts)
        if args.action == "list":
            for row in describe(parts, items, cfg):
                print(json.dumps(row, ensure_ascii=False))
            return
        if hasattr(args, "section") and not 1 <= args.section <= len(items):
            raise ValueError("section out of range")
        require_untracked(cfg)
        removed = set()
        if args.action == "split":
            result = split(parts, items, args)
        elif args.action == "set":
            result = configure(items[args.section-1], args)
        elif args.action == "even-odd":
            put(cfg, "evenAndOddHeaders", val=int(args.state == "on"))
            parts.changes = {}
            if key is None:
                key = "word/settings.xml"
                parts.create(key, CONTENT_TYPE+"settings+xml", cfg)
                parts.link("settings", key)
            else:
                parts.changes[key] = cfg
            result = {"even_odd": args.state == "on"}
        elif args.action == "story":
            result, removed = edit_story(parts, items, cfg, args)
        elif args.action == "remove-watermarks":
            result = remove_watermarks(parts, items)
        elif args.action == "break":
            paragraph(parts.doc, args.paragraph)
            def build(runs):
                for _ in range(2 if args.blank else 1):
                    run = ET.Element(W+"r")
                    element(run, "br", type="page")
                    runs.append(run)
                return runs
            splice(parts.doc, args, build)
            result = dict(after=args.match, breaks=2 if args.blank else 1)
        else:
            p = paragraph(parts.doc, args.paragraph)
            if any(e.tag != W+"pPr" for e in p) or "{PAGE}" not in args.text:
                raise ValueError("use an empty body paragraph and a {PAGE} field")
            i = sum(1 for q in p.itersiblings(preceding=True) if q.find(W+"pPr/"+W+"sectPr") is not None)
            number_line(parts, p, args, i, items[i])
            result = dict(paragraph=args.paragraph)
        save(z, args.output, parts.changes, keep=(set(z.namelist()) | set(parts.changes)) - removed)
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, BadZipFile, ET.XMLSyntaxError, OSError) as exc:
        raise SystemExit(str(exc)) from None
