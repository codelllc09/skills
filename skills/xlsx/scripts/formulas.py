"""Write ordinary formulas in existing XLSX cells. Never infer formulas from text input."""
from collections import Counter
from math import isfinite
import re

from lxml import etree as ET
from openpyxl.formula.tokenizer import Tokenizer, TokenizerError
from openpyxl.formula.translate import Translator, TranslatorError

from format_checks import X, bounds, formula_groups, qualified_shared
from package_io import TYPES, relpath, target, xml

# Only local A1 references and common scalar functions. This does not make an
# untrusted workbook safe to open in a spreadsheet application.
ARITY = {
    name: (low, high)
    for low, high, names in (
        (0, 0, "FALSE TRUE"),
        (1, 1, "ABS COUNTBLANK DAY INT ISBLANK ISERROR ISNUMBER ISTEXT LEN MONTH NOT TRIM VALUE YEAR"),
        (1, 2, "IRR LEFT RIGHT"),
        (1, 255, "AND AVERAGE COUNT COUNTA MAX MIN OR SUM SUMPRODUCT"),
        (2, 2, "COUNTIF IFERROR MOD ROUND ROUNDDOWN ROUNDUP TEXT"),
        (2, 3, "AVERAGEIF DAYS360 FIND IF INDEX MATCH SUMIF"),
        (2, 254, "COUNTIFS"),
        (3, 3, "DATE MID"),
        (3, 4, "VLOOKUP"),
        (3, 255, "AVERAGEIFS SUMIFS"),
    ) for name in names.split()
}
MAIN = "xl/workbook.xml"
# For a local label edit require every input to be explicit. In particular
# SUMIF and AVERAGEIF can extend their last range beyond its written bounds.
EXPLICIT_INPUTS = frozenset("ABS AND AVERAGE COUNT COUNTA COUNTBLANK FALSE IF IFERROR INT ISBLANK "
                            "ISNUMBER ISTEXT LEN MAX MIN NOT OR ROUND ROUNDDOWN ROUNDUP SUM TRUE".split())
# Used only to prove a label is independent of a preserved dynamic formula.
# This does not authorize writing or recalculating these formulas.
SPILL_INPUTS = {
    "_XLFN._XLWS.FILTER": (2, 3), "_XLFN._XLWS.SORT": (1, 4), "_XLFN.SORTBY": (2, 255),
    "_XLFN.SEQUENCE": (1, 4), "_XLFN.UNIQUE": (1, 3), "_XLFN.ANCHORARRAY": (1, 1),
    "ROWS": (1, 1), "COLUMNS": (1, 1), "TRANSPOSE": (1, 1),
}
PROOF_INPUTS = {**SPILL_INPUTS, "SUBTOTAL": (2, 255)}


def expression(value, sheets, *, owner=None, exclude=None, delta=None, spill=False):
    if not isinstance(value, str) or not value.startswith("=") or not 1 < len(value) <= 8193:
        raise ValueError("supply an ordinary formula starting with =")
    try:
        tokens = Tokenizer(value).items
    except (TokenizerError, IndexError) as exc:
        raise ValueError("malformed formula") from exc
    stack = []
    operand = True
    last = None
    for token in tokens:
        kind, text = token.type, token.value
        if kind == "WHITE-SPACE":
            continue
        if kind == "OPERAND" and operand:
            if token.subtype == "RANGE":
                name, sep, ref = text.rpartition("!")
                if name.startswith("'") and name.endswith("'"):
                    name = name[1:-1].replace("''", "'")
                if sep and name not in sheets:
                    raise ValueError("expected a local worksheet reference")
                if not re.fullmatch(r"\$?[A-Za-z]{1,3}\$?[1-9]\d{0,6}(:\$?[A-Za-z]{1,3}\$?[1-9]\d{0,6})?", ref):
                    raise ValueError("expected a local A1 reference")
                left, top, right, bottom = bounds(ref)
                if delta:
                    # From a top-left leader, relative references only move down
                    # and right. The opposite corner bounds all followers.
                    _, _, right, bottom = bounds(Translator.translate_range(ref, *delta))
                if exclude and (name if sep else owner) == exclude[0]:
                    if left <= exclude[1] <= right and top <= exclude[2] <= bottom:
                        raise ValueError("edited cell is a formula input")
            elif token.subtype == "NUMBER" and not isfinite(float(text)):
                raise ValueError("invalid numeric literal")
            elif token.subtype not in ("NUMBER", "LOGICAL", "TEXT"):
                raise ValueError("unsupported formula operand")
            operand = False
        elif kind in ("FUNC", "PAREN") and token.subtype == "OPEN" and operand:
            name = text[:-1].upper()
            explicit = exclude is not None and (name == "SUBTOTAL" or spill and name in SPILL_INPUTS)
            if kind == "FUNC" and name not in ARITY and not explicit:
                raise ValueError("unsupported formula function: "+name)
            if exclude and kind == "FUNC" and name not in EXPLICIT_INPUTS and not explicit:
                raise ValueError("cannot prove formula inputs")
            if len(stack) >= 64:
                raise ValueError("formula nesting too deep")
            stack.append((name, 1))
        elif kind in ("FUNC", "PAREN") and token.subtype == "CLOSE" and stack:
            name, count = stack.pop()
            if operand and (last != "OPEN" or not name):
                raise ValueError("missing formula operand")
            if name:
                low, high = ARITY[name] if name in ARITY else PROOF_INPUTS[name]
                count = 0 if operand else count
                if not low <= count <= high or name in ("COUNTIFS", "SUMIFS", "AVERAGEIFS") and (count-low) % 2:
                    raise ValueError("invalid argument count for "+name)
            operand = False
        elif kind == "SEP" and text == "," and stack and stack[-1][0] and not operand:
            name, count = stack[-1]
            stack[-1] = (name, count+1)
            operand = True
        elif kind == "OPERATOR-INFIX" and not operand and text != ",":
            operand = True
        elif not (kind == "OPERATOR-PREFIX" and operand or kind == "OPERATOR-POSTFIX" and not operand):
            raise ValueError("unsupported or malformed formula")
        last = token.subtype
    if operand or stack:
        raise ValueError("incomplete formula")
    return value[1:]


def reusable_formula_count(nodes, sheets, owner, exclude, anchors=(), tables=None):
    """Return None if a cached formula might depend on the edited cell."""
    groups = {}
    count = 0
    for count, node in enumerate(nodes, 1):
        cell = node.getparent()
        kind = cell.get("t", "n")
        cache = cell.find(X+"v")
        spill = cell.get("r") in anchors
        if (not exclude or (cell.get("cm") and not spill) or cell.get("vm")
                or kind not in ("n", "str", "b") or cache is None or (not cache.text and kind != "str")):
            return None
        delta = None
        if spill:
            if node.get("t") != "array" or set(node.attrib)-{"t", "ref", "aca"}:
                return None
        elif node.get("t") == "shared":
            group = node.get("si", "")
            if not group.isdecimal() or set(node.attrib)-{"t", "si", "ref"}:
                return None
            x, y, _, _ = bounds(cell.get("r", ""))
            if not node.text:
                if group not in groups or "ref" in node.attrib:
                    return None
                left, top, right, bottom = groups[group]
                if not (left <= x <= right and top <= y <= bottom):
                    return None
                continue
            if group in groups or not node.get("ref") or qualified_shared(node):
                return None
            groups[group] = bounds(node.get("ref"))
            left, top, right, bottom = groups[group]
            if (x, y) != (left, top):
                return None
            delta = (bottom-top, right-left)
        elif node.get("t", "normal") != "normal" or set(node.attrib)-{"t"}:
            return None
        try:
            text = node.text or ""
            if tables and "[" in text:
                if delta is not None:
                    return None
                text = tables.inputs(text, owner, cell.get("r", ""))
            expression("="+text, sheets, owner=owner, exclude=exclude, delta=delta, spill=spill)
        except (ValueError, TranslatorError):
            return None
    return count


def repair_shared(book, sheets):
    """Expand only complete groups with sheet-qualified A1 references."""
    parts = {}
    for name, (path, _) in sheets.items():
        root = xml(book, path)
        leaders = [node for node in root.iter(X+"f") if qualified_shared(node)]
        if not leaders:
            continue
        if root.find(X+"sheetProtection") is not None:
            raise ValueError(f"{name}: protected worksheet")
        groups = formula_groups(root, allow_qualified=True)
        translators = {}
        for node in leaders:
            key, addr = node.get("si"), node.getparent().get("r")
            if bounds(addr)[:2] != groups[key][:2]:
                raise ValueError(f"{name}!{addr}: expected a top-left shared formula leader")
            expression("="+node.text, sheets)
            translators[key] = Translator("="+node.text, origin=addr)
        counts, seen = Counter(), set()
        for cell in root.iter(X+"c"):
            addr = cell.get("r", "")
            if not re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]*", addr) or addr in seen or len(cell.findall(X+"f")) > 1:
                raise ValueError(f"{name}!{addr}: ambiguous cell")
            seen.add(addr)
            node = cell.find(X+"f")
            if node is None or node.get("t") != "shared":
                continue
            key = node.get("si")
            counts[key] += 1
            if key not in translators:
                continue
            if (not key.isdecimal() or cell.get("cm") or cell.get("vm") or len(node)
                    or set(node.attrib)-{"t", "si", "ref"} or (not node.text and "ref" in node.attrib)):
                raise ValueError(f"{name}!{addr}: unsupported shared formula metadata")
            try:
                node.text = expression(translators[key].translate_formula(dest=addr), sheets)
            except TranslatorError as exc:
                raise ValueError(f"{name}!{addr}: invalid translated reference") from exc
            node.attrib.clear()
        for key, (left, top, right, bottom) in groups.items():
            if counts[key] != (right-left+1)*(bottom-top+1):
                raise ValueError(f"{name}: incomplete shared formula group {key}")
        parts[path] = root
    if not parts:
        raise ValueError("no sheet-qualified shared formula to repair")
    return parts


def replace(cell, value, sheets, replace_values):
    old = cell.find(X+"f")
    if old is not None and (len(cell.findall(X+"f")) != 1 or old.get("t", "normal") != "normal"
                            or old.get("si") or old.get("ref")):
        raise ValueError("cannot replace a grouped formula")
    if cell.get("vm") or cell.get("cm") or cell.find(X+"is/"+X+"r") is not None:
        raise ValueError("unsupported rich or metadata-bearing cell")
    if old is None and not replace_values and (cell.findtext(X+"v") or cell.find(X+"is") is not None):
        raise ValueError("refusing to replace an input value without --replace-values")
    formula = ET.Element(X+"f")
    formula.text = expression(value, sheets)
    for node in cell.findall(X+"f")+cell.findall(X+"v")+cell.findall(X+"is"):
        cell.remove(node)
    cell.attrib.pop("t", None)
    cell.insert(0, formula)


def fill_blanks(root, missing, sheets):
    """Insert omitted cell elements only in existing, unambiguous template rows."""
    dim = root.find(X+"dimension")
    if dim is None:
        raise ValueError("template has no declared range")
    left, top, right, bottom = bounds(dim.get("ref", ""))
    pending = {}
    for key, value in missing.items():
        x, y, _, _ = bounds(key)
        if not (left <= x <= right and top <= y <= bottom):
            raise ValueError(f"{key}: outside the template range")
        pending.setdefault(y, {})[x] = (key, value)
    seen = set()
    for row in root.findall(X+"sheetData/"+X+"row"):
        y = int(row.get("r", "0"))
        if y not in pending:
            continue
        if y in seen:
            raise ValueError(f"duplicate template row {y}")
        seen.add(y)
        cells = {}
        for cell in row.findall(X+"c"):
            x, row_id, _, _ = bounds(cell.get("r", ""))
            if row_id != y or x in cells or x in pending[y]:
                raise ValueError(f"ambiguous cells in row {y}")
            cells[x] = cell
        for x, (key, value) in pending[y].items():
            cell = ET.Element(X+"c", r=key)
            replace(cell, value, sheets, False)
            cells[x] = cell
        row[:] = [cells[x] for x in sorted(cells)] + [node for node in row if node.tag != X+"c"]
        row.attrib.pop("spans", None)
    if seen != pending.keys():
        raise ValueError("cannot insert missing template rows")


def drop_chain(book, parts):
    """Discard the obsolete optional calculation chain, including its two package declarations."""
    path = relpath(MAIN)
    rels = xml(book, path)
    chains = [r for r in rels if r.get("Type", "").endswith("/calcChain")]
    if not chains and "xl/calcChain.xml" not in book.namelist():
        return None
    if len(chains) != 1 or chains[0].get("TargetMode") == "External":
        raise ValueError("invalid calculation chain relationship")
    chain = target(MAIN, chains[0].get("Target", ""))
    types = xml(book, TYPES)
    entries = [e for e in types if e.get("PartName") == "/"+chain]
    if (chain not in book.namelist() or len(entries) != 1
            or not entries[0].get("ContentType", "").endswith(".calcChain+xml")
            or relpath(chain) in book.namelist() or xml(book, chain).tag != X+"calcChain"):
        raise ValueError("invalid calculation chain part")
    rels.remove(chains[0])
    types.remove(entries[0])
    parts.update({path: rels, TYPES: types})
    return set(book.namelist())-{chain}
