"""Copy one rich string without restyling its other uses or flattening the workbook."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook

import fixtures
from dependencies import request
from local import only_sheet, rejected
from round1 import change_cell, cli
from text_runs import X, edit_run


def change(folder, src, name, value):
    dest = folder/(name+".xlsx")
    data = request(folder, "读数!E2", value)
    (report,), = cli("workbook.py", "edit", src, data, dest, local=True)
    assert report["validation"] == "local" and report["changed"] == ["E2"]
    before, after = only_sheet(src, dest)
    path = './/{*}c[@r="E2"]'
    cell = after.find(path)
    assert cell.get("t") == "inlineStr"
    cell.getparent().replace(cell, deepcopy(before.find(path)))
    assert ET.tostring(before) == ET.tostring(after)
    return dest


def run(folder):
    fixtures.style(folder, twin=True)
    src = folder/"style.xlsx"
    original = src.read_bytes()
    with ZipFile(src) as z:
        xml = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        a, b = [xml.findtext(f'.//{{*}}c[@r="{key}"]/{{*}}v') for key in ("E2", "E3")]
        assert a and a == b
        shared = ET.fromstring(z.read("xl/sharedStrings.xml"))[int(a)]
    first = change(folder, src, "first", "批次已复核")
    second = change(folder, first, "second", " 批号已复核")
    for path, prefix in ((first, "批次"), (second, " 批号")):
        target, sibling = cli("cells.py", path, "读数", "E2", "E3", local=True)
        assert target["value"] == prefix+"已复核" and sibling["value"] == "批次已核"
        assert target["runs"][0] == {"text": prefix}
        assert target["runs"][1] == {**sibling["runs"][1], "text": "已复核"}
        assert target["runs"][1]["bold"] and target["runs"][1]["color"] == {"rgb": "FF803400"}
        saved = load_workbook(path, data_only=True, rich_text=True).active
        assert str(saved["E2"].value) == prefix+"已复核" and saved["E2"].value[1].font.bold
        assert str(saved["E3"].value) == "批次已核" and saved["D2"].value == 24.5
        assert saved["A2"].value == "0034567890123456782"
    assert src.read_bytes() == original
    for value in ("批次待已核", "批号待核", "批次", 12, None):
        data = request(folder, "读数!E2", value)
        rejected("rich text", "workbook.py", "edit", src, data, folder/"bad.xlsx")
    data = request(folder, "读数!E2", "=1")
    rejected("rich text", "workbook.py", "formula", src, data, "--replace-values", folder/"bad.xlsx")
    malformed = folder/"invalid.xlsx"
    change_cell(src, malformed, 1, "E2", lambda c: setattr(c.find("{*}v"), "text", "-1"))
    rejected("unknown shared string", "workbook.py", "edit", malformed, data, folder/"bad.xlsx")
    phonetic = folder/"phonetic.xlsx"
    change_cell(first, phonetic, 1, "E2", lambda c: ET.SubElement(c.find("{*}is"), X+"phoneticPr", fontId="0"))
    rejected("phonetic", "workbook.py", "edit", phonetic, data, folder/"bad.xlsx")
    # Removing one repeated character could change either of two different runs.
    shared[0].find("{*}t").text = "批已"
    try:
        edit_run(shared, "批已核")
    except ValueError as exc:
        assert "ambiguous" in str(exc)
    else:
        raise AssertionError("ambiguous repeated character")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(tmp))
