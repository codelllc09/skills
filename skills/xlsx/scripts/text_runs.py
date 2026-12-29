"""Read direct rich-text properties and edit one unambiguous run in a private copy."""
from copy import deepcopy
from os.path import commonprefix
import re

X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def shared_item(strings, index):
    if not index or not index.isdecimal():
        raise ValueError("unknown shared string")
    try:
        item = strings[int(index)]
    except (IndexError, OverflowError) as exc:
        raise ValueError("unknown shared string") from exc
    if item.tag != X+"si":
        raise ValueError("invalid shared string entry")
    return item


def describe_text(item):
    runs = []
    for run in item.findall(X+"r"):
        entry = {"text": run.findtext(X+"t", "")}
        style = run.find(X+"rPr")
        if style is not None:
            for prop in style.iterchildren("*"):
                tag = prop.tag.removeprefix(X)
                if tag in ("b", "i", "strike"):
                    name = {"b": "bold", "i": "italic", "strike": "strike"}[tag]
                    entry[name] = prop.get("val", "1") not in ("0", "false")
                elif tag in ("color", "sz", "rFont", "u", "vertAlign"):
                    entry[tag] = dict(prop.attrib)
        runs.append(entry)
    if runs:
        return dict(value="".join(r["text"] for r in runs), runs=runs)
    return dict(value=item.findtext(X+"t", ""))


def edit_run(item, value):
    if not isinstance(value, str) or not value or len(value) > 32767:
        raise ValueError("rich text requires a nonempty text replacement within the cell limit")
    inline = deepcopy(item)
    inline.tag = X+"is"
    for run in inline:
        if (run.tag != X+"r" or len(run.findall(X+"t")) != 1 or not run.findtext(X+"t")
                or any(child.tag not in (X+"rPr", X+"t") for child in run)):
            raise ValueError("unsupported rich text structure")
    texts = [run.find(X+"t") for run in inline]
    old = "".join(t.text for t in texts)
    if old == value:
        return inline
    if re.search(r"_x[0-9A-Fa-f]{4}_", old) or re.search(r"_x[0-9A-Fa-f]{4}_", value):
        raise ValueError("escaped rich text needs a run-level edit")

    # Repeated text can shift the same insertion or deletion across a boundary.
    # Require every shortest replacement to lie inside a single run.
    prefix = len(commonprefix([old, value]))
    suffix = len(commonprefix([old[::-1], value[::-1]]))
    kept = min(prefix+suffix, len(old), len(value))
    first, last = kept-suffix, len(old)-kept+prefix
    left = 0
    for node in texts:
        right = left+len(node.text)
        if left <= first <= last <= right:
            if kept == len(old) and (first == left > 0 or last == right < len(old)):
                break
            new = value[left:len(value)-len(old)+right]
            if not new:
                break
            node.text = new
            if new != new.strip():
                node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            return inline
        left = right
    raise ValueError("ambiguous rich text edit: keep the change inside one run")
