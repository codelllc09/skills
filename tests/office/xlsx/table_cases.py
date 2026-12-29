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


def fixture(path, calculated=True, *, spill=False):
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
        if spill:
            summary.write("G1", "复验名录")
            summary.write_dynamic_array_formula("H2:H4", '=FILTER(Lines[批次],Lines[数量]>0,"")', None, rows[0][0])
            summary.write_column("H3", [rows[1][0], rows[2][0]])
            summary.write_formula("I2", "=ROWS(_xlfn.ANCHORARRAY(H2))", None, 3)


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
    bare, numeric = folder/"bare.xlsx", folder/"numeric.xlsx"
    alter(model, bare, TABLE, lambda t: t.find(".//{*}tableColumn").attrib.pop("totalsRowLabel"))
    cli("workbook.py", "check", bare, local=True)

    def numeric_label(cell):
        cell.attrib.pop("t")
        cell.find("{*}v").text = "15"
    change_cell(bare, numeric, 1, "A8", numeric_label)
    (row, _), = cli("workbook.py", "check", numeric, local=True, fails=True)
    assert "A8" in row["invalid_tables"] and "totals label" in row["invalid_tables"]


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


def rename(folder):
    src, data, out = folder/"simple.xlsx", folder/"input.json", folder/"output.xlsx"
    fixture(src, False)
    original = src.read_bytes()
    data.write_text(json.dumps({"收样!B3": "实收数量"}), encoding="utf-8")
    (row,), = cli("workbook.py", "edit", src, data, out, local=True)
    assert row["validation"] == "local" and row["changed"] == ["B3"]
    assert src.read_bytes() == original
    with ZipFile(src) as before, ZipFile(out) as after:
        assert {k for k in before.namelist() if before.read(k) != after.read(k)} == {PART, TABLE}
        assert ET.fromstring(after.read(TABLE)).find(".//{*}tableColumn[@id='2']").get("name") == "实收数量"
    cli("workbook.py", "check", out, local=True)
    cli("validate.py", out, "--final", local=True)
    model = folder/"model.xlsx"
    fixture(model)
    for value in ("[金额]", "税#率", "率_x0012_", "货款'项", " 数量", "数量\n单位", "数]\")+1"):
        data.write_text(json.dumps({"收样!B3": value}), encoding="utf-8")
        rejected("table header", "workbook.py", "edit", model, data, folder/"bad.xlsx")
    data.write_text(json.dumps({"收样!B3": "实收数量"}), encoding="utf-8")
    for i, (formula, error) in enumerate((('INDIRECT("Lines[数量]")', "indirect"),
                                           ("INDIRECT(B2)", "indirect"), ("SUM([数量])", "unresolved"),
                                           ("SUM(Lines[数量]:Lines[单价])", "unsupported"))):
        other = folder/f"other{i}.xlsx"
        change_cell(model, other, 2, "B3", lambda c: setattr(c.find("{*}f"), "text", formula))
        rejected(error, "workbook.py", "edit", other, data, folder/"bad.xlsx")


def linked(folder):
    src, data, out = folder/"computed.xlsx", folder/"rename.json", folder/"updated.xlsx"
    fixture(src)
    original = src.read_bytes()
    data.write_text(json.dumps({"收样!B3": "实收数量"}), encoding="utf-8")
    stats, = cli("workbook.py", "edit", src, data, out)
    assert len(stats) == 2 and src.read_bytes() == original
    with ZipFile(src) as before, ZipFile(out) as after:
        other = "xl/worksheets/sheet2.xml"
        assert before.namelist() == after.namelist()
        assert {k for k in before.namelist() if before.read(k) != after.read(k)} == {PART, TABLE, other}
        table, sheet, summary = [ET.fromstring(after.read(k)) for k in (TABLE, PART, other)]
        assert table.findtext(".//{*}calculatedColumnFormula") == "[[#This Row],[实收数量]]*[[#This Row],单价]"
        assert sheet.find(".//{*}dataValidation").get("sqref") == "B4:B7"
        assert [f.text for f in sheet.iter("{*}f")] == [
            "[[#This Row],[实收数量]]*[[#This Row],[单价]]"]*4 + ["SUBTOTAL(109,[小计])"]
        assert [f.text for f in summary.iter("{*}f")] == [
            "SUM(Lines[小计])", "SUM(Lines[实收数量])", "SUM(Plan[数量])", '"Lines[数量]"']
    cli("workbook.py", "check", out)
    cli("validate.py", out, "--final")
    data.write_text(json.dumps([{"set": {"收样!B4": 5}, "expect": {
        "收样!D4": 25, "收样!D8": 90, "汇总!B2": 90, "汇总!B3": 12, "汇总!B4": 15, "汇总!B5": "Lines[数量]"}}]))
    cli("workbook.py", "trial", out, data)
    special, malformed = folder/"rate.xlsx", folder/"inner.xlsx"
    data.write_text(json.dumps({"收样!B3": "成品率%"}))
    cli("workbook.py", "edit", src, data, special)
    cli("workbook.py", "check", special)

    def strip_brackets(table):
        f = table.find(".//{*}calculatedColumnFormula")
        assert f.text == "[[#This Row],[成品率%]]*[[#This Row],单价]"
        f.text = f.text.replace("[成品率%]", "成品率%")
    alter(special, malformed, TABLE, strip_brackets)
    report, = cli("workbook.py", "check", malformed, fails=True)
    assert "inner brackets" in report[0]["invalid_tables"]
    named, result = folder/"named.xlsx", folder/"renamed.xlsx"
    with xlsxwriter.Workbook(named) as book:
        sheet = book.add_worksheet("收样")
        sheet.add_table("A1:B3", {"name": "Arrivals", "data": [[12, 3], [14, 5]],
                                  "columns": [{"header": "Qty"}, {"header": "Cost"}]})
        book.define_name("Units", "=Arrivals[Qty]")
        other = book.add_worksheet("核算")
        other.hide()
        other.write_formula("C3", "=SUM(Units)", None, 26)
        other.write_formula("C4", "=SUM(Arrivals[[#Data],[Qty]:[Cost]])", None, 34)
        other.write_formula("C5", "=LEN(收样!A1)", None, 3)
    data.write_text(json.dumps({"收样!A1": "Received", "收样!B1": "Unit Cost", "收样!A3": 20}))
    cli("workbook.py", "edit", named, data, result)
    with ZipFile(result) as book:
        assert ET.fromstring(book.read("xl/workbook.xml")).findtext(".//{*}definedName") == "Arrivals[Received]"
        formulas = [f.text for f in ET.fromstring(book.read("xl/worksheets/sheet2.xml")).iter("{*}f")]
        assert formulas[1] == "SUM(Arrivals[[#Data],[Received]:[Unit Cost]])"
    assert compare(result, {"核算!C3": 32, "核算!C4": 40, "核算!C5": 8}, 0)["passed"]


def labels(folder):
    src, data = folder/"combined.xlsx", folder/"labels.json"
    fixture(src, spill=True)
    for i, (target, part) in enumerate((("收样!A1", PART), ("汇总!G1", "xl/worksheets/sheet2.xml"))):
        data.write_text(json.dumps({target: "收样记录"}))
        dst = folder/f"combined-{i}.xlsx"
        (result,), = cli("workbook.py", "edit", src, data, dst, local=True)
        assert result["validation"] == "local"
        with ZipFile(src) as before, ZipFile(dst) as after:
            assert before.namelist() == after.namelist()
            assert {p for p in before.namelist() if before.read(p) != after.read(p)} == {part}
            old, new = [ET.fromstring(z.read(part)) for z in (before, after)]
            path = f".//{{*}}c[@r='{target.split('!')[1]}']"
            replacement = ET.fromstring(ET.tostring(old.find(path)))
            node = new.find(path)
            assert node.findtext("{*}is/{*}t") == "收样记录"
            node.getparent().replace(node, replacement)
            assert ET.tostring(new) == ET.tostring(old)
    data.write_text(json.dumps({"收样!A4": "0055555555555555555"}))
    rejected("dynamic", "workbook.py", "edit", src, data, folder/"dependent.xlsx")
    data.write_text(json.dumps({"收样!A1": "核对表"}))
    for i, formula in enumerate(("LEN('收样'!A1)", "SUM(Unknown[批次])", 'INDIRECT("收样!A1")')):
        other = folder/f"unknown-{i}.xlsx"
        change_cell(src, other, 2, "B4", lambda c: setattr(c.find("{*}f"), "text", formula))
        rejected("dynamic", "workbook.py", "edit", other, data, folder/"bad.xlsx")
    control = folder/"control.xlsx"
    alter(src, control, "xl/drawings/vmlDrawing1.vml",
          lambda t: t.find(".//{*}ClientData").set("ObjectType", "Checkbox"))
    rejected("dynamic", "workbook.py", "edit", control, data, folder/"unsafe.xlsx")


def totals(folder):
    src, data, out = folder/"orders.xlsx", folder/"change.json", folder/"renamed.xlsx"
    fixture(src)
    data.write_text(json.dumps({"收样!A8": "本页合计", "收样!B3": "实收数量"}))
    cli("workbook.py", "edit", src, data, out)
    cli("workbook.py", "check", out)
    with ZipFile(out) as archive:
        columns = ET.fromstring(archive.read(TABLE)).findall(".//{*}tableColumn")
        assert columns[0].get("totalsRowLabel") == "本页合计" and columns[1].get("name") == "实收数量"
    assert compare(out, {"收样!A8": "本页合计", "收样!D8": 75, "汇总!B3": 9}, 0)["passed"]
    for i, value in enumerate(("旧合计", None)):
        other = folder/f"mismatch-{i}.xlsx"
        if value:
            alter(out, other, TABLE, lambda t: t.find(".//{*}tableColumn").set("totalsRowLabel", value))
        else:
            change_cell(out, other, 1, "A8", lambda c: c.remove(c.find("{*}is")))
        (row, _), = cli("workbook.py", "check", other, fails=True, local=True)
        assert "A8" in row["invalid_tables"]
        cli("validate.py", other, "--final", fails=True, local=True)
    data.write_text(json.dumps({"收样!A8": None}))
    cleared = folder/"cleared.xlsx"
    cli("workbook.py", "edit", out, data, cleared)
    with ZipFile(cleared) as archive:
        assert ET.fromstring(archive.read(TABLE)).find(".//{*}tableColumn").get("totalsRowLabel") is None
    assert compare(cleared, {"收样!A8": None, "收样!D8": 75}, 0)["passed"]
    data.write_text(json.dumps({"收样!A8": "15"}))
    digits = folder/"digits.xlsx"
    cli("workbook.py", "edit", cleared, data, digits)
    assert compare(digits, {"收样!A8": "15", "收样!D8": 75}, 0)["passed"]
    data.write_text(json.dumps({"收样!A8": 15}))
    rejected("totals label", "workbook.py", "edit", src, data, folder/"numeric.xlsx")
    data.write_text(json.dumps({"收样!D8": "=1+2"}))
    rejected("totals formula", "workbook.py", "formula", src, data, folder/"formula.xlsx")


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        {"guards": guards, "prepare": preparation, "recalc": recalc, "rename": rename, "linked": linked, "labels": labels, "totals": totals}[sys.argv[1]](Path(temp))
