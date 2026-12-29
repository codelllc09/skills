"""Recognize Excel column selectors without matching strings or unrelated tables."""
import re

from format_checks import X
from table_refs import containing, map_references

# A column token can be plain, current-row, a section of a table, or an
# endpoint of a column range. Unsupported escapes are never edited by guess.
SECTION = r"#(?:This Row|All|Headers|Data|Totals)"
LABEL = r"[^\[\]#'@]+"
COLUMNS = re.compile(
    rf"\[(?:@?(?P<simple>{LABEL})|\[#This Row\],(?P<short>{LABEL})"
    rf"|(?:@|(?:\[{SECTION}\],)*)\[(?P<left>{LABEL})\](?::\[(?P<right>{LABEL})\])?)\]", re.I)


def selectors(text):
    if re.fullmatch(rf"\[{SECTION}\]", text, re.I):
        return []
    match = COLUMNS.fullmatch(text)
    if not match:
        raise ValueError(f"unsupported structured reference: {text}")
    return [(match.start(key), match.end(key)) for key, value in match.groupdict().items() if value]


def split_reference(ref, owner):
    prefix, _, selector = ref.partition("[")
    if prefix and not re.fullmatch(r"[^\W\d][\w.]*", prefix):
        raise ValueError(f"unsupported table qualifier: {prefix}")
    if not prefix and owner is None:
        raise ValueError(f"unresolved table owner: {ref}")
    return (prefix or owner.name).casefold(), "["+selector


def check_references(text, tables, local, address, *, table=None):
    """Audit known selectors only. Unknown grammar does not prove a broken link."""
    errors = []

    def check(ref):
        try:
            owner = table or (containing(local, address) if ref.startswith("[") else None)
            key, body = split_reference(ref, owner)
            spans = selectors(body)
        except ValueError:
            return ref
        if key in tables:
            for left, right in spans:
                if body[left:right].casefold() not in tables[key]:
                    errors.append(f"{address}: unknown table column in {ref}")
        return ref

    try:
        map_references(text, check)
    except ValueError:
        return
    if errors:
        raise ValueError(errors[0])


def check_definitions(sheet, columns):
    for table in sheet.tables.values():
        for node in table.root.iter(X+"calculatedColumnFormula", X+"totalsRowFormula"):
            label = node.getparent().get("name", "")
            check_references(node.text, columns, (), f"{table.name}[{label}]", table=table)
