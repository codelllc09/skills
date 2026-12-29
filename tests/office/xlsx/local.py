"""No calculator, renderer or global scanner may be required by a small edit."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook
import xlsxwriter

import fixtures
from round1 import SCRIPTS, change_cell, cli

PART = "xl/worksheets/sheet1.xml"


def only_sheet(src, dst):
    with ZipFile(src) as before, ZipFile(dst) as after:
        assert before.namelist() == after.namelist()
        assert {p for p in before.namelist() if before.read(p) != after.read(p)} == {PART}
        return ET.fromstring(before.read(PART)), ET.fromstring(after.read(PART))


def rejected(message, tool, *args):
    result = subprocess.run([sys.executable, SCRIPTS/tool, *args], env={**os.environ, "PATH": ""},
                            capture_output=True, encoding="utf-8", timeout=15)
    assert result.returncode and message in result.stderr and not args[-1].exists(), result


def text(folder):
    fixtures.samples(folder)
    src, data = folder/"samples.xlsx", folder/"fix.json"
    original = src.read_bytes()
    for cell, value in (("B3", "收样"), ("A1", "本月样本"), ("C3", "=2+3"), ("D4", "0000123456789012345")):
        dst = folder/(cell+".xlsx")
        data.write_text(json.dumps({"样本!"+cell: value}), encoding="utf-8")
        (stats,), = cli("workbook.py", "edit", src, data, dst, local=True)
        assert stats["validation"] == "local" and stats["changed"] == [cell] and stats["cells"] > 0
        before, after = only_sheet(src, dst)
        path = f'.//{{*}}c[@r="{cell}"]'
        old, new = before.find(path), after.find(path)
        assert old.get("s") == new.get("s")
        new.getparent().replace(new, deepcopy(old))
        assert ET.tostring(after) == ET.tostring(before)
        sheet = load_workbook(dst).active
        assert sheet[cell].value == value and sheet[cell].data_type == "s"
        assert str(sheet.merged_cells) == "A1:D1" and sheet["A1"].font.bold
        assert sheet["A3"].value == "0012345678901234567" and sheet["C4"].value == "复核"
    assert src.read_bytes() == original


def labels(folder):
    src, data, dst = folder/"totals.xlsx", folder/"fix.json", folder/"label.xlsx"
    with xlsxwriter.Workbook(src) as wb:
        ws = wb.add_worksheet("样本")
        ws.write("A1", "本周收阳")
        ws.write_column("B2", [5, 0, 6])
        ws.write_formula("C2", "=SUM('样本'!$B$2:B4)", None, 11)
        ws.write_formula("D2", '=IF(C2>0,"A1","")', None, "A1")
    data.write_text(json.dumps({"样本!A1": "本周收样"}), encoding="utf-8")
    (stats,), = cli("workbook.py", "edit", src, data, dst, local=True)
    assert stats["validation"] == "local" and stats["formulas"] == 2
    before, after = only_sheet(src, dst)
    path = './/{*}c[@r="A1"]'
    new = after.find(path)
    assert new.findtext("{*}is/{*}t") == "本周收样"
    new.getparent().replace(new, deepcopy(before.find(path)))
    assert ET.tostring(after) == ET.tostring(before)
    for i, formula in enumerate(("LEN('样本'!$A$1)", "COUNTA($A1:B4)", 'INDIRECT("A1")',
                                 "SUMIF(B2:B4,5,C2)", None)):
        def alter(cell):
            if formula:
                cell.find("{*}f").text = formula
            else:
                cell.remove(cell.find("{*}v"))
        other = folder/f"formula{i}.xlsx"
        change_cell(src, other, 1, "D2", alter)
        rejected("LibreOffice is required", "workbook.py", "edit", other, data, folder/"bad.xlsx")


def column_map(root):
    attrs = {}
    for col in root.findall("{*}cols/{*}col"):
        for i in range(int(col.get("min")), int(col.get("max"))+1):
            assert i not in attrs
            attrs[i] = {k: v for k, v in col.items() if k not in {"min", "max"}}
    return attrs


def width(folder):
    fixtures.samples(folder)
    fixtures.style(folder)
    fixtures.reading(folder)
    for stem, title, cols in (("samples", "样本", ["C", "E", "G", "XFD"]),
                              ("style", "读数", ["C"]), ("reading", "记录", ["B"])):
        src, dst = folder/(stem+".xlsx"), folder/(stem+"-wide.xlsx")
        original = src.read_bytes()
        rows = cli("cells.py", src, title, *cols, "--width", "22.5", "-o", dst, local=True)
        assert rows == cli("cells.py", dst, title, *cols, local=True)
        assert all(float(row["width"]) == 22.5 and row["hidden"] == (row["column"] == "G") for row in rows)
        old, new = only_sheet(src, dst)
        expected = column_map(old)
        for key in cols:
            i = 16384 if key == "XFD" else ord(key)-64
            expected.setdefault(i, {}).update(width="22.5", customWidth="1")
        assert column_map(new) == expected
        for root in (old, new):
            root.remove(root.find("{*}cols"))
        assert ET.tostring(old) == ET.tostring(new) and src.read_bytes() == original
    with xlsxwriter.Workbook(folder/"plain.xlsx") as wb:
        wb.add_worksheet("新表").write("A1", 5)
    cli("cells.py", folder/"plain.xlsx", "新表", "A", "--width", "12", "-o", folder/"first.xlsx", local=True)
    assert load_workbook(folder/"first.xlsx").active.column_dimensions["A"].width == 12


def guards(folder):
    fixtures.samples(folder)
    src, out, data = folder/"samples.xlsx", folder/"bad.xlsx", folder/"change.json"
    for key, reason in (("B1", "edit A1"), ("B20", "missing")):
        data.write_text(json.dumps({"样本!"+key: "新标题"}), encoding="utf-8")
        rejected(reason, "workbook.py", "edit", src, data, out)
    for col, size in (("XFE", "10"), ("A", "0"), ("B", "nan"), ("C", "256")):
        rejected("column" if col == "XFE" else "width", "cells.py", src, "样本", col, "--width", size, "-o", out)
    data.write_text(json.dumps({"样本!A1": 9}), encoding="utf-8")
    for case in ("formula", "cross", "chart", "locked"):
        src = folder/(case+".xlsx")
        with xlsxwriter.Workbook(src) as wb:
            ws = wb.add_worksheet("样本")
            ws.write("A1", 5)
            if case in ("formula", "chart"):
                ws.write_formula("B1", "=A1*2", None, 10)
            if case == "cross":
                wb.add_worksheet("统计").write_formula("A1", "='样本'!A1*2", None, 10)
            if case == "chart":
                chart = wb.add_chart({"type": "column"})
                chart.add_series({"values": "='样本'!$B$1"})
                ws.insert_chart("B3", chart)
            if case == "locked":
                ws.protect()
        reason = "protected" if case == "locked" else "LibreOffice is required"
        rejected(reason, "workbook.py", "edit", src, data, out)
    rejected("protected", "cells.py", src, "样本", "A", "--width", "22", "-o", out)


def charts(folder):
    fixtures.charts(folder)
    data, out = folder/"input.json", folder/"bad.xlsx"
    chart = "xl/charts/chart1.xml"
    for name, changes, expected in [
        ("batches", {"测量!A3": "0007", "测量!B3": 7.5},
         {"cat": {0: "002", 1: "0007", 2: "099"}, "val": {0: "3", 1: "7.5", 2: "9"}}),
        ("scatter", {"测量!A4": 4, "测量!B2": None},
         {"xVal": {0: "1", 1: "2", 2: "4"}, "yVal": {1: "0", 2: "8"}}),
    ]:
        src, dst = folder/(name+".xlsx"), folder/(name+"-fixed.xlsx")
        original = src.read_bytes()
        data.write_text(json.dumps(changes), encoding="utf-8")
        (stats,), = cli("workbook.py", "edit", src, data, dst, local=True)
        assert stats["validation"] == "charts"
        cli("workbook.py", "check", dst, local=True)
        with ZipFile(src) as before, ZipFile(dst) as after:
            assert before.namelist() == after.namelist()
            assert {n for n in before.namelist() if before.read(n) != after.read(n)} == {PART, chart}
            root = ET.fromstring(after.read(chart))
            for role, points in expected.items():
                ref = root.find(f".//{{*}}{role}/{{*}}numRef")
                col = "A" if role in ("cat", "xVal") else "B"
                assert ref.findtext("{*}f") == f"'测量'!${col}$2:${col}$4"
                cache = ref.find("{*}numCache")
                assert cache.find("{*}ptCount").get("val") == "3"
                assert {int(p.get("idx")): p.findtext("{*}v") for p in cache.findall("{*}pt")} == points
        assert src.read_bytes() == original
        data.write_text(json.dumps({"测量!B3": "007"}), encoding="utf-8")
        rejected("non-numeric chart input", "workbook.py", "edit", src, data, out)
    broken = folder/"unpadded.xlsx"
    with ZipFile(folder/"batches.xlsx") as src, ZipFile(broken, "x") as dst:
        for n in src.namelist():
            raw = src.read(n)
            dst.writestr(n, raw.replace(b">002<", b">2<") if n == chart else raw)
    _, issues = cli("workbook.py", "check", broken, fails=True, local=True)
    assert issues["charts"][0]["issue"] == "chart cache differs from cells"


def nested(folder):
    fixtures.charts(folder)
    old = "xl/charts/chart1.xml"
    links = "xl/drawings/_rels/drawing1.xml.rels"
    data = folder/"time.json"
    data.write_text(json.dumps({"测量!A4": 4, "测量!B2": None}), encoding="utf-8")
    for ext in ("xml", "plot"):
        chart = "xl/drawings/charts/trace."+ext
        src, dst = folder/(ext+".xlsx"), folder/(ext+"-fixed.xlsx")
        with ZipFile(folder/"scatter.xlsx") as original, ZipFile(src, "x") as out:
            for part in original.namelist():
                raw = original.read(part)
                if part == "[Content_Types].xml":
                    types = ET.fromstring(raw)
                    item = types.find(f'{{*}}Override[@PartName="/{old}"]')
                    if ext == "xml":
                        item.set("PartName", "/"+chart)
                    else:
                        types.remove(item)
                        default = types.find("{*}Default").tag
                        ET.SubElement(types, default, Extension=ext, ContentType=item.get("ContentType"))
                    raw = ET.tostring(types)
                elif part == links:
                    raw = raw.replace(b"../charts/chart1.xml", ("/"+chart).encode())
                elif part == old:
                    part = chart
                    root = ET.fromstring(raw)
                    root.find('.//{*}xVal//{*}pt[@idx="2"]/{*}v').text = "9"
                    raw = ET.tostring(root)
                out.writestr(part, raw)
        cli("validate.py", src, local=True)
        _, issues = cli("workbook.py", "check", src, fails=True, local=True)
        assert [finding["part"] for finding in issues["charts"]] == [chart]
        (stats,), = cli("workbook.py", "edit", src, data, dst, local=True)
        assert stats["validation"] == "charts"
        cli("workbook.py", "check", dst, local=True)
        with ZipFile(src) as before, ZipFile(dst) as after:
            assert before.namelist() == after.namelist()
            assert {n for n in before.namelist() if before.read(n) != after.read(n)} == {PART, chart}
            root = ET.fromstring(after.read(chart))
            assert root.findtext('.//{*}xVal//{*}pt[@idx="2"]/{*}v') == "4"
            assert [p.get("idx") for p in root.findall(".//{*}yVal//{*}pt")] == ["1", "2"]


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        cases = {"text": text, "labels": labels, "width": width, "guards": guards, "charts": charts, "nested": nested}
        cases[sys.argv[1]](Path(tmp))
