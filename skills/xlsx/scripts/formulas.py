"""Write ordinary formulas in existing XLSX cells. Never infer formulas from text input."""
from math import isfinite
import re

from lxml import etree as ET
from openpyxl.formula.tokenizer import Tokenizer, TokenizerError

from format_checks import X, bounds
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


def expression(value, sheets, *, exclude=None):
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
                if exclude and left <= exclude[0] <= right and top <= exclude[1] <= bottom:
                    raise ValueError("edited cell is a formula input")
            elif token.subtype == "NUMBER" and not isfinite(float(text)):
                raise ValueError("invalid numeric literal")
            elif token.subtype not in ("NUMBER", "LOGICAL", "TEXT"):
                raise ValueError("unsupported formula operand")
            operand = False
        elif kind in ("FUNC", "PAREN") and token.subtype == "OPEN" and operand:
            name = text[:-1].upper()
            if kind == "FUNC" and name not in ARITY:
                raise ValueError("unsupported formula function: "+name)
            if exclude and kind == "FUNC" and name not in EXPLICIT_INPUTS:
                raise ValueError("cannot prove formula inputs")
            if len(stack) >= 64:
                raise ValueError("formula nesting too deep")
            stack.append((name, 1))
        elif kind in ("FUNC", "PAREN") and token.subtype == "CLOSE" and stack:
            name, count = stack.pop()
            if operand and (last != "OPEN" or not name):
                raise ValueError("missing formula operand")
            if name:
                low, high = ARITY[name]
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


def reusable_formula_count(root, sheets, values):
    """Count cached ordinary formulas independent of one text correction."""
    if root.find(".//"+X+"f") is None:
        return 0
    if len(values) != 1:
        return None
    (key, value), = values.items()
    if not isinstance(value, str):
        return None
    point = bounds(key)[:2]
    for count, node in enumerate(root.iter(X+"f"), 1):
        cell = node.getparent()
        kind = cell.get("t", "n")
        cache = cell.find(X+"v")
        if (node.get("t", "normal") != "normal" or set(node.attrib)-{"t"} or cell.get("cm") or cell.get("vm")
                or kind not in ("n", "str", "b") or cache is None or (not cache.text and kind != "str")):
            return None
        try:
            expression("="+(node.text or ""), sheets, exclude=point)
        except ValueError:
            return None
    return count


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
