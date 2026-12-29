"""Math checks on native OMML. Text alone cannot distinguish a fraction from two adjacent letters."""
from copy import deepcopy

from lxml import etree as ET

M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def expression(children):
    """Read the operand tree. Runs are storage boundaries, not expression boundaries."""
    roles = {"sSup": ("e", "sup"), "sSub": ("e", "sub"), "sSubSup": ("e", "sub", "sup"),
             "sPre": ("sub", "sup", "e"), "nary": ("sub", "sup", "e"), "f": ("num", "den"),
             "rad": ("deg", "e"), "func": ("fName", "e"), "limLow": ("e", "lim"), "limUpp": ("e", "lim"),
             "acc": ("e",), "box": ("e",), "borderBox": ("e",), "groupChr": ("e",), "bar": ("e",)}
    items = []
    for node in children:
        name = node.tag.removeprefix(M)
        if name.endswith("Pr"):
            continue
        if name == "r":
            s = tokens(node)
            if s:
                if items and isinstance(items[-1], str):
                    items[-1] += s
                else:
                    items.append(s)
            continue
        if name == "m":
            rows = node.findall(M+"mr")
            if not rows or any(not row.findall(M+"e") for row in rows):
                raise ValueError("empty matrix")
            items.append(("m", *[tuple(expression(cell) for cell in row.findall(M+"e")) for row in rows]))
            continue
        args = [a for a in node if not a.tag.endswith("Pr")]
        expected = ("e",)*len(args) if name == "d" else roles.get(name)
        if not expected or tuple(a.tag.removeprefix(M) for a in args) != expected:
            raise ValueError("unexpected math operand roles in "+name)
        items.append((name, *(expression(arg) for arg in args)))
    return "" if not items else items[0] if len(items) == 1 else items


def examples(add):
    def math(n, tex, tokens, *features, insert=False, combined=False, fraction=None):
        edit = "insert" if insert else "append"
        flags = [1, "--tex", tex]
        if not insert:
            flags += ["--expect", "y="]
        if fraction:
            flags += ["--fraction", fraction]
        add(n, "equations "+edit, flags, "math", (insert, tokens, features),
            track="compositional" if combined else "atomic")

    add(104, "equations placeholder", [1, "TARGET"], "placeholder", None)
    for n, mode, index, old in [
        (227, "professional", None, None), (228, "linear", None, None),
        (229, "professional", 2, "a^2+b=c"), (230, "linear", 2, "a2+b=c"),
        (231, "math", 1, "x^2+y=z"), (232, "normal", 1, "x^2+y=z"),
        (233, "linear", None, None), (234, "professional", None, None),
        (235, "linear", 1, "x2+y=z"), (236, "professional", 1, "x^2+y=z"),
    ]:
        scope = ["--index", index, "--expect", old] if index else ["--all"]
        add(n, "equations convert", ["--to", mode, *scope], "conversion", (mode, index))
    def square(base):
        return ("sSup", base, "2")

    math(168, r"A=\pi r^2", ["A=π", square("r")], insert=True)
    math(169, "a^2+b^2=c^2", [square("a"), "+", square("b"), "=", square("c")], insert=True)
    math(343, r"\boxed{a^2=b^2+c^2}", ("borderBox", [square("a"), "=", square("b"), "+", square("c")]))
    for n, cmd, mark in [(344, "dot", "\u0307"), (345, "ddot", "\u0308"), (347, "hat", "\u0302"),
                         (350, "vec", "\u20d7")]:
        math(n, "\\"+cmd+"{a}", ("acc", "a"), "chr="+mark)
    math(346, r"\overbrace{a+b}^x", ("limUpp", ("groupChr", "a+b"), "x"), "chr=⏞")
    math(348, r"\overline{a}", ("bar", "a"), "pos=top")
    math(349, r"\overbrace{n}", ("groupChr", "n"), "chr=⏞")
    for n, tex, delimiters in [
        (351, r"\left\langle a\right\rangle", "⟨⟩"), (352, r"\left\{a\right\}", "{}"),
        (353, r"\left(a\right.", "("), (354, r"\left(a\right)", "()"), (356, r"\left[a\right]", "[]")
    ]:
        math(n, tex, ("d", "a"), "begChr="+delimiters[0], "endChr="+delimiters[1:])
    math(355, r"\left(a\middle|b\right)", ("d", "a", "b"), "begChr=(", "sepChr=|", "endChr=)")
    frac = ("f", "a", "b")
    math(357, r"\frac{a}{b}", frac, "type=noBar", fraction="noBar")
    math(358, r"\begin{cases}a\\b\\c\end{cases}", ("d", ("m", ("a",), ("b",), ("c",))), "begChr={", "endChr=")
    math(359, r"\frac{dy}{dx}", ("f", "dy", "dx"), "type=bar")
    math(360, r"\tfrac{a}{b}", frac, "type=lin")
    math(361, r"\frac{a}{b}", frac, "type=skw", fraction="skw")
    math(362, r"\frac{a}{b}", ("box", frac), "box/e/argPr/argSz=-1", "type=bar", fraction="small")
    math(363, r"\frac{a}{b}", frac, "type=bar")
    for n, name in [(364, "cos"), (366, "sin")]:
        math(n, "\\"+name+" x", ("func", name, "x"), "sty=p")
        math(n+1, "\\"+name+"^{-1}x", ("func", ("sSup", name, "−1"), "x"))
    for n, op, symbol in [(368, "oint", "∮"), (370, "iint", "∬"), (372, "int", "∫"),
                          (375, "iiint", "∭"), (377, "bigwedge", "⋀"), (379, "sum", "∑"), (383, "bigcup", "⋃")]:
        math(n, "\\"+op+"_{}^{} x", ("nary", "", "", "x"), "chr="+symbol, "subHide=on", "supHide=on")
    for n, tex, op, limits in [(373, r"\int", "∫", "subSup"), (374, r"\int\limits", "∫", "undOvr"),
                                (376, r"\bigcap", "⋂", "undOvr"), (378, r"\prod", "∏", "undOvr"),
                                (382, r"\sum\nolimits", "∑", "subSup")]:
        math(n, tex+"_0^1 x", ("nary", "0", "1", "x"), "chr="+op, "limLoc="+limits)
    math(369, r"\mathrm{d}\theta", "dθ", "sty=p")
    math(371, r"\mathrm{d}x", "dx", "sty=p")
    math(380, r"\sum_{i=0}^{n}x", ("nary", "i=0", "n", "x"), "chr=∑")
    math(381, r"\sum_0 x", ("nary", "0", "", "x"), "chr=∑", "supHide=on")
    math(384, r"\lim_{x\to0} x", ("func", ("limLow", "lim", "x→0"), "x"))
    math(385, r"\ln x", ("func", "ln", "x"), "sty=p")
    math(386, r"\log_2 x", ("func", ("sSub", "log", "2"), "x"))
    math(387, r"\log x", ("func", "log", "x"), "sty=p")
    for n, op in [(388, "max"), (389, "min")]:
        math(n, "\\"+op+r"_{0\le x\le 1}x", ("func", ("limLow", op, "0≤x≤1"), "x"))
    for n, data in enumerate(["a&b&c", r"a&b\\c&d", r"a&b&c\\d&e&f", r"a\\b\\c", r"1&0\\0&1"], 390):
        expected = ("m", *(tuple(row.split("&")) for row in data.split(r"\\")))
        math(n, r"\begin{matrix}"+data+r"\end{matrix}", expected)
    matrix = ("d", ("m", ("a", "b"), ("c", "d")))
    math(395, r"\left|\begin{matrix}a&b\\c&d\end{matrix}\right|", matrix, "begChr=|", "endChr=|")
    math(396, r"\begin{pmatrix}a&b\\c&d\end{pmatrix}", matrix, "begChr=(", "endChr=)")
    math(397, r"\begin{bmatrix}a_{11}&\cdots&a_{1n}\\\vdots&\ddots&\vdots\\a_{n1}&\cdots&a_{nn}\end{bmatrix}",
         ("d", ("m", (("sSub", "a", "11"), "⋯", ("sSub", "a", "1n")), ("⋮", "⋱", "⋮"),
                (("sSub", "a", "n1"), "⋯", ("sSub", "a", "nn")))), "begChr=[", "endChr=]")
    math(398, r"a\mathrel{:=} b", ["a", ("box", ":="), "b"])
    math(399, "a≝b", "a≝b")
    for n, tex, position in [(400, r"\xrightarrow{n}", "bot"), (401, r"\xrightarrow[n]{}", "top")]:
        math(n, tex, ("box", ("groupChr", "n")), "box/boxPr/opEmu=1", "chr=→", "pos="+position, "vertJc="+position)
    math(402, r"\sqrt[3]{a}", ("rad", "3", "a"))
    math(403, r"\sqrt{a^2+b^2}", ("rad", "", [square("a"), "+", square("b")]))
    math(404, r"\sqrt[n]{a}", ("rad", "n", "a"))
    math(405, r"\sqrt{a}", ("rad", "", "a"), "degHide=on")
    math(406, r"\sqrt[2]{a}", ("rad", "2", "a"))
    math(407, "{}_1^n x", ("sPre", "1", "n", "x"))
    math(408, "{}_1^n Y", ("sPre", "1", "n", "Y"))
    math(409, "x_i", ("sSub", "x", "i"))
    math(410, "x_i^2", ("sSubSup", "x", "i", "2"))
    math(411, "x^2", square("x"))
    for n, tex, token in [(412, r"\alpha", "α"), (413, r"\infty", "∞"), (414, r"\partial", "∂")]:
        math(n, tex, token)
    for n, tex, tokens, features in [
        (65, r"y=\frac{a}{b}", ["y=", frac], ["type=bar"]),
        (66, "x^2+y=z", [square("x"), "+y=z"], []),
        (67, r"x=\sqrt{a}", ["x=", ("rad", "", "a")], ["degHide=on"]),
        (68, "y=x^2", ["y=", square("x")], []),
        (85, r"\begin{bmatrix}a&b\\c&d\end{bmatrix}", matrix, ["begChr=[", "endChr=]"]),
        (86, r"\frac{\int_0^1 x}{b}", ("f", ("nary", "0", "1", "x"), "b"), ["chr=∫"]),
    ]:
        math(n, tex, tokens, *features, insert=n < 80, combined=True)


def tokens(obj):
    return "".join(t.text or "" for t in obj.iter(M+"t")).replace("\u200b", "")


def linear_form(obj):
    """Serialize simple scripts, preserving operand order, baseline numbers and operator signs."""
    pieces = []
    for node in obj:
        if node.tag == M+"r":
            pieces.append(tokens(node))
        elif node.tag in (M+"sSup", M+"sSub"):
            sign = "^" if node.tag == M+"sSup" else "_"
            tag, base, arg = expression([node])
            if not all(isinstance(s, str) and len(s) == 1 for s in (base, arg)):
                raise ValueError("unexpected compound math script")
            pieces.append(base+sign+arg)
        else:
            raise ValueError("unexpected math structure during conversion")
    return "".join(pieces)


def enabled(node):
    return node is not None and node.get(M+"val", "1") in ("1", "on", "true")


def compare_rest(before, after):
    def data(node):
        return ET.tostring(node, method="c14n", exclusive=True)
    if data(before) != data(after):
        raise ValueError("original equation or surroundings changed")


def conversion(before, after, expected):
    before, after = deepcopy(before), deepcopy(after)
    old = list(before.iter(M+"oMath"))
    new = list(after.iter(M+"oMath"))
    mode, index = expected
    if not old or len(old) != len(new) or index is not None and not 1 <= index <= len(old):
        raise ValueError("changed equation count")
    for i, (a, b) in enumerate(zip(old, new), 1):
        if index and i != index:
            if ET.tostring(a) != ET.tostring(b):
                raise ValueError("unselected equation changed")
            continue
        if mode in ("normal", "math"):
            if expression(a) != expression(b) or any(enabled(r.find(M+"rPr/"+M+"nor")) != (mode == "normal")
                                                     for r in b.iter(M+"r")):
                raise ValueError("wrong math text format")
            for obj in (a, b):
                for pr in obj.iter(M+"rPr"):
                    for mark in pr.findall(M+"nor"):
                        pr.remove(mark)
                    if not len(pr) and not pr.attrib:
                        pr.getparent().remove(pr)
            continue
        if linear_form(b) != linear_form(a):
            raise ValueError("changed expression")
        if mode == "professional":
            if any(mark in tokens(b) for mark in "^_"):
                raise ValueError("unconverted script")
        elif any(n.tag != M+"r" for n in b):
            raise ValueError("expected linear math runs")
        a[:], b[:] = [], []
    compare_rest(before, after)


def check(before, after, expected, args=(1,)):
    insert, wanted, rules = expected
    index = int(args[0])
    after = deepcopy(after)
    items = list(after.iter(W+"p" if insert else M+"oMath"))
    if not 1 <= index <= len(items):
        raise ValueError("invalid equation anchor")
    anchor = items[index-1]
    if insert:
        block = anchor.getnext()
        if (block is None or block.tag != W+"p" or len(block) != 1 or block[0].tag != M+"oMathPara"
                or len(block[0]) != 1 or block[0][0].tag != M+"oMath"):
            raise ValueError("expected display math immediately after the anchor")
        suffix = list(block[0][0])
        block.getparent().remove(block)
    else:
        old = list(before.iter(M+"oMath"))
        if len(old) != len(items) or len(old[index-1]) >= len(anchor):
            raise ValueError("expected an addition to the selected equation")
        suffix = list(anchor)[len(old[index-1]):]
        del anchor[len(old[index-1]):]
    if before is not None:
        compare_rest(before, after)
    actual = expression(suffix)
    if actual != wanted:
        raise ValueError(f"wrong equation operands: expected {wanted!r}, got {actual!r}")
    added = ET.Element(M+"oMath")
    added.extend(suffix)
    for operator in added.iter(M+"nary", M+"rad"):
        for role in (("deg",) if operator.tag == M+"rad" else ("sub", "sup")):
            flag = operator.find(operator.tag+"Pr/"+M+role+"Hide")
            if enabled(flag) and expression(operator.find(M+role)):
                raise ValueError("hidden equation operand")
    for rule in rules:
        name, sep, value = rule.partition("=")
        nodes = added.findall(".//"+("/".join(M+x for x in name.split("/"))))
        if not nodes or sep and not any(q.get(M+"val") == value for q in nodes):
            raise ValueError("missing native math property "+rule)
