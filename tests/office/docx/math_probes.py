"""Math checks on native OMML. Text alone cannot distinguish a fraction from two adjacent letters."""
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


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
    math(168, r"A=\pi r^2", "A=πr2", "sSup", insert=True)
    math(169, "a^2+b^2=c^2", "a2+b2=c2", "sSup:3", insert=True)
    math(343, r"\boxed{a^2=b^2+c^2}", "a2=b2+c2", "borderBox", "sSup:3")
    for n, cmd, mark in [(344, "dot", "\u0307"), (345, "ddot", "\u0308"), (347, "hat", "\u0302"),
                         (350, "vec", "\u20d7")]:
        math(n, "\\"+cmd+"{a}", "a", "acc", "chr="+mark)
    math(346, r"\overbrace{a+b}^x", "a+bx", "limUpp", "groupChr", "chr=⏞")
    math(348, r"\overline{a}", "a", "bar", "pos=top")
    math(349, r"\overbrace{n}", "n", "groupChr", "chr=⏞")
    for n, tex, delimiters in [
        (351, r"\left\langle a\right\rangle", "⟨⟩"), (352, r"\left\{a\right\}", "{}"),
        (353, r"\left(a\right.", "("), (354, r"\left(a\right)", "()"), (356, r"\left[a\right]", "[]")
    ]:
        math(n, tex, "a", "d", "begChr="+delimiters[0], "endChr="+delimiters[1:])
    math(355, r"\left(a\middle|b\right)", "ab", "d", "begChr=(", "sepChr=|", "endChr=)")
    math(357, r"\frac{a}{b}", "ab", "f", "type=noBar", "num~a", "den~b", fraction="noBar")
    math(358, r"\begin{cases}a\\b\\c\end{cases}", "abc", "matrix:3x1", "begChr={", "endChr=")
    math(359, r"\frac{dy}{dx}", "dydx", "f", "type=bar", "num~dy", "den~dx")
    math(360, r"\tfrac{a}{b}", "ab", "f", "type=lin", "num~a", "den~b")
    math(361, r"\frac{a}{b}", "ab", "f", "type=skw", "num~a", "den~b", fraction="skw")
    math(362, r"\frac{a}{b}", "ab", "box/e/f", "box/e/argPr/argSz=-1", "type=bar", "num~a", "den~b", fraction="small")
    math(363, r"\frac{a}{b}", "ab", "f", "type=bar", "num~a", "den~b")
    for n, name in [(364, "cos"), (366, "sin")]:
        math(n, "\\"+name+" x", name+"x", "sty=p", "func/fName~"+name, "func/e~x")
        math(n+1, "\\"+name+"^{-1}x", name+"−1x", "func/fName/sSup", "sup~−1", "func/e~x")
    for n, op, symbol in [(368, "oint", "∮"), (370, "iint", "∬"), (372, "int", "∫"),
                          (375, "iiint", "∭"), (377, "bigwedge", "⋀"), (379, "sum", "∑"), (383, "bigcup", "⋃")]:
        math(n, "\\"+op+"_{}^{} x", "x", "nary", "chr="+symbol, "subHide=on", "supHide=on")
    for n, tex, op, limits in [(373, r"\int", "∫", "subSup"), (374, r"\int\limits", "∫", "undOvr"),
                                (376, r"\bigcap", "⋂", "undOvr"), (378, r"\prod", "∏", "undOvr"),
                                (382, r"\sum\nolimits", "∑", "subSup")]:
        math(n, tex+"_0^1 x", "01x", "nary", "chr="+op, "limLoc="+limits, "sub~0", "sup~1")
    math(369, r"\mathrm{d}\theta", "dθ", "sty=p")
    math(371, r"\mathrm{d}x", "dx", "sty=p")
    math(380, r"\sum_{i=0}^{n}x", "i=0nx", "nary", "chr=∑", "sub~i=0", "sup~n")
    math(381, r"\sum_0 x", "0x", "nary", "chr=∑", "sub~0", "supHide=on")
    math(384, r"\lim_{x\to0} x", "limx→0x", "func/fName/limLow", "lim~x→0", "func/e~x")
    math(385, r"\ln x", "lnx", "sty=p", "func/fName~ln", "func/e~x")
    math(386, r"\log_2 x", "log2x", "func/fName/sSub", "sub~2", "func/e~x")
    math(387, r"\log x", "logx", "sty=p", "func/fName~log", "func/e~x")
    for n, op in [(388, "max"), (389, "min")]:
        math(n, "\\"+op+r"_{0\le x\le 1}x", op+"0≤x≤1x", "func/fName/limLow", "lim~0≤x≤1", "func/e~x")
    for n, data, size, tokens in [
        (390, "a&b&c", "1x3", "abc"), (391, r"a&b\\c&d", "2x2", "abcd"),
        (392, r"a&b&c\\d&e&f", "2x3", "abcdef"), (393, r"a\\b\\c", "3x1", "abc"),
        (394, r"1&0\\0&1", "2x2", "1001"),
    ]:
        math(n, r"\begin{matrix}"+data+r"\end{matrix}", tokens, "matrix:"+size)
    math(395, r"\left|\begin{matrix}a&b\\c&d\end{matrix}\right|", "abcd", "matrix:2x2", "begChr=|", "endChr=|")
    math(396, r"\begin{pmatrix}a&b\\c&d\end{pmatrix}", "abcd", "matrix:2x2", "begChr=(", "endChr=)")
    math(397, r"\begin{bmatrix}a_{11}&\cdots&a_{1n}\\\vdots&\ddots&\vdots\\a_{n1}&\cdots&a_{nn}\end{bmatrix}",
         "a11⋯a1n⋮⋱⋮an1⋯ann", "matrix:3x3", "begChr=[", "endChr=]")
    math(398, r"a\mathrel{:=} b", "a:=b", "box")
    math(399, "a≝b", "a≝b")
    for n, tex, position in [(400, r"\xrightarrow{n}", "bot"), (401, r"\xrightarrow[n]{}", "top")]:
        math(n, tex, "n", "box/boxPr/opEmu=1", "groupChr/e~n", "chr=→", "pos="+position, "vertJc="+position)
    math(402, r"\sqrt[3]{a}", "3a", "rad", "deg~3")
    math(403, r"\sqrt{a^2+b^2}", "a2+b2", "rad", "sSup:2")
    math(404, r"\sqrt[n]{a}", "na", "rad", "deg~n")
    math(405, r"\sqrt{a}", "a", "rad", "degHide=on")
    math(406, r"\sqrt[2]{a}", "2a", "rad", "deg~2")
    math(407, "{}_1^n x", "1nx", "sPre", "sub~1", "sup~n")
    math(408, "{}_1^n Y", "1nY", "sPre", "sub~1", "sup~n")
    math(409, "x_i", "xi", "sSub", "sub~i")
    math(410, "x_i^2", "xi2", "sSubSup", "sub~i", "sup~2")
    math(411, "x^2", "x2", "sSup", "sup~2")
    for n, tex, token in [(412, r"\alpha", "α"), (413, r"\infty", "∞"), (414, r"\partial", "∂")]:
        math(n, tex, token)
    for n, tex, tokens, features in [
        (65, r"y=\frac{a}{b}", "y=ab", ["f", "type=bar", "num~a", "den~b"]),
        (66, "x^2+y=z", "x2+y=z", ["sSup", "sup~2"]),
        (67, r"x=\sqrt{a}", "x=a", ["rad", "degHide=on"]),
        (68, "y=x^2", "y=x2", ["sSup", "sup~2"]),
        (85, r"\begin{bmatrix}a&b\\c&d\end{bmatrix}", "abcd", ["matrix:2x2", "begChr=[", "endChr=]"]),
        (86, r"\frac{\int_0^1 x}{b}", "01xb", ["f", "den~b", "num/nary", "sub~0", "sup~1", "chr=∫"]),
    ]:
        math(n, tex, tokens, *features, insert=n < 80, combined=True)


def tokens(obj):
    return "".join(t.text or "" for t in obj.iter(M+"t")).replace("\u200b", "")


def conversion(before, after, expected):
    from lxml import etree as ET
    old = list(before.iter(M+"oMath"))
    new = list(after.iter(M+"oMath"))
    mode, index = expected
    if len(old) != 4 or len(new) != 4:
        raise ValueError("changed equation count")
    for i, (a, b) in enumerate(zip(old, new), 1):
        if index and i != index:
            if ET.tostring(a) != ET.tostring(b):
                raise ValueError("unselected equation changed")
            continue
        if mode in ("normal", "math"):
            if tokens(a) != tokens(b) or any((r.find(M+"rPr/"+M+"nor") is not None) != (mode == "normal")
                                             for r in b.iter(M+"r")):
                raise ValueError("wrong math text format")
            continue
        pro = mode == "professional"
        if tokens(b) != tokens(a).replace("^", "").replace("2", "2" if pro else "^2"):
            raise ValueError("changed expression")
        if pro:
            sup, = b.iter(M+"sSup")
            if tokens(sup.find(M+"e")) != tokens(a)[0] or tokens(sup.find(M+"sup")) != "2":
                raise ValueError("wrong base or exponent")
        elif any(n.tag != M+"r" for n in b):
            raise ValueError("expected linear math runs")


def check(before, after, expected):
    from lxml import etree as ET
    insert, text, rules = expected
    formula, = after.iter(M+"oMath")
    if insert:
        if formula.getparent().tag != M+"oMathPara":
            raise ValueError("expected display math")
        if formula.getparent().getparent().getprevious() is None:
            raise ValueError("equation must follow the anchor")
    else:
        old, = before.iter(M+"oMath")
        if tokens(old) != "y=" or any(ET.tostring(a) != ET.tostring(b) for a, b in zip(old, formula)):
            raise ValueError("original equation changed")
        text = "y="+text
    if tokens(formula) != text:
        raise ValueError("expected equation tokens "+repr(text)+", got "+repr(tokens(formula)))
    for operator in formula.iter(M+"nary"):
        for role in ("sub", "sup"):
            flag = operator.find(M+"naryPr/"+M+role+"Hide")
            if flag is not None and flag.get(M+"val") == "on" and len(operator.find(M+role)):
                raise ValueError("nonempty hidden operator limit")
    for rule in rules:
        if rule.startswith("matrix:"):
            rows, cols = map(int, rule[7:].split("x"))
            matrix, = formula.iter(M+"m")
            parts = matrix.findall(M+"mr")
            if len(parts) != rows or any(len(r.findall(M+"e")) != cols for r in parts):
                raise ValueError("wrong matrix dimensions")
            continue
        name, content, wanted = rule.partition("~")
        name, sep, value = name.partition("=")
        name, count, n = name.partition(":")
        nodes = formula.findall(".//"+("/".join(M+x for x in name.split("/"))))
        if (not nodes or sep and not any(q.get(M+"val") == value for q in nodes)
                or count and len(nodes) != int(n) or content and not any(tokens(q) == wanted for q in nodes)):
            raise ValueError("missing native math property "+rule)
