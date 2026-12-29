"""Preserve line breaks in the Calc copy and check ambiguous text caches."""
import re

from lxml import etree as ET
from openpyxl.utils.cell import get_column_letter

from format_checks import X
from package_io import xml
from text_runs import ENCODED, decode_text, describe_text, encode_text

INSPECTS_TYPE = re.compile(r"\b(?:ISFORMULA|FORMULATEXT|CELL)\s*\(", re.I)
TABLE = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
OFFICE = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"


def multiline(item):
    if not any(re.search(r"[\r\n]|_x000[aAdD]_", t.text or "") for t in item.iter(X+"t")):
        return None
    text = describe_text(item)["value"]
    return text if "\n" in text or "\r" in text else None


def constant(text):
    # Only quoted fragments and hard-coded character codes. A double quote
    # from an input can never close a literal or introduce a function.
    pieces = re.findall(r'["\r\n]|[^"\r\n]{1,200}', text)
    value = "&".join(f"CHAR({ord(s)})" if s in '"\r\n' else '"'+s+'"' for s in pieces)
    if len(value) > 8192 or len(pieces) > 255 or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", text):
        raise ValueError("complex multiline text needs the original spreadsheet engine")
    return value


class CalcText:
    def __init__(self, book):
        self.used = False
        self.inspects = any(INSPECTS_TYPE.search(n.text or "") for n in xml(book, "xl/workbook.xml").iter(X+"definedName"))
        self.shared = {}
        if "xl/sharedStrings.xml" in book.namelist():
            with book.open("xl/sharedStrings.xml") as stream:
                items = ET.iterparse(stream, events=("end",), tag=X+"si", resolve_entities=False, no_network=True)
                for i, (_, item) in enumerate(items):
                    text = multiline(item)
                    if text is not None:
                        self.shared[str(i)] = text
                    item.clear()
                    while item.getprevious() is not None:
                        del item.getparent()[0]

    def prepare(self, root):
        # Calc 26.8.3 strips CR/LF when a formula reads a multiline input
        # cell, but retains them when the same string is a calculated value.
        for cell in root.iter(X+"c"):
            formula = cell.find(X+"f")
            if formula is not None:
                if INSPECTS_TYPE.search(formula.text or ""):
                    self.inspects = True
                continue
            if cell.get("t") == "s":
                text = self.shared.get(cell.findtext(X+"v"))
            elif cell.get("t") == "inlineStr" and cell.find(X+"is") is not None:
                text = multiline(cell.find(X+"is"))
            else:
                continue
            if text is None:
                continue
            if cell.get("cm") or cell.get("vm"):
                raise ValueError("multiline cell metadata needs the original spreadsheet engine")
            for child in cell.findall(X+"is")+cell.findall(X+"v"):
                cell.remove(child)
            cell.attrib.pop("t")
            temp = ET.Element(X+"f")
            temp.text = constant(text)
            cell.insert(0, temp)
            self.used = True
        if self.used and self.inspects:
            raise ValueError("formulas inspecting multiline cell types need the original spreadsheet engine")


def escaped_results(path):
    """Read only ambiguous formula strings from a temporary flat ODF export."""
    values, rows = {}, {}
    for _, row in ET.iterparse(path, tag=TABLE+"table-row", events=("end",), resolve_entities=False, no_network=True):
        table = next(row.iterancestors(TABLE+"table"), None)
        if table is None:
            raise ValueError("missing sheet in calculation output")
        name = table.get(TABLE+"name")
        y = rows.get(name, 1)
        height = int(row.get(TABLE+"number-rows-repeated", "1"))
        rows[name] = y+height
        x = 1
        for cell in row.iterchildren(TABLE+"table-cell", TABLE+"covered-table-cell"):
            width = int(cell.get(TABLE+"number-columns-repeated", "1"))
            text = cell.get(OFFICE+"string-value", "")
            if (height == width == 1 and cell.get(TABLE+"formula") and
                    ("_x" in text or "_X" in text) and x <= 16384 and y <= 1048576):
                key = name, get_column_letter(x)+str(y)
                if key in values:
                    raise ValueError("duplicate text result in calculation output")
                values[key] = text
            x += width
        row.clear()
        while row.getprevious() is not None:
            del row.getparent()[0]
    return values


def excel_result(text, sheet, address, lookup):
    # Overlapping Excel escapes can collapse into the same Calc XLSX value.
    # The ODF string attribute retains the original underscores.
    if ENCODED.search(text):
        original = lookup().get((sheet, address))
        if original is None:
            raise ValueError(f"{sheet}!{address}: missing text result in calculation output")
        single = re.sub(r"_(x[0-9a-f]{4}_)", r"_x005F_\1", original, flags=re.I)
        if text not in (original, single, encode_text(original)) and decode_text(text) != original:
            raise ValueError(f"{sheet}!{address}: ambiguous text cache, use the original spreadsheet engine")
        text = original
    return encode_text(text)
