"""Edit ordinary external hyperlinks in Word's main story. Never fetch link targets."""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

from formatting import field_paragraphs, put
from native import Parts, RELS, splice
from package_io import RID, save
from review import W, slice_run, text

WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
PIC = "{http://schemas.openxmlformats.org/drawingml/2006/picture}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def verify_url(url):
    if any(c.isspace() or not c.isprintable() or c == "\\" for c in url):
        raise ValueError("escape spaces and control characters in URLs")
    parsed = urlsplit(url)
    if parsed.scheme in ("https", "http") and parsed.hostname and parsed.username is None:
        if parsed.port is None or parsed.port > 0:
            return
    if (parsed.scheme == "mailto" and not parsed.netloc and not parsed.query and not parsed.fragment
            and re.fullmatch(r"[^/@%]+@[^/@%]+", parsed.path)):
        return
    raise ValueError("expected an HTTP(S) URL or mailto:address")


def label(value):
    if not value.strip() or any(c in value for c in "\r\n\t"):
        raise ValueError("expected a nonempty inline label")
    return value


def add(parts, args):
    verify_url(args.url)
    rid = parts.link("hyperlink", args.url, external=True)
    if args.action == "image":
        pictures = [p for p in parts.doc.iter(WP+"inline") if p.find(".//"+PIC+"pic") is not None]
        if not 1 <= args.index <= len(pictures):
            raise ValueError("inline picture index out of range")
        pic = pictures[args.index-1]
        props = pic.find(WP+"docPr")
        if (props is None or next(pic.iter(A+"hlinkClick"), None) is not None
                or next(pic.iterancestors(W+"hyperlink", W+"sdt", W+"ins", W+"del", W+"fldSimple",
                                         W+"moveFrom", W+"moveTo", W+"txbxContent"), None) is not None
                or next(pic.iterancestors(W+"p"), None) in field_paragraphs(parts.doc)):
            raise ValueError("expected a standalone, unlinked picture")
        props.insert(0, ET.Element(A+"hlinkClick", {RID+"id": rid}))
    else:
        def build(runs):
            link = ET.Element(W+"hyperlink", {RID+"id": rid, W+"history": "1"})
            if args.after and args.label is None:
                raise ValueError("--after needs a new --label")
            if args.space and not args.after:
                raise ValueError("--space needs --after")
            selected = [slice_run(runs[0], label(args.label))] if args.label is not None else runs
            for run in selected:
                props = put(run, "rPr")
                put(props, "rStyle", val="Hyperlink")
                put(props, "color", val="0563C1", themeColor="hyperlink", themeTint=None, themeShade=None)
                put(props, "u", val="single", color=None, themeColor=None, themeTint=None, themeShade=None)
                link.append(run)
            if args.space:
                runs.append(slice_run(runs[-1], " "))
            return [*runs, link] if args.after else [link]
        splice(parts.doc, args, build)
    return {"link": rid}


def existing(parts):
    external = {r.get("Id"): r for r in parts.rels if r.get("TargetMode") == "External"
                and r.get("Type") == RID[1:-1]+"/hyperlink"}
    blocked = set(field_paragraphs(parts.doc))
    for node in parts.doc.iter(W+"hyperlink"):
        rid = node.get(RID+"id")
        if rid not in external:
            continue
        p = node.getparent()
        editable = (p.tag == W+"p" and p not in blocked and len(node) > 0
                    and next(p.iterancestors(W+"sdt", W+"ins", W+"del", W+"moveFrom", W+"moveTo",
                                             W+"fldSimple", W+"txbxContent"), None) is None
                    and all(r.tag == W+"r" and len(r.findall(W+"t")) == 1
                            and r.find(W+"rPr/"+W+"rPrChange") is None
                            and all(e.tag in {W+"rPr", W+"t"} for e in r) for r in node))
        yield node, external[rid], editable


def edit(parts, args, items):
    if args.index is not None:
        if not 1 <= args.index <= len(items):
            raise ValueError("external text link index out of range")
        items = [items[args.index-1]]
        if text(items[0][0]) != args.expect:
            raise ValueError("link label no longer matches --expect")
    if not items or not all(ok for _, _, ok in items):
        raise ValueError("no matching links or protected link content")
    if args.action == "label":
        node = items[0][0]
        node[:] = [slice_run(node[0], label(args.label))]
    else:
        discarded = set()
        for node, rel, _ in items:
            discarded.add(rel)
            for run in list(node):
                style = run.find(W+"rPr/"+W+"rStyle")
                if style is not None and style.get(W+"val") in {"Hyperlink", "FollowedHyperlink"}:
                    props = style.getparent()
                    props.remove(style)
                    color, line = props.find(W+"color"), props.find(W+"u")
                    if color is not None and color.get(W+"themeColor") in ("hyperlink", "followedHyperlink"):
                        props.remove(color)
                        if line is not None and line.get(W+"val") == "single":
                            props.remove(line)
                    if not len(props):
                        run.remove(props)
                node.addprevious(run)
            node.getparent().remove(node)
        retained = {n.get(RID+"id") for n in parts.doc.iter()}
        for rel in discarded:
            if rel.get("Id") not in retained:
                parts.rels.remove(rel)
                parts.changes[RELS] = parts.rels
    return {"edited": len(items)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("list", "add", "image", "label", "remove"):
        cmd = commands.add_parser(action)
        cmd.add_argument("source", type=Path)
        if action == "list":
            continue
        cmd.add_argument("output", type=Path)
        if action in ("image", "label"):
            cmd.add_argument("index", type=int)
        if action == "add":
            cmd.add_argument("paragraph", type=int)
            cmd.add_argument("match")
            cmd.add_argument("--label")
            cmd.add_argument("--after", action="store_true")
            cmd.add_argument("--space", action="store_true", help="insert a plain space before an appended link")
        if action in ("add", "image"):
            cmd.add_argument("url")
        if action == "label":
            cmd.add_argument("label")
            cmd.add_argument("--expect", required=True)
        if action == "remove":
            scope = cmd.add_mutually_exclusive_group(required=True)
            scope.add_argument("--all", action="store_true", help="all ordinary external text links in the body")
            scope.add_argument("--index", type=int)
            cmd.add_argument("--expect")
    args = parser.parse_args()
    if args.action == "remove" and (args.index is None) != (args.expect is None):
        parser.error("pass --index with --expect, or --all")
    with ZipFile(args.source) as z:
        parts = Parts(z)
        if args.action in ("add", "image"):
            result = add(parts, args)
        else:
            items = list(existing(parts))
            if args.action == "list":
                for i, (node, rel, ok) in enumerate(items, 1):
                    print(json.dumps(dict(index=i, label=text(node), url=rel.get("Target"), editable=ok),
                                     ensure_ascii=False))
                return
            result = edit(parts, args, items)
        save(z, args.output, parts.changes)
        print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, OSError, ValueError, KeyError, ET.XMLSyntaxError) as exc:
        raise SystemExit(str(exc)) from None
