"""Curated CLI probes. Only source files and ordinary edit arguments go to the skill."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
DOC = "word/document.xml"
REL = "word/_rels/document.xml.rels"


def plans():
    # Public instruction line numbers are stable only for the checked file digests.
    cases = {}

    def add(n, entry, args, check, expected, *, track="atomic"):
        key = track, n
        if key in cases:
            raise ValueError(f"duplicate probe {key}")
        cases[key] = (entry, args, check, expected)

    def run(n, flags, expected, target="Target"):
        add(n, "review format", [1, target, *flags.split()], "run", (target, expected))

    def paragraph(n, flags, expected, start=1, stop=None, compound=False):
        numbers = [start]
        if stop is not None:
            numbers += ["--through", stop]
        add(n, "review paragraph", [*numbers, *flags.split()], "paragraph",
            (start, stop or start, expected), track="compositional" if compound else "atomic")

    for n, val in enumerate(("left", "center", "left", "justify", "left", "left", "left", "right"), 1):
        paragraph(n, "--align "+val, {"jc": "both" if val == "justify" else val})
    for n, flag, prop in [(9, "bold", "b"), (20, "italic", "i"), (22, "strike", "strike")]:
        run(n, "--no-"+flag, {prop: False})
        run(n+1, "--"+flag, {prop: True})
    run(11, "--no-border", {"bdr": "none"})
    run(12, "--border", {"bdr": "single", "bdr@sz": "4"})
    run(13, "--fill none", {"shd": "clear", "shd@fill": "auto"})
    run(14, "--fill FFFFFF --pattern pct15", {"shd": "pct15", "shd@fill": "FFFFFF"})
    run(15, "--clear", {"b": False, "i": False, "u": None})
    for n, pt in ((16, 11), (17, 14), (45, 18), (46, 32), (47, 40), (48, 8)):
        run(n, f"--size {pt}", {"sz": str(pt*2)})
    add(49, "review format", [1, "office efficient shuffle", "--ligatures", "standard"], "ligatures", "standard")
    for n, points in [(18, 0), (19, 36)]:
        paragraph(n, f"--left-pt {points}", {"ind@left": str(points*20)})
    for n, v in enumerate(("baseline", "subscript", "baseline", "superscript"), 24):
        run(n, "--script "+v, {"vertAlign": v})
    for n, side in [(28, "bottom"), (29, "top")]:
        paragraph(n, "--border "+side, {"pBdr/"+side: "single"})
    for i, (preset, glyph) in enumerate([("check", "✓"), ("circle", "○"), ("disc", "•"), ("square", "■")]):
        add(30+i, "native list", [1, preset, "--through", 3], "list", ([("bullet", glyph)], [1]*3, {}))
    for n, preset, formats in [
        (58, "nested", [("decimal", "%1)"), ("lowerLetter", "%2)"), ("lowerRoman", "%3)")]),
        (59, "article", [("upperRoman", "Article %1."), ("decimalZero", "Section %1.%2"), ("lowerLetter", "(%3)")]),
        (60, "outline", [("decimal", "%1."), ("decimal", "%1.%2."), ("decimal", "%1.%2.%3.")]),
        (61, "paren", [("decimal", "%1)")]), (62, "decimal", [("decimal", "%1.")]),
        (63, "letter", [("upperLetter", "%1.")]), (64, "roman", [("upperRoman", "%1.")]),
    ]:
        levels = [1, 2, 2, 3, 3, 2, 1, 2] if n < 61 else [1]*3
        add(n, "native list", [1, preset, "--through", len(levels), *(["--from-indents"] if n < 61 else [])],
            "list", (formats, levels, {}))
    for n, preset, glyph, line in [(5, "disc", "•", "1.5"), (6, "check", "✓", "3"), (7, "decimal", "%1.", "2")]:
        level = 2 if n == 6 else 1
        one = [1, preset, "--through", 3, "--levels", ",".join([str(level)]*3)]
        two = [1, "--through", 3, "--line", line]
        properties = {"spacing@line": str(round(float(line)*240)), "spacing@lineRule": "auto"}
        if n == 7:
            two += ["--align", "center"]
            properties["jc"] = "center"
        add(n, "native list → review paragraph", [one, two], "list",
            ([("decimal" if n == 7 else "bullet", glyph)]*level, [level]*3, properties), track="compositional")
    for n, preset, definitions, ids in [
        (87, "disc", [("bullet", "•"), ("bullet", "○")], [1, 2, 1]),
        (88, "mixed", [("decimal", "%1."), ("lowerLetter", "%2.")], [1, 2, 2]),
    ]:
        add(n, "native list", [1, preset, "--through", 3, "--levels", ",".join(map(str, ids))],
            "list", (definitions, ids, {}), track="compositional")
    for n, new in enumerate(["Alpha Target Omega.", "Alpha target omega.", "TARGET", "target", "tARGET"], 34):
        old = "alpha target omega." if n <= 35 else "Target"
        add(n, "review replace", [1, old, new, "--plain"], "text", (old, new))
    for n, font in [(41, "Arial"), (42, "Comic Sans MS")]:
        add(n, "review format", [1, "Target", "--font", font], "run",
            ("Target", {"rFonts@ascii": font, "rFonts@hAnsi": font}))
    for n, color in [(43, "FF0000"), (44, "FFFF00")]:
        run(n, "--color "+color, {"color": color})
    for n, v in enumerate(["1.15", "1.5", "2", "3"], 50):
        paragraph(n, "--line "+v, {"spacing@line": str(round(float(v)*240)), "spacing@lineRule": "auto"}, 1, 3)
    for n, v in enumerate([1, 2, 4, 5], 54):
        paragraph(n, f"--list-level {v}", {"numPr/ilvl": str(v-1), "numPr/numId": "1"}, 3)
    for n, prop in [(65, "after"), (67, "before")]:
        for i, pt in enumerate([0, 24]):
            paragraph(n+i, f"--{prop} {pt}", {"spacing@"+prop: str(pt*20)}, 1, 3)
    for n, style in [(69, "Heading1"), (70, "Title")]:
        add(n, "review paragraph", [1, "--style", style, "--inherit-size"], "style-size", style)
    for n, color in [(71, "00FF00"), (72, "FFFF00")]:
        run(n, "--fill "+color, {"shd@fill": color})
    for n, color in [(77, "blue"), (78, "yellow")]:
        run(n, "--highlight "+color, {"highlight": color})
    for n, color in [(91, "FF0000"), (92, "FFFF00")]:
        run(n, "--underline-color "+color, {"u": "single", "u@color": color})
    for n, style in enumerate(["dash", "dotted", "double", "single", "words"], 93):
        run(n, "--underline "+style, {"u": style}, "Target Omega" if n >= 96 else "Target")
    for n, kind in [(103, "endnote"), (105, "footnote"), (119, "endnote"), (123, "footnote")]:
        add(n, "native note", [1 if n < 110 else 2, "$match", "$note", "--kind", kind], "note", kind)
    for n, kind in [(117, "endnote"), (120, "footnote")]:
        add(n, "native note", [1, 1, f"Custom symbol {kind}.", "--kind", kind, "--mark", "♣", "--after-ref"],
            "symbol", kind)
        add(n+1, "native note-format", ["--kind", kind, "--number", "lowerLetter"],
            "numbering", (kind, "numFmt", "lowerLetter"))
    add(122, "native note-format", ["--restart", "eachSect"], "numbering", ("footnote", "numRestart", "eachSect"))
    for n, email, old, new in [(124, True, "jane.doe@example.com", "Jane"), (126, False, "Bing", "hello world")]:
        url = "mailto:"+old if email else "https://www.bing.com"
        add(n, "links add", [1, "TARGET", url, "--label", old, *(["--after", "--space"] if email else [])],
            "link", (url, old, "TARGET "+old if email else old))
        add(n+1, "links image", [1, url], "picture", url)
        add(212 if email else 213, "links label", [1, new, "--expect", old], "label", (url, old, new))
        add(214 if email else 215, "links remove", ["--all"], "unlink", old)
    for n, label, title in [(112, "Figure", "Sample test image"), (113, "Table", "Student scores")]:
        flags = ["--above-table"] if n == 113 else []
        add(n, "native caption", [1, title, "--label", label, "--bookmark", "sample", "--separator", ": ", *flags],
            "caption", (label, title))
    for n, kind, names, series in [
        (114, "column", ["Q1", "Q2"], {"Revenue": [100, 150]}),
        (115, "line", ["Jan", "Feb", "Mar"], {"Temperature": [10, 15, 20]}),
        (116, "pie", ["A", "B", "C"], {"Sales": [40, 35, 25]}),
    ]:
        add(n, "native chart", [1, "$data"], "chart",
            dict(type=kind, title=next(iter(series)), categories=names, series=series))
    for n, base, change in [(60, 114, dict(labels="outside_end")), (61, 115, dict(minor_horizontal=True)),
                             (62, 116, dict(legend="right")), (63, 114, dict(title="Chart Title")),
                             (64, 115, dict(linear_trend="Temperature"))]:
        add(n, "native chart", [1, "$data"], "chart", {**cases["atomic", base][3], **change}, track="compositional")
    for n, char in enumerate("©°®™", 192):
        add(n, "review replace", [1, "TARGET", "TARGET"+char, "--plain"], "text", ("TARGET", "TARGET"+char))
    for n, level in enumerate((1, 2, 3), 200):
        add(n, "review paragraph", [8, "--style", f"Heading{level}", "--inherit-size"],
            "style-size", f"Heading{level}")
    for n, action in [(216, "accept"), (220, "reject")]:
        add(n, "review "+action, ["--part", "all", "--stop-tracking"], "resolve", action)
    add(217, "review remove-comments", ["--resolved"], "resolved", {"0", "1", "2"})
    add(218, "review comment", [1, "TARGET", "Test comment.", "--author", "Reviewer"], "comment", 1)
    add(219, "review reply", [0, "This is a reply.", "--author", "user2"], "comment", 2)
    add(221, "review remove-comments", [], "remove", None)
    add(222, "review remove-comments", ["--thread", "0"], "remove", None)
    add(223, "review insert", [1, "Omega.", " TRACKED_EDIT", "--author", "Reviewer", "--enable-tracking"],
        "insert", " TRACKED_EDIT")
    add(237, "native merge", [1, 1, 1, 2, "--through-row", 2], "merge", None)
    add(267, "native unmerge", [1, 1, 1], "unmerge", None)
    for n, flag, param in [(268, "--fit", "contents"), (269, "--fit", "window"),
                           (289, "--distribute", "columns"), (294, "--distribute", "rows")]:
        add(n, "native layout", [1, flag, param], "layout", param)
    add(298, "native layout", [1, "--clear-formatting"], "layout", "clear-formatting")
    for n, edge in enumerate(("dotDash", "dotDotDash", "dashed", "dashSmallGap", "dotted", "double", "single", "triple"), 307):
        add(n, "native layout", [1, "--outside", edge], "layout", edge)
    for n, align in enumerate(("bottom-center", "bottom-left", "bottom-right",
                              "middle-center", "middle-left", "middle-right",
                              "top-center", "top-left", "top-right")):
        for line, spec in [(270+n*2, "top-left" if n == 3 else "middle-center"), (271+n*2, align)]:
            vert, horiz = spec.split("-")
            add(line, "native cells", [1, 1, 1, 2, 2, "--vertical", vert, "--align", horiz],
                "cells", (vert, horiz))
    for n, align, multiple, indent, side in [(9, "center", 1.5, None, "top"), (11, "justify", 3, 0, "top"),
                                              (13, "right", 2, 36, "bottom")]:
        flags = f"--align {align} --line {multiple} --border {side}"
        expected = {"jc": "both" if align == "justify" else align, "spacing@line": str(int(multiple*240)),
                    "spacing@lineRule": "auto", "pBdr/"+side: "single"}
        if indent is not None:
            flags += f" --left-pt {indent}"
            expected["ind@left"] = str(indent*20)
        paragraph(n, flags, expected, compound=True)
    for n, dims in enumerate([(2, 2), (3, 5), (5, 3), (5, 5)], 196):
        add(n, "native table", [1, *dims], "table", dims)
    for n, action, flags in [(79, "layout", [1, "--outside", "double"]),
                             (80, "cells", [1, 1, 1, 2, 2, "--align", "center", "--vertical", "middle"]),
                             (82, "cells", [1, 2, 2, 2, 2, "--align", "center"])]:
        # Only the outside border is requested in 79. Leave the document's inner borders alone.
        insert = [1, 2, 2, "--data", "$cells"] + (["--preset", "inherit"] if n == 79 else [])
        add(n, "native table → native "+action, [insert, flags],
            "filled", n, track="compositional")
    for n, fit, dim in [(44, "window", "columns"), (45, "contents", "rows")]:
        add(n, "native layout → native layout → native cells",
            [[1, "--fit", fit], [1, "--distribute", dim], [1, 1, 1, 3, 3, "--align", "center", "--vertical", "middle"]],
            "fitted", fit, track="compositional")
    add(96, "native unmerge → native cells", [[1, 1, 1], [1, 1, 1, 2, 2, "--align", "center", "--vertical", "middle"]],
        "split-align", None, track="compositional")
    from math_probes import examples
    examples(add)
    from layout_probes import examples as layout_examples
    layout_examples(add)
    from drawing_probes import examples as drawing_examples
    drawing_examples(add)
    from grid_probes import examples as grid_examples
    grid_examples(add)
    from chart_probes import examples as chart_examples
    chart_examples(add)
    from text_probes import examples as text_examples
    text_examples(add)
    from appearance_probes import examples as appearance_examples
    appearance_examples(add)
    return cases


def require(ok, message):
    if not ok:
        raise ValueError(message)


def plain(root):
    return "".join(x.text or "" for x in root.iter(W+"t"))


def prop(parent, name):
    return parent.find(W+name) if parent is not None else None


def check_props(parent, expected):
    for path, value in expected.items():
        name, _, attr = path.partition("@")
        node = parent
        for tag in name.split("/"):
            node = prop(node, tag)
        val = node.get(W+(attr or "val"), "1") if node is not None else None
        if type(value) is bool:
            val = val not in (None, "0", "false", "off")
        require(value == val, f"{path} expected {value}, got {val}")


def run_signature(run):
    return [(x.tag, sorted(x.attrib.items())) for x in run.findall(W+"rPr/*")]


def glyphs(p):
    return [(char, run_signature(r)) for r in p.iter(W+"r") for char in plain(r)]


def _remove_empty(node):
    if node is not None and not len(node) and not node.attrib and not node.text:
        node.getparent().remove(node)


def _ignore_requested(props, path, output):
    name, _, attr = path.partition("@")
    parts = name.split("/")
    node = props
    for tag in parts:
        node = prop(node, tag)
    if node is None:
        return
    parent = node.getparent()
    if attr:
        omit = [attr]
        if name == "spacing" and attr in {"after", "before"}:
            omit.extend([attr+"Lines", attr+"Autospacing"])
            if output:
                require(W+omit[1] not in node.attrib and node.get(W+omit[2], "0") in ("0", "false", "off"),
                        "automatic spacing overrides requested value")
        if path == "ind@left":
            omit.extend(["leftChars", "start", "startChars"])
            if output:
                require(not any(W+k in node.attrib for k in omit[1:]), "indent overridden")
        for key in omit:
            node.attrib.pop(W+key, None)
        _remove_empty(node)
    else:
        parent.remove(node)
    if parent is not props:
        _remove_empty(parent)


def check_paragraph(exp, before, after, *, inherit_size=False):
    from copy import deepcopy
    from inline_checks import canonical
    original, current = deepcopy(before), deepcopy(after)
    old = list(original.iter(W+"p"))
    new = list(current.iter(W+"p"))
    start, end, want = exp
    require(1 <= start <= end <= len(old) == len(new), "paragraph range changed or invalid")
    for i in range(start-1, end):
        check_props(prop(new[i], "pPr"), want)
        if inherit_size:
            for node in old[i].findall(W+"pPr")+old[i].findall(W+"r"):
                if node.tag == W+"r" and any(c.tag not in {W+"rPr", W+"t", W+"tab", W+"br"} for c in node):
                    continue
                style = prop(node, "rPr")
                if style is not None:
                    for size in style.findall(W+"sz")+style.findall(W+"szCs"):
                        style.remove(size)
                    _remove_empty(style)
        for item in (old[i], new[i]):
            props = prop(item, "pPr")
            if props is not None:
                for path in want:
                    _ignore_requested(props, path, item is new[i])
                _remove_empty(props)
    require(canonical(original) == canonical(current), "unrequested document change")


def check_threads(z, after):
    from lxml import etree as et
    w14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"
    w15 = "{http://schemas.microsoft.com/office/word/2012/wordml}"
    cid = "{http://schemas.microsoft.com/office/word/2016/wordml/cid}"
    ext = "{http://schemas.microsoft.com/office/word/2018/wordml/cex}"
    comments = et.fromstring(z.read("word/comments.xml")).findall(W+"comment")
    ids = {c.get(W+"id"): c.findall(W+"p")[-1].get(w14+"paraId") for c in comments}
    for name in ("commentReference", "commentRangeStart", "commentRangeEnd"):
        require(sorted(n.get(W+"id") for n in after.iter(W+name)) == sorted(ids), "wrong "+name)
    mapping = et.fromstring(z.read("word/commentsIds.xml"))
    props = et.fromstring(z.read("word/commentsExtensible.xml"))
    links = et.fromstring(z.read("word/commentsExtended.xml"))
    stable = [e.get(cid+"durableId") for e in mapping]
    require(len(set(stable)) == len(ids) and all(stable), "wrong durable IDs")
    require(sorted(e.get(cid+"paraId") for e in mapping) == sorted(ids.values()), "comment ID mapping differs")
    require(sorted(e.get(ext+"durableId") for e in props) == sorted(stable), "extended ID mapping differs")
    require(sorted(e.get(w15+"paraId") for e in links) == sorted(ids.values()), "thread IDs differ")
    parent, child = ("0", "1") if len(comments) == 2 else ("1", "2")
    require(any(e.get(w15+"paraId") == ids[child] and e.get(w15+"paraIdParent") == ids[parent]
                for e in links), "reply not linked")
    return ids


def verify(src, out, kind, exp, args):
    from lxml import etree as et
    with ZipFile(src) as original, ZipFile(out) as z:
        require(z.testzip() is None, "corrupt output")
        before = et.fromstring(original.read(DOC))
        after = et.fromstring(z.read(DOC))
        changed = set(original.namelist()) ^ set(z.namelist())
        changed |= {p for p in set(original.namelist()) & set(z.namelist()) if original.read(p) != z.read(p)}
        require(changed, "result is identical to input")
        if kind in {"run", "paragraph", "style-size", "text", "cells", "math", "conversion",
                    "table", "merge", "unmerge", "layout", "filled", "split-align", "fitted"}:
            require(changed == {DOC}, f"unexpected part change {changed}")
        if kind == "drop-cap":
            from text_probes import check_initial
            check_initial(before, after, changed, exp)
        elif kind == "effects":
            from text_probes import check
            check(before, after, changed, exp)
        elif kind == "chart-edit":
            from chart_probes import check
            check(original, z, changed, exp)
        elif kind == "layout-edit":
            from layout_probes import check
            check(original, z, before, after, changed, exp)
        elif kind == "appearance":
            from appearance_probes import check
            check(z, before, after, changed, exp)
        elif kind == "drawing":
            from drawing_probes import check
            check(z, before, after, changed, exp)
        elif kind == "grid":
            from grid_probes import check
            check(before, after, changed, exp)
        elif kind == "table-style":
            from grid_probes import check_style as check_table_style
            check_table_style(original, z, before, after, changed, exp)
        elif kind in {"run", "text"}:
            from inline_checks import check_inline
            check_inline(before, after, kind, exp, args)
        elif kind == "paragraph":
            check_paragraph(exp, before, after)
        elif kind == "ligatures":
            ns = "{http://schemas.microsoft.com/office/word/2010/wordml}"
            require(changed == {DOC} and plain(before) == plain(after), "text or related part changed")
            run, = (r for r in after.iter(W+"r") if plain(r))
            node, = run.findall(W+"rPr/"+ns+"ligatures")
            require(node.get(ns+"val") == exp, "wrong ligature setting")
            node.set(ns+"val", "none")
            require(et.tostring(before) == et.tostring(after), "wholly unrelated formatting changed")
        elif kind == "style-size":
            index = int(args[0])
            check_paragraph((index, index, {"pStyle": exp}), before, after, inherit_size=True)
        elif kind == "list":
            formats, levels, props = exp
            require(plain(after) == plain(before), "list text changed")
            nums = et.fromstring(z.read("word/numbering.xml"))
            ps = list(after.iter(W+"p"))
            require(len(ps) == len(levels), "wrong paragraph count")
            num = ps[0].find(W+"pPr/"+W+"numPr/"+W+"numId").get(W+"val")
            ref, = [e for e in nums.findall(W+"num") if e.get(W+"numId") == num]
            key = prop(ref, "abstractNumId").get(W+"val")
            abstract, = [e for e in nums.findall(W+"abstractNum") if e.get(W+"abstractNumId") == key]
            for i, (fmt, label) in enumerate(formats):
                level, = [e for e in abstract.findall(W+"lvl") if e.get(W+"ilvl") == str(i)]
                check_props(level, {"numFmt": fmt, "lvlText": label})
                if label.startswith("Section "):
                    check_props(level, {"isLgl": True})
            for p, i in zip(ps, levels):
                check_props(prop(p, "pPr"), {"numPr/numId": num, "numPr/ilvl": str(i-1), **props})
        elif kind in {"insert", "resolve"}:
            setting = et.fromstring(z.read("word/settings.xml"))
            check_props(setting, {"trackRevisions": kind == "insert"})
            if kind == "insert":
                require(plain(after) == plain(before)+exp, "insert text differs")
                require([plain(n) for n in after.iter(W+"ins")] == [exp], "insert not tracked")
            else:
                value = "Alpha MODIFIED Omega." if exp == "accept" else "Alpha TARGET Omega."
                require(plain(after) == value and not list(after.iter(W+"ins", W+"del")), "resolution differs")
        elif kind in {"note", "symbol"}:
            refs = list(after.iter(W+exp+"Reference"))
            old = list(before.iter(W+exp+"Reference"))
            path = "word/"+exp+"s.xml"
            rows = [e for e in et.fromstring(z.read(path)).findall(W+exp) if e.get(W+"type", "normal") == "normal"]
            ids = [int(r.get(W+"id")) for r in refs]
            require(len(refs) == len(old)+1 and ids == sorted(set(ids)) == [int(n.get(W+"id")) for n in rows],
                    "note IDs out of reading order")
            if kind == "symbol":
                require(refs[0].getparent().getnext() is refs[1].getparent(), "custom reference not second")
                require(refs[1].get(W+"customMarkFollows") == "1" and plain(refs[1].getparent()) == "♣"
                        and plain(after).replace("♣", "", 1) == plain(before), "wrong custom mark")
                marker = refs[1]
            else:
                require(plain(before) == plain(after), "body text changed")
                p = list(after.iter(W+"p"))[int(args[0])-1]
                marker, = p.iter(W+exp+"Reference")
            idx = refs.index(marker)
            require(plain(rows[idx]).strip() == args[2] and len(list(rows[idx].iter(W+exp+"Ref"))) == 1,
                    "missing or duplicated note mark or wrong note text")
            if old:
                prior = et.fromstring(original.read(path))
                styles = {p.get(W+"val") for p in prior.iter(W+"pStyle")}
                if styles == {exp.capitalize()+"Text"}:
                    check_props(rows[idx].find(W+"p/"+W+"pPr"), {"pStyle": next(iter(styles))})
                lookup = {r.get(W+"id"): plain(r) for r in et.fromstring(original.read(path)).findall(W+exp)}
                require([plain(r) for r in rows[:idx]+rows[idx+1:]] == [lookup[e.get(W+"id")] for e in old],
                        "existing note association changed")
        elif kind == "numbering":
            name, tag, value = exp
            require(changed == {"word/settings.xml", DOC}, "unexpected note numbering parts")
            props = et.fromstring(z.read("word/settings.xml")).find(W+name+"Pr")
            check_props(props, {tag: value})
            scopes = list(after.iter(W+"sectPr"))
            require(scopes, "no section properties")
            for scope in scopes:
                target = scope.find(W+name+"Pr")
                require(target is not None, "missing section numbering")
                check_props(target, {tag: value})
                scope.remove(target)
            require(et.tostring(after) == et.tostring(before), "other document content changed")
        elif kind in {"link", "picture", "label", "unlink"}:
            links = {e.get("Id"): e.get("Target") for e in et.fromstring(z.read(REL))
                     if e.get("Type", "").endswith("/hyperlink") and e.get("TargetMode") == "External"}
            require(changed <= {DOC, REL}, "unexpected link change")
            if kind == "picture":
                click, = after.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}hlinkClick")
                require(click.getparent().tag.endswith("}docPr") and links[click.get(R+"id")] == exp, "image link")
                click.getparent().remove(click)
                require(et.tostring(after) == et.tostring(before), "picture or layout changed")
            elif kind == "unlink":
                require(not links and not list(after.iter(W+"hyperlink")) and plain(after) == plain(before)
                        and exp in plain(after), "text loss or dangling hyperlink")
            else:
                node, = after.iter(W+"hyperlink")
                require(links[node.get(R+"id")] == exp[0], "wrong URL")
                check_props(node.find(W+"r/"+W+"rPr"), {"rStyle": "Hyperlink"})
                if kind == "link":
                    check_props(node.find(W+"r/"+W+"rPr"), {"color@themeColor": "hyperlink", "u": "single"})
                    require(plain(node) == exp[1] and plain(after) == plain(before).replace("TARGET", exp[2]), "label")
                else:
                    require(changed == {DOC} and plain(node) == exp[2] and
                            plain(after) == plain(before).replace(exp[1], exp[2]), "link text or URL changed")
        elif kind == "caption":
            label, title = exp
            nodes = after.find(W+"body")
            p = nodes[0 if label == "Table" else 1]
            require(p.tag == W+"p" and plain(p) == f"{label} 1: {title}", "wrong caption or position")
            require("SEQ "+label in p.find(W+"fldSimple").get(W+"instr"), "not a native caption")
        elif kind == "chart":
            c = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
            a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
            chart, = [p for p in z.namelist() if p.startswith("word/charts/chart") and p.endswith(".xml")]
            tree = et.fromstring(z.read(chart))
            tag = {"column": "bar", "line": "line", "pie": "pie"}[exp["type"]]
            require(tree.find(".//"+c+tag+"Chart") is not None, "wrong chart type")
            colors = tree.find(".//"+c+tag+"Chart/"+c+"varyColors")
            require(colors is not None and colors.get("val") == ("1" if tag == "pie" else "0"),
                    "incorrect series or category colors")
            for label in tree.iter(c+"title", c+"legend"):
                require(label.find(c+"overlay").get("val") == "0", "chart overlay may cover data or ticks")
            if tag != "pie":
                for key in ("catAx", "valAx"):
                    flag = tree.find(".//"+c+key+"/"+c+"delete")
                    require(flag is not None and flag.get("val") == "0", "axis visibility: "+key)
            series, = tree.iter(c+"ser")
            name, values = next(iter(exp["series"].items()))
            require(series.findtext(".//"+c+"tx//"+c+"v") == name, "series name")
            require([x.text for x in series.find(c+"cat").iter(c+"v")] == exp["categories"], "labels")
            require([float(x.text) for x in series.find(c+"val").iter(c+"v")] == values, "chart numbers")
            require(plain(before) == plain(after) and list(after.iter(W+"p"))[1].find(".//"+c+"chart") is not None,
                    "wrong chart placement")
            require("".join(n.text or "" for n in next(tree.iter(c+"title")).iter(a+"t")) == exp["title"], "title")
            if "labels" in exp:
                require(next(tree.iter(c+"dLblPos")).get("val") == "outEnd" and
                        next(tree.iter(c+"showVal")).get("val") == "1", "data labels")
            if "minor_horizontal" in exp:
                require(tree.find(".//"+c+"valAx/"+c+"minorGridlines") is not None, "horizontal gridlines")
            if "legend" in exp:
                require(next(tree.iter(c+"legendPos")).get("val") == "r", "legend location")
            if "linear_trend" in exp:
                require(next(series.iter(c+"trendlineType")).get("val") == "linear", "linear trendline")
            book, = [p for p in z.namelist() if p.endswith(".xlsx")]
            with ZipFile(BytesIO(z.read(book))) as x:
                sheet = et.fromstring(x.read("xl/worksheets/sheet1.xml"))
                require([float(cell.findtext("{*}v")) for cell in sheet.iter("{*}c")
                         if cell.get("t", "n") == "n"] == values, "embedded numbers")
        elif kind == "comment":
            rows = et.fromstring(z.read("word/comments.xml")).findall(W+"comment")
            require(len(rows) == exp and plain(rows[-1]) == args[-3], "wrong comment")
            require(plain(before) == plain(after) and len(list(after.iter(W+"commentReference"))) == exp,
                    "lost anchor")
            if exp == 2:
                require(rows[-1].get(W+"author") == "user2", "wrong author")
                check_threads(z, after)
            else:
                start, = after.iter(W+"commentRangeStart")
                end, = after.iter(W+"commentRangeEnd")
                marker, = after.iter(W+"commentReference")
                require(len({e.get(W+"id") for e in (start, end, marker, rows[0])}) == 1,
                        "comment reference mismatch")
                parent = start.getparent()
                require(parent is end.getparent() and parent.tag == W+"p" and
                        "".join(plain(e) for e in parent[parent.index(start)+1:parent.index(end)]) == args[1],
                        "wrong comment scope")
        elif kind == "resolved":
            require(plain(before) == plain(after) and set(check_threads(z, after)) == exp, "wrong thread removed")
            old = et.fromstring(original.read("word/comments.xml"))
            kept = et.fromstring(z.read("word/comments.xml"))
            require([et.tostring(c) for c in kept] == [et.tostring(c) for c in old if c.get(W+"id") in exp],
                    "unresolved comments changed")
        elif kind == "remove":
            require(not any(p.startswith("word/comments") for p in z.namelist())
                    and not list(after.iter(W+"commentReference")) and plain(before) == plain(after), "comments remain")
        elif kind == "conversion":
            from math_probes import conversion
            conversion(before, after, exp)
            require(plain(before) == plain(after), "body text changed")
        elif kind == "placeholder":
            glossary = "word/glossary/document.xml"
            require(changed == {DOC, REL, glossary, "[Content_Types].xml"}, "unexpected glossary parts")
            obj, = after.iter(M+"oMath")
            control = obj.getparent().getparent()
            props = control.find(W+"sdtPr")
            require(control.tag == W+"sdt" and obj.getparent().tag == W+"sdtContent"
                    and props is not None and props.find(W+"equation") is not None
                    and props.find(W+"showingPlcHdr") is not None and plain(control.getprevious()) == args[1]
                    and obj.findtext(M+"r/"+M+"t") == "Type equation here."
                    and plain(before) == plain(after), "equation placeholder")
            key = props.find(W+"placeholder/"+W+"docPart").get(W+"val")
            item, = et.fromstring(z.read(glossary)).iter(W+"docPart")
            require(item.find(W+"docPartPr/"+W+"name").get(W+"val") == key and plain(item) == "Type equation here."
                    and props.find(W+"rPr/"+W+"rFonts").get(W+"ascii") == "Cambria Math", "prompt definition")
        elif kind == "math":
            from math_probes import check
            check(before, after, exp, args)
            require(plain(before) == plain(after), "body text changed")
        elif kind == "filled":
            table, = after.iter(W+"tbl")
            cells = list(table.iter(W+"tc"))
            require(table.getprevious() is not None and plain(table.getprevious()) == "Project Status:"
                    and [plain(c) for c in cells] == ["R1C1", "R1C2", "R2C1", "R2C2"], "table content or anchor")
            if exp == 79:
                check_props(table.find(W+"tblPr/"+W+"tblBorders"),
                            {s: "double" for s in ("top", "left", "bottom", "right")})
                require(not list(table.iter(W+"insideH", W+"insideV")), "inside borders changed")
            for i, cell in enumerate(cells):
                expected = "center" if exp == 80 or exp == 82 and i == 3 else None
                check_props(cell.find(W+"p/"+W+"pPr"), {"jc": expected})
                check_props(prop(cell, "tcPr"), {"vAlign": "center" if exp == 80 else None})
        elif kind == "table":
            table, = after.iter(W+"tbl")
            rows = table.findall(W+"tr")
            require(len(rows) == exp[0] and all(len(r.findall(W+"tc")) == exp[1] for r in rows), "table size")
            require(plain(before) == plain(after), "body text changed")
        elif kind in {"merge", "unmerge", "split-align"}:
            table, = after.iter(W+"tbl")
            cells = [r.findall(W+"tc") for r in table.findall(W+"tr")]
            if kind == "merge":
                require([len(r) for r in cells] == [2, 2, 3], "wrong merge shape")
                for r, val in zip(cells, ("restart", "continue")):
                    check_props(prop(r[0], "tcPr"), {"gridSpan": "2", "vMerge": val, "tcW@w": "5760"})
                require([plain(p) for p in cells[0][0].iter(W+"p")] == ["R1C1", "R1C2", "R2C1", "R2C2"]
                        and not plain(cells[1][0]), "merged content")
            else:
                require([len(r) for r in cells] == [3, 3, 3] and not list(table.iter(W+"gridSpan", W+"vMerge"))
                        and plain(cells[0][0]) == "Merged 2x2", "wrong split")
                if kind == "split-align":
                    for row in cells[:2]:
                        for cell in row[:2]:
                            check_props(prop(cell, "tcPr"), {"vAlign": "center"})
                            check_props(cell.find(W+"p/"+W+"pPr"), {"jc": "center"})
            require(sorted(plain(p) for p in before.iter(W+"p") if plain(p)) ==
                    sorted(plain(p) for p in after.iter(W+"p") if plain(p)), "text changed")
        elif kind in {"layout", "fitted"}:
            table, = after.iter(W+"tbl")
            props = prop(table, "tblPr")
            require(plain(before) == plain(after), "text changed")
            if exp in {"columns", "rows"}:
                name, attr = ("gridCol", "w") if exp == "columns" else ("trHeight", "val")
                lengths = [[int(n.get(W+attr)) for n in root.iter(W+name)] for root in (before, after)]
                require(len(lengths[1]) == 3 and sum(lengths[0]) == sum(lengths[1])
                        and max(lengths[1])-min(lengths[1]) <= 1, "wrong distribution")
                if exp == "columns":
                    require([int(n.get(W+"w")) for n in table.iter(W+"tcW")] == lengths[1]*3, "wrong cell widths")
            elif exp in {"contents", "window"}:
                check_props(props, {"tblW@w": "0" if exp == "contents" else "5000",
                                    "tblW@type": "auto" if exp == "contents" else "pct", "tblLayout@type": "autofit"})
                if kind == "fitted" and exp == "window":
                    widths = [int(n.get(W+"w")) for n in table.iter(W+"tcW")]
                    require(all(n.get(W+"type") == "pct" for n in table.iter(W+"tcW")) and
                            len(widths) == 9 and sum(widths) == 15000 and max(widths)-min(widths) <= 1, "column sizes")
                else:
                    require(all(n.get(W+"type") == "auto" for n in table.iter(W+"tcW")), "fixed cells remain")
                if kind == "fitted":
                    if exp == "contents":
                        require([e.get(W+"val") for e in table.iter(W+"trHeight")] == ["1440"]*3, "row heights")
                    require(len(list(table.iter(W+"tc"))) == 9, "missing cells")
                    for cell in table.iter(W+"tc"):
                        check_props(prop(cell, "tcPr"), {"vAlign": "center"})
                        check_props(cell.find(W+"p/"+W+"pPr"), {"jc": "center"})
            elif exp in {"clear", "clear-formatting"}:
                require(prop(props, "tblStyle") is None, "style remains")
                old, = before.iter(W+"tbl")
                source = prop(old, "tblPr")
                style, = source.findall(W+"tblStyle")
                source.remove(style)
                if exp == "clear-formatting":
                    for group, tags in (("tblPr", {"jc", "tblBorders", "shd", "tblCellMar"}),
                                        ("tblPrEx", {"jc", "tblBorders", "shd", "tblCellMar"}),
                                        ("trPr", {"jc", "tblHeader", "cantSplit"}),
                                        ("tcPr", {"tcBorders", "shd", "tcMar", "vAlign"})):
                        for parent in old.iter(W+group):
                            for node in list(parent):
                                if node.tag in {W+t for t in tags}:
                                    parent.remove(node)
                require(et.tostring(before, method="c14n") == et.tostring(after, method="c14n"),
                        "unexpected direct formatting or other content after clearing the table style")
            else:
                check_props(prop(props, "tblBorders"), {side: exp for side in ("top", "bottom", "left", "right")})
                for side in ("insideH", "insideV", "tcBorders"):
                    require([et.tostring(n) for n in after.iter(W+side)] ==
                            [et.tostring(n) for n in before.iter(W+side)], "interior changed")
        elif kind == "cells":
            vert, horiz = exp
            require(plain(before) == plain(after), "lost cell text")
            require(len(list(before.iter(W+"tc"))) == len(list(after.iter(W+"tc"))) == 9, "lost cell")
            old = list(before.iter(W+"tc"))
            for i, cell in enumerate(after.iter(W+"tc")):
                if i in {0, 1, 3, 4}:
                    check_props(prop(cell, "tcPr"), {"vAlign": "center" if vert == "middle" else vert})
                    check_props(cell.find(W+"p/"+W+"pPr"), {"jc": horiz})
                else:
                    require(et.tostring(cell) == et.tostring(old[i]), "unrelated cell changed")
        else:
            raise ValueError("unknown check "+kind)


def execute(skill, row, src, dest, entry, flags, exp):
    import os
    from field_probes import refresh_flag
    steps = entry.split(" → ")
    previous = src
    last = "pending.docx" if refresh_flag((row["track"], row["line"])) else "pred.docx"
    for i, (step, options) in enumerate(zip(steps, [flags] if len(steps) == 1 else flags, strict=True), 1):
        cli, action = step.split()
        tool = (skill / "scripts" / (cli+".py")).resolve()
        if not tool.is_file():
            raise NotImplementedError(tool.name)
        tokens = {}
        if "$note" in options:
            strings = re.findall("'([^']+)'", row["instruction"])
            require(len(strings) == 2, "unexpected note instruction")
            if "after the word" in row["instruction"]:
                strings.reverse()
            tokens = {"$match": strings[0], "$note": strings[1]}
        for key in ("$data", "$cells"):
            if key in options:
                path = dest / (key[1:]+".json")
                values = exp if key == "$data" else [["R1C1", "R1C2"], ["R2C1", "R2C2"]]
                path.write_text(json.dumps(values), encoding="utf-8")
                tokens[key] = str(path.resolve())
        params = [tokens.get(a, str(a)) for a in options]
        output = dest / (last if i == len(steps) else f"step-{i}.docx")
        job = [sys.executable, "-X", "utf8", tool, action, previous.resolve(), output.resolve(), *params]
        p = subprocess.run(job, capture_output=True, encoding="utf-8", timeout=30,
                           cwd=dest, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        if p.returncode == 2 and re.search("unrecognized arguments|invalid choice", p.stderr):
            raise NotImplementedError(p.stderr.strip().splitlines()[-1])
        require(p.returncode == 0, p.stderr.strip().splitlines()[-1] if p.stderr.strip() else "CLI failed")
        previous = output
    return output, params


def inspect_output(path, schemas, baseline):
    from validate_docx import UNCHECKED_MAIN, audit
    issues, checked, skipped = audit(path, schemas)
    require(not any(i[1] == UNCHECKED_MAIN for i in issues), UNCHECKED_MAIN)
    new = Counter(issues) - baseline
    require(not new, f"new structural issues: {list(new)[:2]}")
    return dict(inherited=list((Counter(issues) & baseline).elements()),
                xsd_checked=len(checked), xsd_skipped=skipped)


def publish(path, dest):
    # Inputs are small benchmark specimens. Never leave a rejected answer in the scoring tree.
    content = path.read_bytes()
    with dest.open("xb") as output:
        try:
            output.write(content)
            output.flush()
        except BaseException:
            output.close()
            dest.unlink(missing_ok=True)
            raise
    return sha256(content).hexdigest()


def run(args, rows, recipes):
    from field_probes import previous_refreshes, refresh_flag, refresh_or_reuse
    from lxml import etree as et
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "skills/docx/scripts"))
    from validate_docx import Schemas, audit
    schemas = Schemas(args.schemas) if args.schemas else None
    previous = previous_refreshes(getattr(args, "reuse_refresh", None), rows)
    original = {}
    results = {}
    log = args.out / "checks.jsonl"
    with log.open("x", encoding="utf-8") as stream, (args.out/"refreshed.jsonl").open("x", encoding="utf-8") as receipts:
        for row in rows:
            key = row["track"], row["line"]
            if key not in recipes:
                continue
            entry, flags, kind, exp = recipes[key]
            src = args.root / "wordeval" / row["track"] / row["input_document"]
            dest = args.out / row["track"] / row["case_id"]
            detail = ""
            report = {}
            if not src.is_file():
                status = "缺少样本"
            else:
                try:
                    flag = refresh_flag(key)
                    if src not in original:
                        original[src] = Counter(audit(src, schemas)[0])
                    with TemporaryDirectory(prefix="docx-probe-") as tmp:
                        work = Path(tmp)
                        if kind == "desktop":
                            require(flag, "missing desktop action")
                            output = src
                        else:
                            output, options = execute(args.skill, row, src, work, entry, flags, exp)
                            verify(src, output, kind, exp, options)
                        report = inspect_output(output, schemas, original[src])
                        receipt = None
                        if flag:
                            report["refresh"] = flag
                            if kind != "desktop":
                                dest.mkdir(parents=True)
                                report["pending_sha256"] = publish(output, dest/"pending.docx")
                            output, receipt = refresh_or_reuse(args, key, row["case_id"], output, work,
                                                              previous.get(row["case_id"]))
                        if flag and not receipt:
                            status = "待桌面刷新" if kind == "desktop" else "结构通过，待刷新"
                        else:
                            if receipt:
                                report.update(inspect_output(output, schemas, original[src]))
                                report["refresh_origin"] = receipt["origin"]
                            if not flag or kind == "desktop":
                                dest.mkdir(parents=True)
                            report["sha256"] = publish(output, dest/"pred.docx")
                            if receipt:
                                print(json.dumps(receipt), file=receipts, flush=True)
                            status = "本地通过"
                except NotImplementedError as exc:
                    status, detail = "缺少命令", str(exc)
                except (OSError, ValueError, TypeError, AttributeError, IndexError, StopIteration, BadZipFile, subprocess.TimeoutExpired,
                        KeyError, et.XMLSyntaxError) as exc:
                    detail = str(exc).replace(str(dest.resolve()), ".")
                    status = "本地失败"
            results[key] = status
            print(json.dumps(dict(id=row["case_id"], track=key[0], line=key[1], entry=entry,
                                  status=status, detail=detail, **report), ensure_ascii=False), file=stream, flush=True)
    return results
