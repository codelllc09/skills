"""Exercise actual Excel tables, including two columns with the same name on different sheets."""
from datetime import datetime
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
import xlsxwriter

from local import PART, rejected
from round1 import change_cell, cli

TABLE = "xl/tables/table1.xml"


def fixture(path, calculated=True):
    with xlsxwriter.Workbook(path) as book:
        book.set_properties({"created": datetime(2026, 1, 1)})
        sheet = book.add_worksheet("收样")
        sheet.write("A1", "到样清单")
        rows = [[f"001234567890123456{i}", x, y, x*y] for i, (x, y) in enumerate(((2, 5), (3, 7), (4, 11), (0, 9)))]
        columns = [{"header": label} for label in ("批次", "数量", "单价", "小计")]
        if calculated:
            columns[0].update(total_string="合计")
            columns[3].update(formula="=[@数量]*[@单价]", total_function="sum", total_value=75)
        assert sheet.add_table("A3:D8" if calculated else "A3:D7", {
            "name": "Lines", "data": rows, "columns": columns, "total_row": calculated,
        }) == 0
        if not calculated:
            return
        for i, (_, _, _, value) in enumerate(rows, 4):
            sheet.write_formula(f"D{i}", "=[[#This Row],[数量]]*[[#This Row],[单价]]", None, value)
        sheet.data_validation("B4:B7", {"validate": "integer", "criteria": ">=", "value": 0})
        sheet.write_comment("B3", "含复验件")
        sheet.insert_textbox("F5", "按到样日统计")
        summary = book.add_worksheet("汇总")
        summary.write_formula("B2", "=SUM(Lines[小计])", None, 75)
        summary.write_formula("B3", "=SUM(Lines[数量])", None, 9)
        summary.write_formula("B4", "=SUM(Plan[数量])", None, 15)
        summary.write_formula("B5", '="Lines[数量]"', None, "Lines[数量]")
        summary.add_table("E2:F4", {"name": "Plan", "columns": [{"header": "种类"}, {"header": "数量"}],
                                   "data": [["甲", 6], ["乙", 9]]})


def alter(src, dst, path, modify):
    with ZipFile(src) as before, ZipFile(dst, "x") as after:
        root = ET.fromstring(before.read(path))
        modify(root)
        for name in before.namelist():
            after.writestr(name, ET.tostring(root) if name == path else before.read(name))


def guards(folder):
    src, data = folder/"original.xlsx", folder/"changes.json"
    fixture(src, False)
    cli("workbook.py", "check", src, local=True)
    cli("validate.py", src, "--final", local=True)
    plain = folder/"hidden-header.xlsx"
    with xlsxwriter.Workbook(plain) as book:
        sheet = book.add_worksheet()
        sheet.add_table("B4:C5", {"header_row": False, "data": [[1, 2], [3, 4]]})
        sheet.add_table("E4:F6", {"columns": [{"header": "名"}, {"header": "数"}]})
    cli("workbook.py", "check", plain, local=True)
    cli("validate.py", plain, "--final", local=True)
    broken = folder/"broken.xlsx"
    change_cell(src, broken, 1, "B3", lambda cell: setattr(cell.find("{*}v"), "text", "4"))
    for i, (problem, bad) in enumerate((("B3", broken), ("duplicate", folder/"dupe.xlsx"),
                                        ("width", folder/"narrow.xlsx"), ("relationship", folder/"link.xlsx"),
                                        ("relationship", folder/"repeated.xlsx"))):
        if i == 1:
            alter(src, bad, TABLE, lambda t: t.find(".//{*}tableColumn[@id='2']").set("name", "单价"))
        if i == 2:
            alter(src, bad, TABLE, lambda t: t.set("ref", "A3:C7"))
        if i == 3:
            alter(src, bad, PART, lambda t: t.remove(t.find("{*}tableParts")))
        if i == 4:
            alter(src, bad, PART, lambda t: t.find("{*}tableParts").set("count", "2"))
        stats, = cli("workbook.py", "check", bad, local=True, fails=True)
        assert stats[0]["invalid_tables"] and problem in str(stats), stats
        report, = cli("validate.py", bad, "--final", local=True, fails=True)
        assert problem in str(report["issues"]), report
        rejected(problem, "workbook.py", "recalc", bad, folder/"unsafe.xlsx")
    data.write_text(json.dumps({"收样!B3": "=1+2"}), encoding="utf-8")
    rejected("table header", "workbook.py", "formula", src, data, "--replace-values", folder/"bad.xlsx")
    for value in (None, 42, "单价", " ", "A"*256):
        data.write_text(json.dumps({"收样!B3": value}), encoding="utf-8")
        rejected("table header", "workbook.py", "edit", src, data, folder/"bad.xlsx")


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        {"guards": guards}[sys.argv[1]](Path(temp))
