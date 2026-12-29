"""Inspect and edit sections, page numbers and running text in Word copies."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

from formatting import put, related, resolve_style, rgb, units
from native import Parts, RELS, control_ids, element, insert_after_text, paragraph, placeholder_name, splice, text_slot, words
from package_io import RID, TYPES, relpath, save, target, xml
from review import MAIN, SPACE, W, text
from tables import following_section, page_width, table_width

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
        lines = section.find(W+"lnNumType")
        size = section.find(W+"pgSz")
        cols = section.find(W+"cols")
        count = 1
        if cols is not None:
            count = (len(cols.findall(W+"col")) if cols.get(W+"equalWidth") in ("0", "false", "off")
                     else int(cols.get(W+"num", "1")))
        typ = section.find(W+"type")
        yield dict(section=index+1, ends_at=positions.get(section.getparent().getparent()),
                   start_type=typ.get(W+"val") if typ is not None else "nextPage",
                   number=page.get(W+"fmt", "decimal") if page is not None else "decimal",
                   start=page.get(W+"start") if page is not None else None,
                   columns=count, line_numbers=lines.get(W+"restart", "newPage") if lines is not None else None,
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


def set_columns(section, count, gap_pt):
    if count is None or count < 1 or count == 1 and gap_pt is not None:
        raise ValueError("choose a positive column count and specify spacing only for multiple columns")
    cols = put(section, "cols")
    if any(n.tag != W+"col" for n in cols):
        raise ValueError("unsupported column markup")
    if count > 1:
        size, margins = section.find(W+"pgSz"), section.find(W+"pgMar")
        if size is None or margins is None:
            raise ValueError("expected explicit page size and margins")
        gap = units(gap_pt, 20, 1584) if gap_pt is not None else int(cols.get(W+"space", "720"))
        available = int(size.get(W+"w", "0")) - sum(int(margins.get(W+k, "0")) for k in ("left", "right", "gutter"))
        if gap < 0 or available-(count-1)*gap < 100*count:
            raise ValueError("insufficient width for the requested columns and gap")
    else:
        gap = None
    for col in list(cols):
        cols.remove(col)
    put(section, "cols", num=count, equalWidth=1, space=gap, sep=None)


def configure(section, args):
    if all(getattr(args, k) is None for k in ("number", "start", "different_first", "type", "orientation",
                                              "paper", "line_numbers", "columns", "gap_pt", "margins_mm")):
        raise ValueError("choose at least one section property")
    if args.number:
        put(section, "pgNumType", fmt=args.number, format=None)
    if args.line_numbers == "off":
        for node in section.findall(W+"lnNumType"):
            section.remove(node)
    elif args.line_numbers:
        # Preserve the existing interval, starting offset and distance when only restart changes.
        numbering = put(section, "lnNumType", restart=args.line_numbers)
        if W+"countBy" not in numbering.attrib:
            numbering.set(W+"countBy", "1")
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
    if args.margins_mm:
        from decimal import Decimal, InvalidOperation
        try:
            margins = [Decimal(v) for v in args.margins_mm]
            if any(not v.is_finite() or not 0 <= v <= 558 for v in margins):
                raise ValueError("invalid margin")
            top, right, bottom, left = (round(v*14400/254) for v in margins)
        except InvalidOperation:
            raise ValueError("expected four page margins in millimeters") from None
        size = section.find(W+"pgSz")
        margin = put(section, "pgMar", top=top, right=right, bottom=bottom, left=left)
        for key, value in (("header", min(top, 720)), ("footer", min(bottom, 720)), ("gutter", 0)):
            if W+key not in margin.attrib:
                margin.set(W+key, str(value))
        if (size is None or int(size.get(W+"h", 0)) <= top+bottom
                or int(size.get(W+"w", 0)) <= left+right+int(margin.get(W+"gutter"))):
            raise ValueError("choose a paper size and margins leaving a positive text area")
    if args.columns is not None or args.gap_pt is not None:
        set_columns(section, args.columns, args.gap_pt)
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


def number_line(parts, p, args, section_index, section, raw=None):
    """Build dynamic fields. Leave unknown pagination results empty until layout is available."""
    if raw is None:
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


def zones(parts, p, args, index, section):
    """Relative Word alignment tabs plus measured tab stops for readers that treat them as plain tabs."""
    width = page_width(section)
    prompt = args.blank_three
    labels = args.zones if prompt is None else [prompt]*3
    if (width < 720 or args.align or not any(s.strip() for s in labels) or
            any(c in s for s in labels for c in "\t\r\n")):
        raise ValueError("use left, centre and right text without tabs, line breaks or --align")
    props = put(p, "pPr")
    put(props, "jc", val="left")
    put(props, "ind", left=0, right=0, firstLine=0)
    tabs = put(props, "tabs")
    element(tabs, "tab", val="center", pos=width//2)
    element(tabs, "tab", val="right", pos=width)
    if prompt is not None:
        name = placeholder_name(parts, prompt)
        ids = control_ids(parts)
    for pos, label in zip(("left", "center", "right"), labels):
        if pos != "left":
            element(element(p, "r"), "ptab", alignment=pos, relativeTo="margin", leader="none")
        if prompt is not None:
            run = text_slot(p, next(ids), label, name)
            if args.bold:
                put(put(run, "rPr"), "b")
        elif label:
            number_line(parts, p, args, index, section, label)


def rule(parts, args):
    """Insert Word's horizontal rule after a unique match, with an explicit fallback width."""
    anchor = paragraph(parts.doc, args.paragraph)
    width = table_width(following_section(anchor), None)
    if width < 720:
        raise ValueError("insufficient width for a horizontal rule")
    thickness = units(args.thickness_pt, 20, 12, positive=True)
    color = rgb(args.color)
    v, o = "urn:schemas-microsoft-com:vml", "urn:schemas-microsoft-com:office:office"
    p = ET.Element(W+"p")
    put(put(p, "pPr"), "jc", val="center")
    pict = element(element(p, "r"), "pict")
    used = {e.get("id") for e in parts.doc.iter() if e.get("id")}
    key = next(f"_x0000_i{n}" for n in range(1025, len(used)+1026) if f"_x0000_i{n}" not in used)
    rect = ET.SubElement(pict, "{"+v+"}rect", nsmap={"v": v, "o": o}, id=key, stroked="f",
                         style=f"width:{width/20:g}pt;height:{thickness/20:g}pt", fillcolor="#"+color)
    rect.set("{"+o+"}hr", "t")
    rect.set("{"+o+"}hralign", "center")
    return insert_after_text(parts.doc, args, p)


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


VML = "{urn:schemas-microsoft-com:vml}"


def watermark_shapes(header):
    for n in header.iter(VML+"shape"):
        if (re.fullmatch(r"(?:PowerPlusWaterMarkObject|DocxSkillWatermark|TextWatermark)[_\d-]*",
                         n.get("id", ""), re.I) and n.find(VML+"textpath") is not None):
            yield n


def add_watermark(parts, items, cfg, label):
    """Apply to the document's running header variants without detaching shared headers."""
    if not label.strip() or len(label) > 100 or any(c in label for c in "\r\n\t"):
        raise ValueError("use a short single-line watermark")
    kinds = {"default"}
    if enabled(cfg.find(W+"evenAndOddHeaders")):
        kinds.add("even")
    if any(enabled(s.find(W+"titlePg")) for s in items):
        kinds.add("first")
    headers = {}
    for variant in sorted(kinds):
        for i, section in enumerate(items):
            if variant == "first" and not enabled(section.find(W+"titlePg")):
                continue
            _, reference = effective(items, i, "header", variant)
            if reference is None:
                story = blank("header")
                rid, name = new_story(parts, "header", story)
                attach(section, "header", variant, rid)
                headers[name] = story
            else:
                name = story_path(parts, "header", reference)
                if name not in headers:
                    headers[name] = xml(parts.package, name)
    for i, (name, root) in enumerate(headers.items(), 1):
        if any(s.find(VML+"textpath").get("string") == label for s in watermark_shapes(root)):
            raise ValueError("duplicate watermark")
        p = next(iter(root.findall(W+"p")), None)
        if p is None:
            p = element(root, "p")
        picture = element(element(p, "r"), "pict")
        used = {s.get("id") for s in root.iter(VML+"shape")}
        while "TextWatermark"+str(i) in used:
            i += len(headers)
        shape = ET.SubElement(picture, VML+"shape", nsmap={"v": VML[1:-1]},
                              id="TextWatermark"+str(i), fillcolor="#D8D8D8", stroked="f",
                              coordsize="21600,21600", path="m0,10800l21600,10800e",
                              style="position:absolute;width:310pt;height:68pt;rotation:315;z-index:-251654144;"
                                    "mso-position-horizontal:center;mso-position-horizontal-relative:margin;"
                                    "mso-position-vertical:center;mso-position-vertical-relative:margin")
        ET.SubElement(shape, VML+"path", textpathok="t")
        ET.SubElement(shape, VML+"textpath", on="t", fitshape="t", style="font-family:Arial", string=label)
        parts.changes[name] = root
    return {"added": len(headers), "headers": sorted(headers)}


def remove_watermarks(parts, items, label=None, *, inspect=False):
    """Only remove identifiable Word text watermarks, never ordinary WordArt or logos."""
    paths = {story_path(parts, "header", ref) for s in items for ref in s.findall(W+"headerReference")}
    parts.changes = {}
    v = "{urn:schemas-microsoft-com:vml}"
    found = []
    for path in sorted(paths):
        header = xml(parts.package, path)
        for shape in list(watermark_shapes(header)):
            value = shape.find(v+"textpath").get("string")
            if label is not None and value != label:
                continue
            found.append({"part": path, "id": shape.get("id"), "text": value})
            if inspect:
                continue
            picture = shape.getparent()
            if (header.tag != W+"hdr" or picture.tag != W+"pict" or shape.find(v+"textpath") is None
                    or next(shape.iter(v+"textbox", W+"txbxContent", W+"t", v+"imagedata"), None) is not None
                    or next(shape.iterancestors(W+"ins", W+"del", W+"moveFrom", W+"moveTo"), None) is not None
                    or any(c.find(W+"sdtPr/"+W+"lock") is not None for c in shape.iterancestors(W+"sdt"))
                    or any(k.startswith(RID) for n in shape.iter() for k in n.attrib)):
                raise ValueError("unsupported or protected watermark")
            picture.remove(shape)
            if not len(picture):
                run = picture.getparent()
                run.remove(picture)
                if run.tag == W+"r" and not len(run):
                    run.getparent().remove(run)
            parts.changes[path] = header
    if inspect:
        return found
    if not found:
        raise ValueError("no recognized Word text watermark")
    return {"removed": len(found), "headers": sorted(parts.changes)}


def edit_story(parts, items, cfg, args):
    i, kind, variant = args.section-1, args.kind, args.variant
    section = items[i]
    if args.link and not i:
        raise ValueError("no previous section")
    writing = args.text is not None or args.zones is not None or args.blank_three is not None
    if (args.replace or args.align or args.bold or args.style) and not writing:
        raise ValueError("use --replace, --style, --align or --bold with running content")
    if writing and ((variant == "first" and not enabled(section.find(W+"titlePg"))) or
                      (variant == "even" and not enabled(cfg.find(W+"evenAndOddHeaders")))):
        raise ValueError("enable a different first page or even/odd pages before writing this variant")
    origin, old = effective(items, i, kind, variant)
    path = story_path(parts, kind, old) if old is not None else None
    original = xml(parts.package, path) if path else blank(kind)
    if original.tag != W+KINDS[kind]:
        raise ValueError("unexpected story type")
    if writing and not args.replace and not empty_story(original):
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
        if writing:
            if section.find(W+"lnNumType") is not None:
                put(put(story[0], "pPr"), "suppressLineNumbers", val=1)
            if args.style:
                styles = xml(parts.package, related(parts.package, "styles"))
                put(put(story[0], "pPr"), "pStyle", val=resolve_style(styles, args.style))
            if args.text is not None:
                number_line(parts, story[0], args, i, section)
            else:
                zones(parts, story[0], args, i, section)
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
    for action in ("list", "split", "set", "even-odd", "story", "break", "rule", "body-number",
                   "watermarks", "add-watermark", "remove-watermarks", "restrict"):
        cmd = sub.add_parser(action)
        cmd.add_argument("source", type=Path)
        if action not in ("list", "watermarks"):
            cmd.add_argument("output", type=Path)
        if action == "restrict":
            cmd.add_argument("mode", choices=("readOnly", "comments", "trackedChanges", "forms", "off"))
        if action in ("add-watermark", "remove-watermarks"):
            cmd.add_argument("--text", required=action == "add-watermark")
        if action in ("set", "story"):
            cmd.add_argument("section", type=int)
        if action in ("break", "split", "rule", "body-number"):
            cmd.add_argument("paragraph", type=int)
        if action == "rule":
            cmd.add_argument("match")
            cmd.add_argument("--color", default="808080", help="six hexadecimal digits")
            cmd.add_argument("--thickness-pt", default="1.5")
        if action == "break":
            cmd.add_argument("match")
            cmd.add_argument("--blank", action="store_true")
        if action == "even-odd":
            cmd.add_argument("state", choices=("on", "off"))
        if action in ("set", "split"):
            cmd.add_argument("--type", choices=BREAKS, default="nextPage" if action == "split" else None)
        if action == "set":
            cmd.add_argument("--margins-mm", nargs=4, metavar=("TOP", "RIGHT", "BOTTOM", "LEFT"))
            cmd.add_argument("--number", choices=FORMATS)
            cmd.add_argument("--line-numbers", choices=("continuous", "newPage", "newSection", "off"))
            cmd.add_argument("--columns", type=int, help="replace this section's column layout with equal columns")
            cmd.add_argument("--gap-pt", help="column gap in points with --columns")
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
            content.add_argument("--zones", nargs=3, metavar=("LEFT", "CENTER", "RIGHT"))
            content.add_argument("--blank-three", metavar="PROMPT", help="three editable placeholders")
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
        if args.action == "watermarks":
            for row in remove_watermarks(parts, items, inspect=True):
                print(json.dumps(row, ensure_ascii=False))
            return
        if args.action == "restrict":
            guards = cfg.findall(W+"documentProtection")
            if (len(guards) > 1 or cfg.find(W+"writeProtection") is not None
                    or any(set(g.attrib)-{W+"edit", W+"enforcement"} or len(g) for g in guards)):
                raise ValueError("only plain, password-free editing preferences can be changed")
            parts.changes = {}
            if args.mode == "off":
                if not guards:
                    raise ValueError("no editing preference set")
                cfg.remove(guards[0])
            else:
                put(cfg, "documentProtection", edit=args.mode, enforcement=1)
            if key is None:
                key = "word/settings.xml"
                parts.create(key, CONTENT_TYPE+"settings+xml", cfg)
                parts.link("settings", key)
            else:
                parts.changes[key] = cfg
            save(z, args.output, parts.changes)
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
            result = remove_watermarks(parts, items, args.text)
        elif args.action == "add-watermark":
            result = add_watermark(parts, items, cfg, args.text)
        elif args.action == "rule":
            result = rule(parts, args)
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
