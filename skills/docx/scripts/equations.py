"""List or edit native Word math without converting the surrounding document."""
import argparse
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

import sequences
from native import Parts, control_ids, element, paragraph, placeholder_name, splice
from package_io import RID, save, xml
from review import MAIN, W

M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
UNSAFE = {MC+"AlternateContent", *(W+n for n in ("sdt", "ins", "del", "moveFrom", "moveTo",
                                                "fldSimple", "hyperlink", "txbxContent"))}


def convert(value, display, fraction=None):
    """Ask Pandoc to write a single Math AST node. It never receives the user's DOCX."""
    value = value.strip()
    if not value or len(value) > 8192 or "$" in value or any(ord(c) < 32 and c not in "\r\n\t" for c in value):
        raise ValueError("use a non-empty TeX expression without $ delimiters, up to 8192 characters")
    if re.search(r"\\(?:input|include|write|read|open|catcode|csname|def|newcommand|renewcommand)\b", value):
        raise ValueError("only standalone math is supported")
    exe = shutil.which("pandoc")
    if not exe:
        raise ValueError("equation editing needs Pandoc")
    with TemporaryDirectory() as tmp:
        def call(args, data):
            result = subprocess.run([exe, "--data-dir="+tmp, "--fail-if-warnings", *args], input=data,
                                    cwd=tmp, capture_output=True, timeout=15)
            if result.returncode or result.stderr.strip():
                error = result.stderr.decode("utf-8", "replace").strip()[:240]
                raise ValueError(f"math conversion failed ({result.returncode}): {error}")
            return result.stdout

        doc = json.loads(call(["--sandbox", "-f", "markdown_strict", "-t", "json"], b""))
        math = {"t": "Math", "c": [{"t": "DisplayMath" if display else "InlineMath"}, value]}
        doc["blocks"] = [{"t": "Para", "c": [math]}]
        # Some packaged DOCX writers need access to their own installed reference data.
        data = call(["-f", "json", "-t", "docx"], json.dumps(doc).encode("utf-8"))
    with ZipFile(BytesIO(data)) as package:
        doc = xml(package, MAIN)
    objects = list(doc.iter(M+"oMath"))
    if len(objects) != 1 or not len(objects[0]) or list(doc.iter(W+"t", W+"drawing")):
        raise ValueError("Pandoc did not produce exactly one native equation")
    obj = objects[0]
    if any(k.startswith(RID) for n in obj.iter() for k in n.attrib):
        raise ValueError("unexpected equation relationship")
    # ECMA-376 CT_MCPr requires count before mcJc. Some writers reverse them.
    for column in obj.iter(M+"mcPr"):
        count, align = column.find(M+"count"), column.find(M+"mcJc")
        if count is not None and align is not None and column.index(count) > column.index(align):
            align.addprevious(count)
    promote_operator(obj)
    normalize_functions(obj, value)
    normalize_arrow(obj, value)
    # A blank TeX script can become a zero-width run. Word counts that run as an argument.
    for node in obj.iter(M+"nary"):
        for role in ("sub", "sup"):
            hidden = node.find(M+"naryPr/"+M+role+"Hide")
            limit = node.find(M+role)
            if (hidden is not None and hidden.get(M+"val", "on") in {"on", "true", "1"}
                    and limit is not None and visible(limit) == "\u200b" and len(limit) == 1
                    and limit[0].tag == M+"r"):
                limit.remove(limit[0])
    if fraction is not None:
        fractions = list(obj.iter(M+"f"))
        if len(fractions) != 1 or (style := fractions[0].find(M+"fPr/"+M+"type")) is None:
            raise ValueError("choose a single explicit fraction for --fraction")
        if fraction == "small":
            style.set(M+"val", "bar")
            box = ET.Element(M+"box")
            base = ET.SubElement(box, M+"e")
            ET.SubElement(ET.SubElement(base, M+"argPr"), M+"argSz", {M+"val": "-1"})
            fractions[0].getparent().replace(fractions[0], box)
            base.append(fractions[0])
        else:
            style.set(M+"val", fraction)
    return deepcopy(obj)


def normalize_arrow(obj, tex):
    """Keep a single annotated arrow aligned as an operator, without a phantom second label."""
    if not re.search(r"\\x(?:left|right)arrow(?![a-zA-Z])", tex):
        return
    for node in list(obj):
        if node.tag not in (M+"limUpp", M+"limLow"):
            continue
        label = node.find(M+"lim")
        base = node.find(M+"e")
        if base is None or label is None or not visible(label).strip("\u200b ") or len(base) != 1:
            continue
        if base[0].tag == M+"limUpp":
            # An empty upper argument may be encoded as an extra limit containing a zero-width run.
            upper, inner = base[0].find(M+"lim"), base[0].find(M+"e")
            if upper is None or visible(upper) != "\u200b" or inner is None:
                continue
            base = inner
        symbol = visible(base)
        if len(base) != 1 or base[0].tag != M+"r" or symbol not in ("→", "←"):
            continue
        side = "bot" if node.tag == M+"limUpp" else "top"
        box = ET.Element(M+"box")
        ET.SubElement(ET.SubElement(box, M+"boxPr"), M+"opEmu", {M+"val": "1"})
        group = ET.SubElement(ET.SubElement(box, M+"e"), M+"groupChr")
        props = ET.SubElement(group, M+"groupChrPr")
        for key, value in (("chr", symbol), ("pos", side), ("vertJc", side)):
            ET.SubElement(props, M+key, {M+"val": value})
        ET.SubElement(group, M+"e").extend(list(label))
        obj.replace(node, box)


def normalize_functions(obj, tex):
    """Preserve a named TeX operator and its single argument as an editable Word function."""
    match = re.match(r"\\(sin|cos|tan|sec|csc|cot|arcsin|arccos|arctan|sinh|cosh|tanh|"
                     r"ln|log|lg|exp|lim|max|min|sup|inf|det|gcd)(?![A-Za-z])", tex)
    if not match or len(obj) != 2:
        return
    source, operand = obj
    if source.tag not in {M+"r", M+"sSub", M+"sSup", M+"sSubSup", M+"limLow", M+"limUpp"}:
        return
    name = source if source.tag == M+"r" else source.find(M+"e")
    if name is None or visible(name) != match[1] or not visible(operand).strip():
        return
    func = ET.Element(M+"func")
    ET.SubElement(func, M+"fName").append(source)
    ET.SubElement(func, M+"e").append(operand)
    obj.append(func)


def promote_operator(obj):
    """Normalize an unambiguous standalone, one-operand expression to editable math."""
    if len(obj) != 2 or obj[1].tag != M+"r" or len(visible(obj[1])) != 1:
        return
    source, operand = obj
    if source.tag == M+"sSubSup" and visible(source.find(M+"e")) == "\u200b":
        pre = ET.Element(M+"sPre")
        pre.extend([source.find(M+"sub"), source.find(M+"sup")])
        ET.SubElement(pre, M+"e").append(operand)
        obj.replace(source, pre)
        return
    if source.tag == M+"sSubSup":
        op = visible(source.find(M+"e"))
        limits = source.find(M+"sub"), source.find(M+"sup")
        location = "subSup"
    elif source.tag == M+"limLow":
        inner = source.find(M+"e/"+M+"limUpp")
        if inner is None or len(source.find(M+"e")) != 1:
            return
        op = visible(inner.find(M+"e"))
        limits = source.find(M+"lim"), inner.find(M+"lim")
        location = "undOvr"
    else:
        return
    if op not in {"⋂", "⋃", "⋀", "⋁", "⨁", "⨂"}:
        return
    node = ET.Element(M+"nary")
    props = ET.SubElement(node, M+"naryPr")
    ET.SubElement(props, M+"chr", {M+"val": op})
    ET.SubElement(props, M+"limLoc", {M+"val": location})
    for role, limit in zip(("sub", "sup"), limits):
        hidden = visible(limit) == "\u200b"
        ET.SubElement(props, M+role+"Hide", {M+"val": "on" if hidden else "off"})
        ET.SubElement(node, M+role).extend(list(limit))
    ET.SubElement(node, M+"e").append(operand)
    obj.replace(source, node)


def visible(obj):
    """Reading-order tokens, not a lossless linear representation of the formula."""
    return "".join(t.text or "" for t in obj.iter(M+"t"))


def slot(obj):
    """Only accept a plain inline equation prompt. Never unwrap arbitrary controls."""
    body = obj.getparent()
    if body.tag != W+"sdtContent" or len(body) != 1:
        return None
    node = body.getparent()
    if node.tag != W+"sdt" or node.getparent().tag != W+"p":
        return None
    props = node.find(W+"sdtPr")
    if props is None or props.find(W+"equation") is None or any(
            n.tag not in {W+"rPr", W+"id", W+"showingPlcHdr", W+"equation", W+"temporary", W+"placeholder"}
            for n in props):
        return None
    flag = props.find(W+"showingPlcHdr")
    if flag is not None and flag.get(W+"val", "1") in ("1", "true", "on"):
        return node
    return None


def locate(root):
    # A target in a multi-paragraph field or tracked range must not be replaced.
    fields = 0
    paragraphs = {p: i for i, p in enumerate(root.iter(W+"p"), 1)}
    for node in root.iter(W+"fldChar", M+"oMath"):
        if node.tag == W+"fldChar":
            fields += {"begin": 1, "end": -1}.get(node.get(W+"fldCharType"), 0)
            continue
        p = next(node.iterancestors(W+"p"), None)
        prompt = slot(node)
        ok = (not fields and p is not None and (prompt is not None or node.getparent().tag in {M+"oMathPara", W+"p"})
              and next((node if prompt is None else prompt).iterancestors(*UNSAFE), None) is None
              and not any(n.tag.startswith(W) and n.tag not in {W+"rPr"} and
                          next(n.iterancestors(W+"rPr"), None) is None for n in node.iter() if isinstance(n.tag, str))
              and not any(n.tag in UNSAFE or n.tag == W+"rPrChange" for n in node.iter()))
        yield node, paragraphs.get(p), ok


def fragment(run, value):
    new = deepcopy(run)
    new.find(M+"t").text = value
    return new


def build_scripts(runs):
    raw = "".join(visible(r) for r in runs)
    if "^" not in raw and "_" not in raw:
        return
    # Preserve per-character formatting even if Word split the base, operator and script.
    matches = list(re.finditer(r"([^\W\d_])([\^_])([^\W_])(?![\w\^])", raw))
    if raw.count("^")+raw.count("_") != len(matches):
        raise ValueError("unsupported linear notation; use explicit TeX instead")
    indices = [i for i, r in enumerate(runs) for _ in visible(r)]
    def emit(start, end):
        while start < end:
            pos = start+1
            while pos < end and indices[pos] == indices[start]:
                pos += 1
            runs[0].addprevious(fragment(runs[indices[start]], raw[start:pos]))
            start = pos
    start = 0
    for match in matches:
        i = match.start()
        emit(start, i)
        base, op, power = match.groups()
        sup = op == "^"
        script = ET.Element(M+("sSup" if sup else "sSub"))
        ET.SubElement(script, M+"e").append(fragment(runs[indices[i]], base))
        ET.SubElement(script, M+("sup" if sup else "sub")).append(fragment(runs[indices[i+2]], power))
        runs[0].addprevious(script)
        start = match.end()
    emit(start, len(raw))
    for run in runs:
        run.getparent().remove(run)


def script_style(formula, mode):
    """Convert simple UnicodeMath scripts in place, without treating document text as TeX."""
    runs = []
    for node in list(formula):
        if runs and node.tag != M+"r":
            build_scripts(runs)
            runs = []
        if node.tag == M+"r":
            if len(node.findall(M+"t")) != 1 or any(t.tag not in {M+"rPr", W+"rPr", M+"t"} for t in node):
                raise ValueError("expected simple math runs")
            props = node.find(M+"rPr")
            normal = props.find(M+"nor") if props is not None else None
            if mode in ("normal", "math"):
                if mode == "normal" and normal is None:
                    if props is None:
                        props = ET.Element(M+"rPr")
                        node.insert(0, props)
                    if len(props):
                        raise ValueError("review existing math formatting first")
                    ET.SubElement(props, M+"nor")
                elif mode == "normal":
                    normal.set(M+"val", "on")
                elif normal is not None:
                    props.remove(normal)
                    if not len(props):
                        node.remove(props)
                continue
            if mode == "professional":
                if normal is not None:
                    raise ValueError("remove Normal Text formatting first")
                runs.append(node)
        elif mode == "linear" and node.tag in (M+"sSup", M+"sSub"):
            sup = node.tag == M+"sSup"
            base = node.find(M+"e")
            power = node.find(M+("sup" if sup else "sub"))
            if (any(x is None or len(x) != 1 or x[0].tag != M+"r" or len(visible(x)) != 1
                    or len(x[0].findall(M+"t")) != 1 for x in (base, power))
                    or not visible(base).isalpha() or not visible(power).isalnum()):
                raise ValueError("only single-letter bases and simple scripts can be linearized")
            node.addprevious(base[0])
            node.addprevious(fragment(power[0], "^" if sup else "_"))
            node.addprevious(power[0])
            formula.remove(node)
        elif mode != "professional" or node.tag not in (M+"sSup", M+"sSub"):
            raise ValueError("unsupported structure for this conversion")
    if runs:
        build_scripts(runs)


def placeholder(parts, args):
    doc = parts.doc
    if not args.prompt.strip() or any(c in args.prompt for c in "\t\r\n"):
        raise ValueError("use a single-line equation prompt")
    node = ET.Element(W+"sdt", nsmap={"m": M[1:-1]})
    props = element(node, "sdtPr")
    style = element(props, "rPr")
    element(style, "rFonts", ascii="Cambria Math", hAnsi="Cambria Math")
    element(style, "i")
    element(props, "id", val=next(control_ids(parts)))
    element(element(props, "placeholder"), "docPart", val=placeholder_name(parts, args.prompt))
    element(props, "temporary")
    element(props, "showingPlcHdr")
    element(props, "equation")
    obj = ET.SubElement(element(node, "sdtContent"), M+"oMath")
    run = ET.SubElement(obj, M+"r")
    ET.SubElement(ET.SubElement(run, M+"rPr"), M+"nor")
    ET.SubElement(run, M+"t").text = args.prompt
    splice(doc, args, lambda runs: [*runs, node])


def modify(doc, args):
    if args.action == "renumber":
        sequences.renumber(doc, realign=args.realign, freeze=args.freeze)
        return
    if args.action == "number":
        items = list(locate(doc))
        if not 1 <= args.index <= len(items):
            raise ValueError("equation index out of range")
        obj, _, editable = items[args.index-1]
        if not editable or slot(obj) is not None or visible(obj) != args.expect:
            raise ValueError("equation is protected or no longer matches the expected text")
        sequences.number(doc, next(obj.iterancestors(W+"p")), args.bookmark, args.fixed_number)
        return
    if args.action == "convert":
        items = list(locate(doc))
        if not items or not args.all and not 1 <= args.index <= len(items):
            raise ValueError("no matching equation")
        if not args.all:
            items = [items[args.index-1]]
            if visible(items[0][0]) != args.expect:
                raise ValueError("equation no longer matches --expect")
        for obj, _, editable in items:
            if not editable or slot(obj) is not None:
                raise ValueError("protected equation")
            script_style(obj, args.to)
        return
    tex = args.tex if args.tex is not None else args.tex_file.read_text(encoding="utf-8-sig")
    if args.action == "inline":
        if not args.match:
            raise ValueError("provide a unique placeholder")
        splice(doc, args, lambda _: [convert(tex, False, args.fraction)])
        return
    if args.action == "insert":
        anchor = paragraph(doc, args.paragraph)
        if anchor.find(W+"pPr/"+W+"sectPr") is not None:
            raise ValueError("choose an anchor before the section break")
        p = ET.Element(W+"p")
        container = ET.SubElement(p, M+"oMathPara", nsmap={"m": M[1:-1]})
        container.append(convert(tex, True, args.fraction))
        anchor.addnext(p)
        if args.bookmark is not None:
            sequences.number(doc, p, args.bookmark, args.fixed_number)
        return
    items = list(locate(doc))
    if not 1 <= args.index <= len(items):
        raise ValueError("equation index out of range")
    current, _, editable = items[args.index-1]
    if not editable or visible(current) != args.expect:
        raise ValueError("equation is protected or no longer matches the expected text")
    incoming = convert(tex, current.getparent().tag == M+"oMathPara" or sequences.numbered(current), args.fraction)
    prompt = slot(current)
    if prompt is not None:
        if args.action != "replace":
            raise ValueError("replace the prompt before appending")
        props = prompt.find(W+"sdtPr")
        if props.find(W+"temporary") is not None and props.find(W+"temporary").get(W+"val", "1") in ("1", "true", "on"):
            prompt.getparent().replace(prompt, incoming)
        else:
            props.remove(props.find(W+"showingPlcHdr"))
            current.getparent().replace(current, incoming)
    elif args.action == "replace":
        current.getparent().replace(current, incoming)
    else:
        current.extend(list(incoming))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("list", "append", "replace", "insert", "inline", "placeholder", "convert", "number", "renumber"):
        cmd = commands.add_parser(action)
        cmd.add_argument("source", type=Path)
        if action == "list":
            continue
        cmd.add_argument("output", type=Path)
        if action == "renumber":
            cmd.add_argument("--realign", action="store_true", help="recalculate tab stops after column changes")
            cmd.add_argument("--freeze", action="store_true", help="write equation numbers and references as plain text")
            continue
        if action in ("insert", "number"):
            cmd.add_argument("--bookmark", required=action == "number", help="add a right-aligned number and bookmark")
            cmd.add_argument("--fixed-number", type=int, help="static number for submissions without fields")
        if action == "convert":
            scope = cmd.add_mutually_exclusive_group(required=True)
            scope.add_argument("--index", type=int)
            scope.add_argument("--all", action="store_true")
            cmd.add_argument("--expect")
            cmd.add_argument("--to", required=True, choices=("linear", "professional", "normal", "math"))
            continue
        if action in {"append", "replace", "number"}:
            cmd.add_argument("index", type=int)
            cmd.add_argument("--expect", required=True, help="token text as shown by list")
            if action == "number":
                continue
        else:
            cmd.add_argument("paragraph", type=int)
            if action in ("inline", "placeholder"):
                cmd.add_argument("match")
        if action == "placeholder":
            cmd.add_argument("--prompt", default="Type equation here.")
            continue
        cmd.add_argument("--fraction", choices=("lin", "skw", "bar", "noBar", "small"))
        group = cmd.add_mutually_exclusive_group(required=True)
        group.add_argument("--tex")
        group.add_argument("--tex-file", type=Path)
    args = parser.parse_args()
    if args.action == "insert" and args.fixed_number is not None and not args.bookmark:
        parser.error("--fixed-number requires --bookmark")
    if args.action == "convert" and (args.index is None) != (args.expect is None):
        parser.error("use --index with --expect, or --all")
    with ZipFile(args.source) as package:
        if args.action != "list":
            from sections import require_untracked, settings
            require_untracked(settings(Parts(package))[1])
        if args.action == "placeholder":
            parts = Parts(package)
            placeholder(parts, args)
            save(package, args.output, parts.changes)
            return
        doc = xml(package, MAIN)
        if args.action == "list":
            for i, (obj, p, ok) in enumerate(locate(doc), 1):
                print(json.dumps(dict(index=i, paragraph=p, text=visible(obj), editable=ok,
                                      placeholder=slot(obj) is not None,
                                      display=obj.getparent().tag == M+"oMathPara" or sequences.numbered(obj),
                                      elements=[ET.QName(n).localname for n in obj if isinstance(n.tag, str)]),
                                 ensure_ascii=False))
            return
        modify(doc, args)
        save(package, args.output, {MAIN: doc})


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, ValueError, KeyError, OSError, ET.XMLSyntaxError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from None
