"""Generated dynamic arrays. Scores are checked separately from the cached outputs."""
from datetime import datetime
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
import xlsxwriter

from local import PART, only_sheet, rejected
from round1 import change_cell, cli
from table_cases import alter


def fixture(path):
    with xlsxwriter.Workbook(path) as book:
        book.set_properties({"created": datetime(2026, 1, 1)})
        sheet = book.add_worksheet("收样")
        sheet.write("A1", "本周收阳")
        sheet.write_row("A2", ["批次", "入选", "备注", "入选批次", "", "汇总"])
        sheet.write_column("A3", [11, 17, 23, 29, 31, 37])
        sheet.write_column("B3", [1, 0, 1, 1, 0, 1])
        sheet.write_dynamic_array_formula("D3:D6", '=FILTER(A3:A8,B3:B8=1,"")', None, 11)
        sheet.write_column("D4", [23, 29, 37])
        sheet.write_formula("F3", "=SUM(_xlfn.ANCHORARRAY(D3))", None, 100)
        sheet.write_formula("F4", "=ROWS(_xlfn.ANCHORARRAY(D3))", None, 4)
        sheet.write_string("C3", "0034567890123456789")
        sheet.insert_textbox("A10", "独立校验")


def structure(folder):
    src = folder/"original.xlsx"
    fixture(src)
    (report,), = cli("workbook.py", "check", src, local=True)
    assert report["spills"] == 3
    cli("validate.py", src, "--final", local=True)

    def occupy(cell):
        formula = ET.Element(cell.tag[:-1]+"f")
        formula.text = "20+3"
        cell.insert(0, formula)

    for i, (cell, issue, modify) in enumerate((
            ("D4", "D4", lambda c: c.getparent().remove(c)),
            ("D5", "D5", lambda c: c.remove(c.find("{*}v"))),
            ("D4", "D4", occupy),
            ("D3", "metadata", lambda c: c.set("cm", "9")),
            ("D3", "metadata", lambda c: c.attrib.pop("cm")),
            ("D3", "anchor", lambda c: c.find("{*}f").set("ref", "D2:D6")),
            ("F3", "overlapping", lambda c: c.find("{*}f").set("ref", "F3:F4")),
            ("D3", "large", lambda c: c.find("{*}f").set("ref", "D3:XFD1048576")),
    )):
        bad = folder/f"bad-{i}.xlsx"
        change_cell(src, bad, 1, cell, modify)
        (row,), = cli("workbook.py", "check", bad, fails=True, local=True)
        assert issue in row["invalid_spills"], row
        report, = cli("validate.py", bad, "--final", fails=True, local=True)
        assert issue in str(report["issues"]), report
    for name, part, action in (
        ("collapsed", "xl/metadata.xml", lambda root: root.find(".//{*}dynamicArrayProperties").set("fDynamic", "0")),
        ("missing", "xl/_rels/workbook.xml.rels", lambda root: root.remove(root.find("{*}Relationship[@Target='metadata.xml']"))),
        ("record", "xl/metadata.xml", lambda root: root.find(".//{*}rc").set("v", "1")),
    ):
        bad = folder/f"{name}.xlsx"
        alter(src, bad, part, action)
        (row,), = cli("workbook.py", "check", bad, fails=True, local=True)
        assert "metadata" in row["invalid_spills"]
        cli("validate.py", bad, "--final", fails=True, local=True)
    rejected("dynamic", "workbook.py", "recalc", src, folder/"unsafe.xlsx")


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        {"structure": structure}[sys.argv[1]](Path(temp))
