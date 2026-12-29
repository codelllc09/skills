"""Small corrections in books with shared formulas or hidden dependent sheets."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook
import xlsxwriter

import fixtures
from local import only_sheet, rejected
from round1 import cli


def request(folder, address, value):
    data = folder/"edit.json"
    data.write_text(json.dumps({address: value}), encoding="utf-8")
    return data


def changed_label(folder, src, sheet, key, text):
    data = request(folder, sheet+"!"+key, text)
    dst = folder/(src.stem+"-edited.xlsx")
    (stats,), = cli("workbook.py", "edit", src, data, dst, local=True)
    assert stats["validation"] == "local" and stats["changed"] == [key]
    before, after = only_sheet(src, dst)
    path = f'.//{{*}}c[@r="{key}"]'
    new = after.find(path)
    assert new.findtext("{*}is/{*}t") == text
    new.getparent().replace(new, deepcopy(before.find(path)))
    assert ET.tostring(before) == ET.tostring(after)
    return dst


def shared(folder):
    fixtures.calibration(folder)
    src = folder/"calibration.xlsx"
    dst = changed_label(folder, src, "校准", "E2", "读数合计")
    assert load_workbook(dst).active["D4"].value == "=B4*$C$2"
    data = request(folder, "校准!C2", 3)
    rejected("LibreOffice is required", "workbook.py", "edit", src, data, folder/"bad.xlsx")


def summary(folder, name, formula):
    # A1 exists on both sheets. Only one is a precedent of the hidden summary.
    src = folder/(name+".xlsx")
    with xlsxwriter.Workbook(src) as wb:
        ws = wb.add_worksheet("A'组")
        ws.write("A1", "本周收阳")
        ws.write_column("A2", ["甲", "乙", "丙"])
        ws.write_column("B2", [4, 5, 6])
        other = wb.add_worksheet("核对")
        other.hide()
        other.write("A1", "独立")
        other.write_formula("B1", "=LEN(A1)", None, 2)
        other.write_formula("B2", formula, None, 15)
    return src


def cross(folder):
    src = summary(folder, "separate", "=SUM('A''组'!B2:B4)")
    dst = changed_label(folder, src, "'A''组'", "A1", "本周收样")
    saved = load_workbook(dst, data_only=True)
    assert saved["核对"].sheet_state == "hidden" and saved["核对"]["B2"].value == 15
    for i, formula in enumerate(("=LEN('A''组'!$A$1)", "=COUNTA('A''组'!A1:B4)", '=INDIRECT("A1")')):
        other = summary(folder, str(i), formula)
        data = request(folder, "'A''组'!A1", "月报")
        rejected("LibreOffice is required", "workbook.py", "edit", other, data, folder/"wrong.xlsx")


def grouped_book(folder, *, broken=False):
    # Valid group in C2:C4, with ordinary references on the hidden sheet.
    # A broken second group deliberately reuses the sheet-local group number.
    src, grouped = folder/"relative.xlsx", folder/("broken.xlsx" if broken else "grouped.xlsx")
    with xlsxwriter.Workbook(src) as wb:
        ws = wb.add_worksheet("A'组")
        ws.write("A1", "本周收阳")
        ws.write_column("A2", ["甲", "乙", "丙"])
        ws.write_column("B2", [4, 5, 6])
        other = wb.add_worksheet("核对")
        other.hide()
        other.write("A1", "独立")
        other.write_formula("B1", "=LEN(A1)", None, 2)
        for i in (2, 3, 4):
            ws.write_formula(f"C{i}", f"=LEN(A{i})", None, 1)
            formula = f"=LEN('A''组'!A{i})" if broken else f"='A''组'!C{i}"
            other.write_formula(f"B{i}", formula, None, 1)
    groups = {"xl/worksheets/sheet1.xml": "C"}
    if broken:
        groups["xl/worksheets/sheet2.xml"] = "B"
    with ZipFile(src) as original, ZipFile(grouped, "x") as out:
        for part in original.namelist():
            raw = original.read(part)
            if part in groups:
                col = groups[part]
                root = ET.fromstring(raw)
                for i in (2, 3, 4):
                    node = root.find(f'.//{{*}}c[@r="{col}{i}"]/{{*}}f')
                    node.attrib.update({"t": "shared", "si": "4"})
                    if i == 2:
                        node.set("ref", f"{col}2:{col}4")
                    else:
                        node.text = None
                raw = ET.tostring(root)
            out.writestr(part, raw)
    return grouped


def follower(folder, live=False):
    # Only the last follower reads the modified text. Its result feeds a hidden sheet.
    grouped = grouped_book(folder)
    if not live:
        changed_label(folder, grouped, "'A''组'", "A1", "本周收样")
    data = request(folder, "'A''组'!$A$4", "复核样")
    dst = folder/"updated.xlsx"
    if not live:
        rejected("LibreOffice is required", "workbook.py", "edit", grouped, data, dst)
        return
    cli("workbook.py", "edit", grouped, data, dst)
    sheet = load_workbook(dst, data_only=True)["核对"]
    assert [sheet[f"B{i}"].value for i in range(2, 5)] == [1, 1, 3]
    with ZipFile(dst) as z:
        xml = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        assert len(xml.findall('.//{*}f[@t="shared"]')) == 3


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        if sys.argv[1] == "live":
            follower(folder, live=True)
        else:
            shared(folder)
            cross(folder)
            follower(folder)
