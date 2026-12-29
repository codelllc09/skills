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
from scenarios import compare
from workbook import copy_book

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
    model = folder/"model.xlsx"
    fixture(model)
    cli("workbook.py", "check", model, local=True)
    for i, (sheet, key, formula) in enumerate(((1, "D4", "[[#This Row],旧列]*[@单价]"),
                                                (2, "B3", "SUM(Lines[旧列])"),
                                                (2, "B3", "SUM(Lines[[#Data],[数量]:[旧列]])"))):
        bad = folder/f"bad-reference-{i}.xlsx"
        change_cell(model, bad, sheet, key, lambda c: setattr(c.find("{*}f"), "text", formula))
        stats, = cli("workbook.py", "check", bad, local=True, fails=True)
        assert key in stats[sheet-1]["invalid_tables"] and "旧列" in str(stats)
    bad = folder/"stale-template.xlsx"
    alter(model, bad, TABLE, lambda t: setattr(t.find(".//{*}calculatedColumnFormula"), "text", "[@旧列]*[@单价]"))
    stats, = cli("workbook.py", "check", bad, local=True, fails=True)
    assert "Lines[小计]" in stats[0]["invalid_tables"]


def preparation(folder):
    src, temp = folder/"original.xlsx", folder/"temp.xlsx"
    fixture(src)
    mixed, inspect = folder/"mixed.xlsx", folder/"reads-formula.xlsx"
    text = 'IF([@数量]=0,  "[@数量]",  [@[单价]]+SUM(Plan[数量]))'
    change_cell(src, mixed, 1, "D4", lambda c: setattr(c.find("{*}f"), "text", text))
    with ZipFile(mixed) as book:
        copy_book(book, temp)
    with ZipFile(temp) as book:
        xml = ET.fromstring(book.read(PART))
        assert xml.findtext(".//{*}c[@r='D4']/{*}f") == (
            'IF(Lines[[#This Row],[数量]]=0,  "[@数量]",  Lines[[#This Row],[单价]]+SUM(Plan[数量]))')
        assert xml.findtext(".//{*}c[@r='D8']/{*}f") == "SUBTOTAL(109,Lines[小计])"
    change_cell(src, inspect, 2, "B4", lambda c: setattr(c.find("{*}f"), "text", "FORMULATEXT(收样!D4)"))
    rejected("inspecting table", "workbook.py", "recalc", inspect, folder/"bad.xlsx")


def recalc(folder):
    src, out, data = folder/"orders.xlsx", folder/"filled.xlsx", folder/"input.json"
    fixture(src)
    original = src.read_bytes()
    data.write_text(json.dumps({"收样!B4": 5}), encoding="utf-8")
    cli("workbook.py", "edit", src, data, out)
    assert src.read_bytes() == original
    assert compare(out, {"收样!A4": "0012345678901234560", "收样!D4": 25, "收样!D7": 0, "收样!D8": 90,
                         "汇总!B2": 90, "汇总!B3": 12, "汇总!B4": 15, "汇总!B5": "Lines[数量]"}, 0)["passed"]
    with ZipFile(src) as before, ZipFile(out) as after:
        assert before.namelist() == after.namelist()
        for part in before.namelist():
            if part in (PART, "xl/worksheets/sheet2.xml"):
                formulas = [[f.text for f in ET.fromstring(z.read(part)).iter("{*}f")] for z in (before, after)]
                assert formulas[0] == formulas[1]
            else:
                assert before.read(part) == after.read(part), part
    cli("workbook.py", "verify", out)
    compact = folder/"compact.xlsx"

    def shorthand(root):
        for f in root.iter("{*}f"):
            f.text = f.text.replace("],[数量]]", "],数量]").replace("],[单价]]", "],单价]")
    alter(src, compact, PART, shorthand)
    cases = [{"set": {"收样!B4": value}, "expect": {"收样!D4": price, "收样!D8": 65+price,
              "汇总!B2": 65+price, "汇总!B3": 7+(value or 0)}} for value, price in ((3, 15), (0, 0), (None, 0))]
    data.write_text(json.dumps(cases), encoding="utf-8")
    results, = cli("workbook.py", "trial", compact, data)
    assert len(results) == 3 and all(row["passed"] for row in results)


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        {"guards": guards, "prepare": preparation, "recalc": recalc}[sys.argv[1]](Path(temp))
