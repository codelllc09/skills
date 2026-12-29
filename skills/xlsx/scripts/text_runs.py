"""Read direct rich-text properties and edit one unambiguous run in a private copy."""
from copy import deepcopy
from os.path import commonprefix
import re

X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
ESCAPE = re.compile(r"_(?=x[0-9a-fA-F]{4}_)|[\x00-\x08\x0b-\x1f\ufffe\uffff]")
ENCODED = re.compile(r"_x([0-9a-fA-F]{4})_")


def encode_text(value):
    # Escape only the leading underscore. Adjacent codes can share an underscore.
    return ESCAPE.sub(lambda m: f"_x{ord(m[0]):04X}_", value)


def decode_text(value):
    # A second pass would turn a literal identifier into a different string.
    if "_x" not in value:
        return value
    result = ENCODED.sub(lambda m: chr(int(m[1], 16)), value)
    if re.search(r"[\ud800-\udfff]", result):
        result = result.encode("utf-16-le", "surrogatepass").decode("utf-16-le")
    return result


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
        entry = {"text": decode_text(run.findtext(X+"t", ""))}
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
    return dict(value=decode_text(item.findtext(X+"t", "")))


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
    segments = [decode_text(t.text) for t in texts]
    old = "".join(segments)
    if old == value:
        return inline

    # Repeated text can shift the same insertion or deletion across a boundary.
    # Require every shortest replacement to lie inside a single run.
    prefix = len(commonprefix([old, value]))
    suffix = len(commonprefix([old[::-1], value[::-1]]))
    kept = min(prefix+suffix, len(old), len(value))
    first, last = kept-suffix, len(old)-kept+prefix
    left = 0
    for node, segment in zip(texts, segments):
        right = left+len(segment)
        if left <= first <= last <= right:
            if kept == len(old) and (first == left > 0 or last == right < len(old)):
                break
            new = value[left:len(value)-len(old)+right]
            if not new:
                break
            node.text = encode_text(new)
            if new != new.strip():
                node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            return inline
        left = right
    raise ValueError("ambiguous rich text edit: keep the change inside one run")
