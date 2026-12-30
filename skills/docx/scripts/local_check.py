"""Read back selected paragraphs and their neighbors without paginating the document."""
from collections import Counter
from copy import deepcopy

from lxml import etree as ET

from format_checks import preserves_space, unpreserved_space
from formatting import ALIGN, W14, format_run, units
from review import EDITS, SPACE, VISIBLE, W, describe, final_text, replacement_indices, text, token


def canonical(node):
    return ET.tostring(node, method="c14n", exclusive=True) if node is not None else None


def format_signature(node):
    # A detached run can serialize the very same expanded name as ns0 instead of w14.
    if node is not None:
        attrs = dict(node.items())
        if node.tag in {W+"b", W+"bCs", W+"i", W+"iCs", W+"strike"}:
            value = attrs.get(W+"val", "1")
            if value in ("1", "true", "on", "0", "false", "off"):
                attrs[W+"val"] = "1" if value in ("1", "true", "on") else "0"
        return node.tag, tuple(sorted(attrs.items())), node.text, tuple(format_signature(c) for c in node)


def visible(p):
    return final_text(describe(p, False, search=True))


def windows(root, targets):
    """Select each unchanged neighbor once. Each note and text box has its own text flow."""
    previous, selected, neighbors = {}, {}, {}
    pending = set()
    for n, p in enumerate(root.iter(W+"p"), 1):
        scope = next(p.iterancestors(W+"txbxContent", W+"footnote", W+"endnote"), root)
        if n in targets:
            selected[n] = p
            if scope in previous and scope not in pending:
                k, earlier = previous[scope]
                neighbors[k] = canonical(earlier)
            pending.add(scope)
        elif scope in pending:
            neighbors[n] = canonical(p)
            pending.remove(scope)
            if len(selected) == len(targets) and not pending:
                break
        previous[scope] = n, p
    if len(selected) != len(targets):
        raise ValueError("paragraph out of range")
    return selected, neighbors


def replacements(value, edits):
    """Use original positions even when one replacement creates another search string."""
    plan = []
    for edit in edits:
        start = value.find(edit.old)
        if not edit.old or start < 0 or start != value.rfind(edit.old):
            raise ValueError(f"paragraph {edit.paragraph}: search text must occur exactly once")
        if edit.old == edit.new or any(c in edit.new for c in "\r\n\t"):
            raise ValueError(f"paragraph {edit.paragraph}: provide distinct inline text")
        plan.append((start, edit))
    plan.sort(key=lambda pair: pair[0])
    end = 0
    for start, edit in plan:
        if start < end:
            raise ValueError(f"paragraph {edit.paragraph}: overlapping selections")
        end = start + len(edit.old)
    return plan


def contents(p, added=()):
    """Align run properties and protected objects with the final text, ignoring run splits."""
    runs, anchors = [], []
    def length(item):
        return sum(len(token(t)) for t in item.iter(*VISIBLE)
                   if next(t.iterancestors(W+"p"), None) is p and
                   next(t.iterancestors(W+"del", W+"moveFrom"), None) is None)
    def read(node):
        if node in added:
            if node.tag == W+"ins":
                for child in node:
                    read(child)
        elif node.tag == W+"ins":
            anchors.append((len(runs), canonical(node)))
            for child in node:
                read(child)
        elif node.tag in (W+"del", W+"moveFrom"):
            anchors.append((len(runs), canonical(node)))
        elif node.tag == W+"pPr":
            return
        elif node.tag == W+"r":
            for child in node:
                if child.tag == W+"rPr":
                    continue
                if child.tag != W+"t":
                    anchors.append((len(runs), canonical(child)))
                elif unpreserved_space(child):
                    anchors.append((len(runs), ("unpreserved space", child.text)))
                runs.extend([node]*length(child))
        else:
            anchors.append((len(runs), canonical(node)))
            runs.extend([None]*length(node))
    for item in p:
        read(item)
    return runs, anchors


def bounds(source, wanted):
    i = 0
    while i < min(len(source), len(wanted)) and source[i] == wanted[i]:
        i += 1
    j, k = len(source), len(wanted)
    while min(j, k) > i and source[j-1] == wanted[k-1]:
        j, k = j-1, k-1
    return i, j, k


def supported_paragraph(args):
    return not (args.style or args.inherit_size or args.list_level or args.outline_level or args.border)


def paragraph_props(p, q, args):
    """Check the ordinary direct paragraph attributes used in local edits."""
    checks = []
    for key, prop, attr, scale in [("left_pt", "ind", "left", 20), ("hanging_pt", "ind", "hanging", 20),
                                    ("first_line_chars", "ind", "firstLineChars", 100),
                                    ("line", "spacing", "line", 240), ("line_pt", "spacing", "line", 20),
                                    ("before", "spacing", "before", 20), ("after", "spacing", "after", 20)]:
        value = getattr(args, key)
        if value is not None:
            checks.append((prop, attr, str(units(value, scale, 1584))))
    if args.line or args.line_pt:
        checks.append(("spacing", "lineRule", "auto" if args.line else "exact"))
    if args.align:
        checks.append(("jc", "val", ALIGN[args.align]))
    for key, prop in [("keep_next", "keepNext"), ("page_break_before", "pageBreakBefore")]:
        if getattr(args, key) is not None:
            checks.append((prop, "val", str(int(getattr(args, key)))))
    if not checks or not supported_paragraph(args):
        raise ValueError("use inspect for paragraph style, size inheritance, numbering, outline or borders")
    permitted = set()
    for name, attr, wanted in checks:
        node = q.find(W+"pPr/"+W+name)
        if node is None or node.get(W+attr) != wanted:
            raise ValueError("unexpected paragraph property "+name+"@"+attr)
        permitted.add((name, attr))
        if name == "spacing" and attr in ("before", "after"):
            if W+attr+"Lines" in node.attrib or node.get(W+attr+"Autospacing", "0") not in ("0", "false", "off"):
                raise ValueError("automatic paragraph spacing overrides requested value")
            permitted.update((name, attr+suffix) for suffix in ("Lines", "Autospacing"))
        if name == "ind":
            also = (("leftChars", "start", "startChars") if attr == "left" else
                    ("firstLine", "firstLineChars", "hanging", "hangingChars"))
            for key in also:
                if key != attr and W+key in node.attrib:
                    raise ValueError("conflicting indentation")
                permitted.add((name, key))
    def rest(p):
        pr = deepcopy(p.find(W+"pPr"))
        if pr is None:
            return None
        for tag, attr in permitted:
            n = pr.find(W+tag)
            if n is not None:
                n.attrib.pop(W+attr, None)
                if not len(n) and not n.attrib:
                    pr.remove(n)
        return canonical(pr) if len(pr) or pr.attrib else None
    if rest(p) != rest(q):
        raise ValueError("unrequested paragraph property changed")


def direct(run, args):
    """Check frequent user-specified values separately from the expected run projection."""
    for key, name in (("bold", "b"), ("italic", "i"), ("strike", "strike")):
        value = getattr(args, key)
        if value is not None:
            style = run.find(W+"rPr/"+W+name)
            if style is None or (style.get(W+"val", "1") in ("true", "on", "1")) != value:
                raise ValueError("unexpected direct format "+key)
    for key, tag, attr in (("font", "rFonts", "ascii"), ("font", "rFonts", "hAnsi"),
                           ("east_asia", "rFonts", "eastAsia"), ("color", "color", "val"),
                           ("underline", "u", "val"), ("underline_color", "u", "color"),
                           ("highlight", "highlight", "val"), ("script", "vertAlign", "val"), ("size", "sz", "val")):
        value = getattr(args, key)
        if value is None:
            continue
        if key == "size":
            value = str(units(value, 2, 1638))
        if key in ("color", "underline_color"):
            value = value.upper()
        node = run.find(W+"rPr/"+W+tag)
        if (node is None or node.get(W+attr) != value or W+attr+"Theme" in node.attrib
                or key in ("color", "underline_color") and W+"themeColor" in node.attrib
                or key == "color" and run.find(W+"rPr/"+W14+"textFill") is not None and not args.gradient):
            raise ValueError("unexpected direct format "+key)


def revisions(p, q, edits, seen):
    old = Counter(canonical(n) for n in p.iter(*EDITS))
    added, nodes = [], []
    for node in q.iter(*EDITS):
        key = canonical(node)
        if old[key]:
            old[key] -= 1
        else:
            nodes.append(node)
            added.append((node.tag, node.get(W+"author"), text(node)))
    wanted = []
    for edit in edits:
        if edit.action in ("insert", "replace") and edit.author:
            if edit.action == "replace":
                wanted.append((W+"del", edit.author, edit.old))
            if edit.new:
                wanted.append((W+"ins", edit.author, edit.new))
    args = edits[0]
    explicit = args.action != "inspect" or getattr(args, "expect_text", None) is None
    if any(old.values()) or (explicit and added != wanted) or any(
            n.getparent() is not q or n.tag not in (W+"ins", W+"del") for n in nodes):
        raise ValueError("missing, unexpected or modified local revision")
    for node in nodes:
        rid = node.get(W+"id", "")
        if not rid.isascii() or not rid.isdecimal() or int(rid) in seen:
            raise ValueError("missing, invalid or duplicate local revision ID")
        seen.add(int(rid))
        wrong = W+"t" if node.tag == W+"del" else W+"delText"
        if next(node.iter(wrong), None) is not None:
            raise ValueError("incorrect text markup in local revision")
    return nodes


def undo(q, added):
    """Reconstruct the local pre-edit view without invoking the editor's reject command."""
    old = deepcopy(q)
    if SPACE not in old.attrib and preserves_space(q):
        old.set(SPACE, "preserve")
    for n in reversed(added):
        rev = old[q.index(n)]
        if rev.tag == W+"del":
            for mark in rev.iter(W+"delText"):
                mark.tag = W+"t"
            for child in list(rev):
                rev.addprevious(child)
        old.remove(rev)
    return old


def compare(before, after, args):
    return compare_groups(before, after, {args.paragraph: [args]})


def compare_groups(before, after, groups):
    original, left = windows(before, groups)
    saved, right = windows(after, groups)
    for n in sorted(left.keys() | right.keys()):
        if left.get(n) != right.get(n):
            raise ValueError(f"neighbor paragraph {n} changed")
    seen = {int(rid) for p in original.values() for rev in p.iter(*EDITS)
            if (rid := rev.get(W+"id", "")).isdecimal()}
    for n, edits in groups.items():
        compare_paragraph(original[n], saved[n], edits, seen)
    return sorted(right)


def compare_paragraph(p, q, edits, seen):
    args = edits[0]
    action = args.action
    old = visible(p)
    expected = getattr(args, "expect_text", None)
    if expected is None:
        expected = old
    match = getattr(args, "match", None) if action == "inspect" else getattr(args, "old", None)
    if action == "replace":
        plan = replacements(old, edits)
        edits = [edit for _, edit in plan]
        spans = [(start, start+len(edit.old), edit.new) for start, edit in plan]
        pieces = []
        cursor = 0
        for start, stop, replacement in spans:
            pieces.extend((old[cursor:start], replacement))
            cursor = stop
        expected = "".join(pieces)+old[cursor:]
    elif match is not None:
        i = old.find(match)
        if i < 0 or i != old.rfind(match):
            raise ValueError("the expected selection is missing or ambiguous")
        j = i+len(match)
        if action == "insert":
            expected = old[:j]+args.new+old[j:]
        k = j+len(expected)-len(old)
    else:
        i, j, k = bounds(old, expected)
    if action != "replace":
        spans = [(i, j, expected[i:k])]
    start, stop, value = spans[0]
    selection = range(start, start+len(value))
    if visible(q) != expected:
        raise ValueError(f"paragraph {args.paragraph} text differs from expectation")
    if p.attrib != q.attrib:
        raise ValueError("paragraph identity or attributes changed")
    added = revisions(p, q, edits, seen)
    a, markers = contents(p)
    b, current = contents(q, added)
    if len(a) != len(old) or len(b) != len(expected):
        raise ValueError("complex inline content needs inspection")
    def retained_marker(before, current):
        pos, sig = before
        if action == "inspect" and selection.start == stop == pos and old != expected:
            # A plain expected string cannot specify which side of a closing bookmark was edited.
            return current in ((pos, sig), (selection.stop, sig))
        offset = sum(len(value)-(stop-start) for start, stop, value in spans if pos > start)
        return current == (pos+offset, sig)
    if len(markers) != len(current) or not all(map(retained_marker, markers, current)):
        raise ValueError("anchor or protected object changed")
    if added:
        restored = undo(q, added)
        original, retained = contents(restored)
        def signature(r):
            return None if r is None else (dict(r.items()), format_signature(r.find(W+"rPr")))
        if (visible(restored) != old or retained != markers
                or [signature(r) for r in original] != [signature(r) for r in a]):
            raise ValueError("reversing local revisions did not restore the original text and formatting")
    if action == "paragraph":
        paragraph_props(p, q, args)
    elif action != "inspect" or match is not None or old != expected:
        if canonical(p.find(W+"pPr")) != canonical(q.find(W+"pPr")):
            raise ValueError("unexpected paragraph formatting change")
    else:
        return  # Only report formatting when no appearance was requested.
    def mapping():
        cursor = 0
        for start, stop, value in spans:
            yield from range(cursor, start)
            if stop > start:
                for offset in replacement_indices(old[start:stop], value):
                    yield start+offset
            else:
                yield from [None]*len(value)
            cursor = stop
        yield from range(cursor, len(a))
    selected = action == "format" or action == "inspect" and match is not None
    cache = {}
    def properties(r, edit=False):
        if r is None:
            return None
        if (r, edit) not in cache:
            node = format_run(deepcopy(r), args) if edit else r
            cache[r, edit] = (tuple(sorted(node.items())), format_signature(node.find(W+"rPr")))
        return cache[r, edit]
    checked = set()
    for n, index in enumerate(mapping()):
        if index is None:
            continue
        change = selected and n in selection
        if (change and a[index] is None) or properties(a[index], change) != properties(b[n]):
            raise ValueError(f"unexpected direct format at character {n+1}")
        if change and b[n] not in checked:
            direct(b[n], args)
            checked.add(b[n])
