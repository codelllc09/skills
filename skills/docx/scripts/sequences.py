"""Maintain native caption and equation sequences and references to their bookmarked numbers."""
from collections import Counter
from copy import deepcopy
import re

from lxml import etree as ET

from format_checks import fields
from formatting import W, put
from native import check_name, element, field, roman, unique, words
from review import text
from tables import following_section, table_width

M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
SEQ = r"SEQ Equation \* ARABIC"
SEQUENCE = re.compile(r'^SEQ\s+(?:Equation|"Equation")(?:\s|$)', re.I)


def fixed_numbers(doc):
    for obj in doc.iter(M+"oMath"):
        if numbered(obj):
            p = obj.getparent()
            if not any(SEQUENCE.match(item.code) for item in fields(p)):
                match = re.fullmatch(r"\t\t\((\d+)\)", text(p))
                if match:
                    yield int(match[1])


def align(p, tabs):
    if [t.get(W+"val") for t in tabs] != ["center", "right"]:
        raise ValueError("unexpected equation tab stops")
    width = table_width(following_section(p), None)
    if width < 720:
        raise ValueError("insufficient column width for a numbered equation")
    for tab, pos in zip(tabs, (width//2, width)):
        tab.set(W+"pos", str(pos))


def number(doc, p, bookmark, fixed=None):
    check_name(doc, bookmark)
    if fixed is not None:
        if fixed < 1 or fixed in fixed_numbers(doc):
            raise ValueError("choose a unique positive equation number")
        if any(SEQUENCE.match(item.code) for item in fields(doc)):
            raise ValueError("do not mix fixed and automatic equation numbers")
    content = [n for n in p if n.tag != W+"pPr"]
    if (p.getparent().tag != W+"body" or len(content) != 1 or
            content[0].tag not in {M+"oMath", M+"oMathPara"}):
        raise ValueError("number only an isolated body equation without text, ranges or fields")
    obj = content[0]
    if obj.tag == M+"oMathPara":
        if (len(obj.findall(M+"oMath")) != 1 or
                any(n.tag != M+"oMath" and (n.tag != M+"oMathParaPr" or any(k.tag != M+"jc" for k in n))
                    for n in obj)):
            raise ValueError("use a single equation without custom display settings")
        p.replace(obj, obj.find(M+"oMath"))
    prop = put(p, "pPr")
    if any(prop.find(W+k) is not None for k in ("sectPr", "tabs", "numPr", "framePr", "bidi", "pPrChange")):
        raise ValueError("resolve section breaks, lists, custom tabs, frames, RTL or revisions first")
    tabs = put(prop, "tabs")
    element(tabs, "tab", val="center")
    element(tabs, "tab", val="right")
    align(p, tabs)
    put(prop, "ind", left=0, right=0, firstLine=0, hanging=None, firstLineChars=None, hangingChars=None,
        leftChars=None, rightChars=None, start=None, end=None, startChars=None, endChars=None)
    put(prop, "jc", val="left")
    tab = ET.Element(W+"r")
    element(tab, "tab")
    p.find(M+"oMath").addprevious(tab)
    element(element(p, "r"), "tab")
    key = unique(doc, "bookmarkStart")
    element(p, "bookmarkStart", name=bookmark, id=key)
    if fixed is not None:
        words(p, f"({fixed})")
    else:
        words(p, "(")
        p.append(field(SEQ, "1"))
        words(p, ")")
    element(p, "bookmarkEnd", id=key)
    if fixed is None:
        renumber(doc)


def numbered(obj):
    p = obj.getparent()
    return (p.tag == W+"p" and p.find(W+"bookmarkStart") is not None and
            p.find(W+"pPr/"+W+"tabs/"+W+"tab[@"+W+"val='right']") is not None and
            len(p.findall(W+"r/"+W+"tab")) == 2)


def result_span(item):
    """Accept a simple field or its ordinary Word round trip with a single text result."""
    node = item.start
    if (item.depth or node.get(W+"fldLock", "0") not in ("0", "false", "off")
            or next(node.iterancestors(W+"del", W+"ins", W+"sdt", W+"fldSimple", W+"moveFrom", W+"moveTo"), None)
            is not None):
        raise ValueError("cannot renumber nested, locked or revised fields")
    if node.tag == W+"fldSimple":
        start = end = node
        runs = list(node)
    else:
        start, end = node.getparent(), item.end.getparent()
        p = start.getparent()
        if p.tag != W+"p" or end.getparent() is not p:
            raise ValueError("expected a field within a paragraph")
        body = list(p)[p.index(start):p.index(end)+1]
        if any(r.tag != W+"r" or next(r.iter(W+"rPrChange"), None) is not None for r in body):
            raise ValueError("unexpected range in numbering field")
        markers = [(i, n.get(W+"fldCharType")) for i, r in enumerate(body) for n in r.findall(W+"fldChar")]
        if (len(markers) != 3 or [k for _, k in markers] != ["begin", "separate", "end"]
                or markers[0][0] != 0 or markers[-1][0] != len(body)-1):
            raise ValueError("expected a field with a stored result")
        sep = markers[1][0]
        for i, run in enumerate(body[:sep+1]+body[-1:]):
            kind = W+"instrText" if 0 < i < sep else W+"fldChar"
            if any(n.tag not in (W+"rPr", kind) for n in run):
                raise ValueError("field marker shares a run with other content")
        runs = body[sep+1:-1]
    if (len(runs) != 1 or runs[0].tag != W+"r" or len(runs[0].findall(W+"t")) != 1 or
            any(n.tag not in (W+"t", W+"rPr") for n in runs[0]) or next(runs[0].iter(W+"rPrChange"), None) is not None):
        raise ValueError("expected one unprotected numbering result")
    return start, end, runs[0].find(W+"t")


def update(item, span, value, freeze):
    start, end, result = span
    if freeze:
        run = deepcopy(result.getparent())
        run.find(W+"t").text = value
        p = start.getparent()
        p[p.index(start):p.index(end)+1] = [run]
    elif result.text != value:
        result.text = value
        item.start.set(W+"dirty", "true")


def fixed_captions(doc, sequence):
    gap = r"\s*" if not sequence.isascii() else r"\s+"
    pattern = re.compile(r"^\s*"+re.escape(sequence)+r"\.?"+gap+r"(\d+|[IVXLCDM]+)(?=$|[\s.:：、．])", re.I)
    for p in doc.find(W+"body").findall(W+"p"):
        style = p.find(W+"pPr/"+W+"pStyle")
        if next(p.iter(W+"fldSimple", W+"fldChar"), None) is not None:
            continue
        end = p.find(W+"bookmarkEnd")
        if end is not None:
            numbered = pattern.fullmatch("".join(text(n) for n in p[:p.index(end)]))
            if numbered:
                yield numbered[1].upper()
                continue
        label = text(p)
        match = pattern.match(label)
        if not match:
            continue
        rest = label[match.end():]
        # A standard caption style, an explicit separator or an adjacent object gives evidence
        # for a caption. A sentence such as "Fig. 1 shows ..." alone does not.
        previous, following = p.getprevious(), p.getnext()
        if (style is not None and style.get(W+"val") == "Caption"
                or not rest or re.match(r"(?:\s{2,}|[\t\n.:：、．])", rest)
                or following is not None and following.tag == W+"tbl"
                or previous is not None and next(previous.iter(W+"drawing", W+"pict"), None) is not None):
            yield match[1].upper()


def target(start, end, label, display, realign):
    p = start.getparent()
    a, b = p.index(start), p.index(end)
    if p.tag != W+"p" or p.getparent().tag != W+"body" or a < 2 or b+1 >= len(p):
        raise ValueError("expected a bookmarked number in a body paragraph")
    left, right = p[a-2], p[b+1]
    if label is None:
        if (len(p.findall(M+"oMath")) != 1 or b+2 >= len(p) or text(p[a-1]) != "(" or text(right) != ")"):
            raise ValueError("use desktop Word to refresh a custom equation series")
        right, reference = p[b+2], "("+display+")"
        if realign:
            if not numbered(p.find(M+"oMath")) or p.find(W+"pPr/"+W+"pPrChange") is not None:
                raise ValueError("resolve custom or revised equation layout first")
            align(p, p.find(W+"pPr/"+W+"tabs"))
    else:
        prefix = text(p[a-1])
        if p[a-1].tag == W+"bookmarkStart":
            left, prefix, reference = p[a-1], text(p[a-2]), display
        else:
            reference = prefix+display
        if (prefix.casefold() not in {label.casefold()+" ", label.casefold()+". "} or
                p.find(W+"pPr/"+W+"pStyle[@"+W+"val='Caption']") is None):
            raise ValueError("expected an ordinary caption with a matching label")
    if (left.tag != W+"bookmarkStart" or right.tag != W+"bookmarkEnd" or left.get(W+"id") is None or
            left.get(W+"id") != right.get(W+"id")):
        raise ValueError("expected a bookmark around exactly the displayed number or label and number")
    return left.get(W+"name", "").casefold(), reference


def renumber(doc, *, label=None, realign=False, require_order=False, freeze=False):
    """Only update selected sequences with known formats, paired bookmarks and ordinary REF fields."""
    if label is None:
        if next(fixed_numbers(doc), None) is not None:
            raise ValueError("do not mix fixed and automatic equation numbers")
        sequence = "Equation"
    else:
        sequence = label.removesuffix(".")
        if not re.fullmatch(r"[^\W\d_]\w*", sequence):
            raise ValueError("invalid caption label")
        if next(fixed_captions(doc, sequence), None) is not None:
            raise ValueError("do not mix fixed and automatic caption numbers")
    key = re.escape(sequence)
    pattern = re.compile(r'(?i:SEQ\s+(?:'+key+'|"'+key+r'"))(?=\s|$)')
    items = list(fields(doc))
    names = Counter(b.get(W+"name", "").casefold() for b in doc.iter(W+"bookmarkStart"))
    references = {}
    for item in items:
        match = pattern.match(item.code)
        if not match:
            continue
        switches = re.fullmatch(r'(?:\s+\\\*\s+(ARABIC|ROMAN))?(?:\s+\\\*\s+MERGEFORMAT)?', item.code[match.end():])
        if not switches or label is None and switches[1] == "ROMAN":
            raise ValueError("use desktop Word for series with custom switches or numbering resets")
        span = result_span(item)
        n = len(references)+1
        display = roman(n) if switches[1] == "ROMAN" else str(n)
        name, value = target(*span[:2], None if label is None else sequence, display, realign)
        if not name or name in references or names[name] != 1:
            raise ValueError("missing or duplicate number bookmark")
        references[name] = value
        update(item, span, display, freeze)
    if not references:
        raise ValueError("no supported sequence for "+sequence)
    cited = {}
    for item in items:
        tokens = item.code.split()
        if item.kind != "REF" or len(tokens) < 2:
            continue
        name = tokens[1].strip('"').casefold()
        if name in references:
            if not re.fullmatch(r'REF\s+(?:\w+|"\w+")(?:\s+\\h)?(?:\s+\\\*\s+MERGEFORMAT)?', item.code, re.I):
                raise ValueError("use desktop Word for custom reference switches")
            update(item, result_span(item), references[name], freeze)
            cited[name] = cited.get(name, 0)+1
        elif not names[name]:
            raise ValueError("resolve the dangling reference first")
    if require_order and list(cited) != list(references):
        raise ValueError("expected first references in caption order: "+", ".join(references)+
                         ". Found: "+(", ".join(cited) or "none"))
    return dict(numbers=len(references), references=sum(cited.values()), static=freeze)
