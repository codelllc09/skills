"""Format a submission copy with Pandoc citeproc. Never round-trip the manuscript through Pandoc."""
from copy import deepcopy
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from lxml import etree as ET

from format_checks import fields
from formatting import put
from native import element
from package_io import parse, xml
from review import MAIN, SPACE, W, stories
from sections import field_runs
from source_list import citation, to_csl


def inventory(parts, records):
    tags, count, bibs = [], 0, 0
    outside = set()
    for name in stories(parts.package, ("footnotes", "endnotes", "header", "footer", "comments")):
        body = name == MAIN
        for item in fields(parts.doc if body else xml(parts.package, name)):
            if item.kind not in {"CITATION", "BIBLIOGRAPHY"}:
                continue
            if not body or next(item.start.iterancestors(W+"txbxContent"), None) is not None:
                outside.add(name if not body else name+" (text box)")
            if item.kind == "CITATION":
                tags.extend(citation(item.code, strict=False)[0])
                count += 1
            else:
                bibs += 1
    used = set(tags)
    result = dict(sources=len(records), citations=count, bibliographies=bibs, order=list(dict.fromkeys(tags)),
                  missing=sorted(used-records.keys()), unused=sorted(records.keys()-used))
    if outside:
        result["outside_body"] = sorted(outside)
    return result


def run_citeproc(rows, groups, style, include_unused):
    """The inputs are just citation identifiers, local metadata and an optional independent style."""
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        def run(args, data=b""):
            result = subprocess.run(["pandoc", "--sandbox", "--fail-if-warnings", "--data-dir="+tmp, *args],
                                    input=data, cwd=tmp, capture_output=True, timeout=45)
            if result.returncode or result.stderr.strip():
                raise ValueError("citation formatting failed: "+result.stderr.decode("utf-8", "replace").strip()[:300])
            return json.loads(result.stdout)

        ast = run(["-f", "markdown", "-t", "json"], b"---\nnocite: |\n  @*\n---\n" if include_unused else b"")
        for tags, page in groups:
            suffix = [{"t": "Str", "c": ", p. "+page}] if page else []
            cites = [dict(citationId=tag, citationPrefix=[], citationSuffix=suffix,
                          citationMode={"t": "NormalCitation"}, citationNoteNum=0, citationHash=0) for tag in tags]
            ast["blocks"].append({"t": "Para", "c": [{"t": "Cite", "c": [cites, []]}]})
        (folder/"data.json").write_text(json.dumps(rows), encoding="utf-8")
        flags = ["-f", "json", "-t", "json", "--citeproc", "--bibliography=data.json"]
        if style is not None:
            data = style.read_bytes()
            root = parse(data)
            csl = "{http://purl.org/net/xbiblio/csl}"
            if (root.tag != csl+"style" or root.get("class") != "in-text" or
                    any(root.find(csl+k) is None for k in ("citation", "bibliography")) or
                    any(n.get("rel") == "independent-parent" for n in root.iter(csl+"link"))):
                raise ValueError("choose a local independent in-text CSL style with a bibliography")
            (folder/"local.csl").write_bytes(data)
            flags.append("--csl=local.csl")
        blocks = run(flags, json.dumps(ast).encode())["blocks"]
        # The reference label or publication year may equal a missing page number.
        without_pages = None
        if any(page for _, page in groups):
            for block in ast["blocks"]:
                for cite in block["c"][0]["c"][0]:
                    cite["citationSuffix"] = []
            without_pages = run(flags, json.dumps(ast).encode())["blocks"]
    if len(blocks) != len(groups)+1 or blocks[-1]["t"] != "Div" or blocks[-1]["c"][0][0] != "refs":
        raise ValueError("unexpected citation layout")
    clusters, entries = [], {}
    for index, (block, (tags, page)) in enumerate(zip(blocks[:-1], groups)):
        if (block["t"] != "Para" or len(block["c"]) != 1 or block["c"][0]["t"] != "Cite" or
                [x["citationId"] for x in block["c"][0]["c"][0]] != tags):
            raise ValueError("unexpected inline citation")
        content = block["c"][0]["c"][1]
        if page:
            label = "".join(t for t, _ in fragments(content)).replace("–", "-")
            other = without_pages[index]
            if other["t"] != "Para" or len(other["c"]) != 1 or other["c"][0]["t"] != "Cite":
                raise ValueError("cannot verify page locator")
            baseline = "".join(t for t, _ in fragments(other["c"][0]["c"][1])).replace("–", "-")
            pattern = re.compile(r"(?<!\d)"+re.escape(page.replace("–", "-"))+r"(?!\d)")
            if len(pattern.findall(label)) <= len(pattern.findall(baseline)):
                raise ValueError("selected citation style suppressed or changed a requested page locator")
        clusters.append(content)
    for block in blocks[-1]["c"][1]:
        if block["t"] != "Div" or len(block["c"][1]) != 1 or block["c"][1][0]["t"] != "Para":
            raise ValueError("expected one paragraph per reference")
        key = block["c"][0][0].removeprefix("ref-")
        if key in entries:
            raise ValueError("duplicate formatted reference")
        entries[key] = block["c"][1][0]["c"]
    if set(entries) != {r["id"] for r in rows}:
        raise ValueError("formatted bibliography and cited sources disagree")
    return clusters, entries, "hanging-indent" in blocks[-1]["c"][0][1]


def fragments(nodes, effects=()):
    styles = {"Emph": "i", "Strong": "b", "SmallCaps": "smallCaps", "Underline": "u",
              "Superscript": "superscript", "Subscript": "subscript", "Strikeout": "strike"}
    for node in nodes:
        kind, data = node["t"], node.get("c")
        if kind == "Str":
            yield data, effects
        elif kind in ("Space", "SoftBreak"):
            yield " ", effects
        elif kind in ("Span", "Link"):
            yield from fragments(data[1], effects)
        elif kind in styles:
            yield from fragments(data, (*effects, styles[kind]))
        else:
            raise ValueError("unsupported citation content: "+kind)


def runs(nodes, base=None):
    pieces = []
    for string, effects in fragments(nodes):
        if pieces and pieces[-1][1] == effects:
            pieces[-1][0].append(string)
        else:
            pieces.append(([string], effects))
    if not any("".join(chars).strip() for chars, _ in pieces):
        raise ValueError("empty formatted citation or reference")
    pieces[0][0][0] = pieces[0][0][0].lstrip()
    pieces[-1][0][-1] = pieces[-1][0][-1].rstrip()
    for chars, effects in pieces:
        if not any(chars):
            continue
        run = ET.Element(W+"r")
        if base is not None:
            run.append(deepcopy(base))
        for effect in effects:
            if effect in ("subscript", "superscript"):
                put(put(run, "rPr"), "vertAlign", val=effect)
            else:
                put(put(run, "rPr"), effect, val="single" if effect == "u" else 1)
        t = element(run, "t")
        t.set(SPACE, "preserve")
        t.text = "".join(chars)
        yield run


def bounds(item):
    if item.depth or item.start.get(W+"fldLock", "0") not in ("0", "false", "off"):
        raise ValueError("cannot update a nested or locked field")
    if item.start.tag == W+"fldSimple":
        return item.start, item.start
    a, b = item.start.getparent(), item.end.getparent()
    if any(r.tag != W+"r" or [n for n in r if n.tag != W+"rPr"] != [mark]
           for r, mark in ((a, item.start), (b, item.end))):
        raise ValueError("field boundary shares a run with other content")
    return a, b


def check_runs(nodes):
    safe = {W+n for n in ("r", "rPr", "fldChar", "instrText", "t", "tab", "br")}
    for n in nodes:
        if n.tag != W+"r" or any(child.tag not in safe for child in n) or next(n.iter(W+"rPrChange"), None) is not None:
            raise ValueError("field contains a range, object, revision or unsupported markup")


def surround(item, paragraphs, base=None):
    """Retain the instruction across one or more paragraphs, with the new result between its markers."""
    before, code, sep, _, after = field_runs(item.code)
    before[0].set(W+"dirty", "false")
    if base is not None:
        for marker in (before, code, sep, after):
            marker.insert(0, deepcopy(base))
    first = paragraphs[0]
    at = int(first.find(W+"pPr") is not None)
    first[at:at] = [before, code, sep]
    paragraphs[-1].append(after)


def replace_citation(item, nodes, live):
    start, end = bounds(item)
    p = start.getparent()
    if p.tag != W+"p" or p.getparent().tag != W+"body" or end.getparent() is not p:
        raise ValueError("expected an inline citation in an ordinary body paragraph")
    a, b = p.index(start), p.index(end)+1
    span = list(start) if start is end else p[a:b]
    check_runs(span)
    # The cached text may be superscript or italic solely because of the previous CSL style.
    base = start.find(W+"rPr")
    content = ET.Element(W+"p")
    content.extend(runs(nodes, base))
    if live:
        surround(item, [content], base)
    p[a:b] = list(content)


def unwrap(node, kind, live):
    """Only unwrap the native bibliography controls, retaining the surrounding heading."""
    if node.tag == W+"body":
        return node
    parent = node.getparent()
    props = parent.find(W+"sdtPr") if parent is not None else None
    if (node.tag != W+"sdtContent" or parent.tag != W+"sdt" or props is None or
            any(n.tag not in {W+"id", W+"rPr", W+kind} for n in props) or props.find(W+kind) is None or
            any(n.tag not in {W+"sdtPr", W+"sdtContent", W+"sdtEndPr"} for n in parent)):
        raise ValueError("unexpected or protected bibliography control")
    if kind == "docPartObj":
        gallery = props.find(W+"docPartObj/"+W+"docPartGallery")
        if gallery is None or gallery.get(W+"val") != "Bibliographies":
            raise ValueError("unexpected bibliography gallery")
    outer = parent.getparent()
    if not live:
        pos = outer.index(parent)
        outer[pos:pos+1] = list(node)
    return outer


def replace_bibliography(item, entries, hanging, live):
    if not re.fullmatch(r'BIBLIOGRAPHY(?:\s+\\l\s+\d+)?', item.code, re.I):
        raise ValueError("custom bibliography switches require desktop review")
    start, end = bounds(item)
    first, last = start.getparent(), end.getparent()
    parent = first.getparent()
    if (first.tag != W+"p" or last.tag != W+"p" or last.getparent() is not parent or
            any(n.tag != W+"pPr" for n in start.itersiblings(preceding=True)) or end.getnext() is not None):
        raise ValueError("bibliography requires its own paragraphs")
    old = parent[parent.index(first):parent.index(last)+1]
    for p in old:
        if p.tag != W+"p" or next(p.iter(W+"sectPr", W+"pPrChange"), None) is not None:
            raise ValueError("verify multi-object bibliography in desktop Word")
        check_runs(n for n in p if n.tag != W+"pPr" and n is not start and n is not end)
    if start is end:
        check_runs(start)
    outer = unwrap(parent, "bibliography", live)
    outer = unwrap(outer, "docPartObj", live)
    if outer.tag != W+"body":
        raise ValueError("choose a body bibliography")
    paragraphs = []
    saved = [p.find(W+"pPr") for p in old]
    if len(set(ET.tostring(pr, method="c14n", exclusive=True) if pr is not None else None for pr in saved)) > 1:
        raise ValueError("multiple bibliography paragraph formats require review")
    for entry in entries.values():
        p = ET.Element(W+"p")
        if saved[0] is not None:
            p.append(deepcopy(saved[0]))
        if entry and entry[0]["t"] == "Span" and "csl-left-margin" in entry[0]["c"][0][1]:
            props = put(p, "pPr")
            if props.find(W+"ind") is None:
                put(props, "ind", left=600, hanging=600)
            if props.find(W+"tabs") is None:
                element(put(props, "tabs"), "tab", val="left", pos=props.find(W+"ind").get(W+"left", "600"))
            p.extend(runs(entry[:1]))
            element(element(p, "r"), "tab")
            entry = entry[1:]
        elif hanging and p.find(W+"pPr/"+W+"ind") is None:
            put(put(p, "pPr"), "ind", left=360, hanging=360)
        p.extend(runs(entry))
        paragraphs.append(p)
    if live:
        surround(item, paragraphs)
    else:
        parent = outer
    parent[parent.index(first):parent.index(last)+1] = paragraphs


def format_references(parts, records, args):
    info = inventory(parts, records)
    if info.get("outside_body"):
        raise ValueError("references outside the body require separate review: "+", ".join(info["outside_body"]))
    if info["missing"] or not (info["citations"] or args.all_sources) or info["bibliographies"] != 1:
        raise ValueError("expected resolved citations and one bibliography; run check first")
    items = list(fields(parts.doc))
    if any(f.kind in {"ADDIN", "PRIVATE"} for f in items):
        raise ValueError("preserve external reference manager fields")
    bib, = [f for f in items if f.kind == "BIBLIOGRAPHY"]
    cites = [f for f in items if f.kind == "CITATION"]
    groups = [citation(f.code) for f in cites]
    style = Path(__file__).with_name("numeric.csl") if args.numeric else args.csl
    tags = list(records) if args.all_sources else info["order"]
    rows = [to_csl(tag, records[tag]) for tag in tags]
    clusters, entries, hanging = run_citeproc(rows, groups, style, args.all_sources)
    live = args.action == "render"
    for f, cluster in zip(cites, clusters):
        replace_citation(f, cluster, live)
    replace_bibliography(bib, entries, hanging, live)
    expected = [f.code for f in items if live or f.kind not in {"CITATION", "BIBLIOGRAPHY"}]
    if [f.code for f in fields(parts.doc)] != expected:
        raise ValueError("unexpected changes to field instructions")
    return dict(citations=len(cites), order=list(entries), unused=info["unused"], static=not live,
                word_may_reformat=live)
