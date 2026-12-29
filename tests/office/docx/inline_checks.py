"""Compare an inline edit at paragraph and character boundaries, independent of run splitting."""
from copy import deepcopy

from lxml import etree as ET

from probes import W, check_props, require

W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"
APPEARANCE = {W+s for s in ("rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint "
                            "snapToGrid color spacing w kern position sz szCs highlight u effect bdr shd fitText "
                            "vertAlign em eastAsianLayout").split()}
APPEARANCE.update(W14+s for s in ("glow shadow reflection textOutline textFill scene3d props3d ligatures "
                                  "numForm numSpacing stylisticSets cntxtAlts").split())


def canonical(node):
    return ET.tostring(node, method="c14n", exclusive=True)


def units(p):
    """Keep non-text objects at their actual positions, including zero-width anchors."""
    for run in p:
        if run.tag == W+"pPr":
            continue
        if run.tag != W+"r":
            yield "\0", canonical(run), None
            continue
        attrs = tuple(sorted(run.items()))
        props = run.find(W+"rPr")
        require(len(run.findall(W+"rPr")) <= 1, "duplicate run properties")
        for item in run:
            if item.tag == W+"t":
                for c in item.text or "":
                    yield c, attrs, props
            elif item.tag != W+"rPr":
                yield "\0", (attrs, canonical(item)), props


def signature(props, allowed=()):
    out = []
    if props is not None:
        for child in props:
            if child.tag not in allowed:
                out.append(canonical(child))
    return tuple(sorted(out))


def preserved(items):
    return [(char, data, signature(props)) for char, data, props in items]


def permitted(expected):
    tags = {W+key.split("@")[0] for key in expected}
    for key, extra in (("b", "bCs"), ("i", "iCs"), ("sz", "szCs"), ("strike", "dstrike")):
        if W+key in tags:
            tags.add(W+extra)
    if "color" in expected:
        tags.add(W14+"textFill")
    return tags


def check_appearance(prev, props, expected, args, allowed):
    def attributes(rp, tag):
        item = rp.find(W+tag) if rp is not None else None
        return dict(item.items()) if item is not None else {}
    clear = "--clear" in args
    if clear:
        reset = {W+k.split("@")[0] for k, v in expected.items() if v is not None and v is not False}
        require(props is None or not any(c.tag in APPEARANCE-reset for c in props), "uncleared appearance")
    if "color" in expected:
        require(props.find(W14+"textFill") is None, "text fill overrides direct color")
    for tag, key in (("color", "color"), ("shd", "shd@fill"), ("u", "u@color"), ("bdr", "bdr")):
        if key in expected:
            require(not any(a.startswith(W+"theme") for a in attributes(props, tag)), "theme overrides "+tag)
    for tag in ("rFonts", "u"):
        if W+tag not in allowed or not attributes(props, tag):
            continue
        a, b = (attributes(rp, tag) for rp in (prev, props))
        if tag == "rFonts":
            keys = {k.partition("@")[2] for k in expected if k.startswith("rFonts@")}
            require(not any(W+k+"Theme" in b for k in keys), "theme overrides font")
            keys |= {k+"Theme" for k in keys}
        else:
            keys = {"val"} if "--underline" in args else set()
            if "u@color" in expected:
                keys.update(("color", "themeColor", "themeTint", "themeShade"))
        for k in keys:
            a.pop(W+k, None)
            b.pop(W+k, None)
        require(({} if clear else a) == b, "unrequested font or underline attribute changed")
    for name, related in (("sz", "szCs"), ("b", "bCs"), ("i", "iCs")):
        if name in expected and not clear and any(rp is not None and rp.find(W+related) is not None
                                                 for rp in (prev, props)):
            check_props(props, {related: expected[name]})
    if "strike" in expected:
        check_props(props, {"dstrike": False})


def check_inline(before, after, kind, expected, args):
    index = int(args[0]) if args else 1
    old = list(before.iter(W+"p"))
    current = deepcopy(after)
    new = list(current.iter(W+"p"))
    require(1 <= index <= len(old) == len(new), "paragraphs changed")
    p, q = old[index-1], new[index-1]
    left, right = list(units(p)), list(units(q))
    # Restore the original selected paragraph content, then compare the entire containing story.
    saved = [c for c in q if c.tag == W+"pPr"]
    q[:] = saved + [deepcopy(c) for c in p if c.tag != W+"pPr"]
    require(canonical(before) == canonical(current), "paragraph properties or other content changed")
    target, value = expected
    original = "".join(t[0] for t in left)
    start = original.find(target)
    require(target and start >= 0 and start == original.rfind(target), "missing or ambiguous selection")
    end = start+len(target)
    result = target if kind == "run" else value
    stop = start+len(result)
    require("".join(t[0] for t in right) == original[:start]+result+original[end:],
            "replacement or anchor placement differs")
    require(preserved(left[:start]+left[end:]) == preserved(right[:start]+right[stop:]),
            "neighboring characters or anchors changed")
    if kind == "text":
        # Case changes preserve positions. Appended symbols inherit the preceding character.
        source = left[start:end]
        require(all(preserved([item])[0][1:] == preserved([source[min(i, len(source)-1)]])[0][1:]
                    for i, item in enumerate(right[start:stop])), "replacement lost inline formatting")
        return
    allowed = permitted(value)
    if "--clear" in args:
        allowed |= APPEARANCE
    for (_, attr, prev), (_, new_attr, props) in zip(left[start:end], right[start:stop], strict=True):
        check_props(props, value)
        check_appearance(prev, props, value, args, allowed)
        require(attr == new_attr and signature(prev, allowed) == signature(props, allowed),
                "unrequested character formatting changed")
