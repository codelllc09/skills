"""Exercise explicit formula edits. All inputs are synthetic, all outputs disposable."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook
import xlsxwriter

import fixtures
from local import PART, rejected
from round1 import cli
from formulas import drop_chain, expression
from package_io import save
from scenarios import edit
from workbook import worksheets


def grouped(package):
    sheet = ET.fromstring(package.read(PART))
    return [(f.getparent().get("r"), dict(f.attrib), f.text) for f in sheet.findall('.//{*}f[@t="shared"]')]


def check_parts(src, dst):
    chain = "xl/calcChain.xml"
    rels, types = "xl/_rels/workbook.xml.rels", "[Content_Types].xml"
    with ZipFile(src) as before, ZipFile(dst) as after:
        assert set(before.namelist()) - {chain} == set(after.namelist())
        assert {n for n in after.namelist() if before.read(n) != after.read(n)} == {PART, rels, types}
        assert b"calcChain" not in after.read(rels)+after.read(types)
        drawing = ET.fromstring(after.read("xl/drawings/drawing1.xml"))
        assert "按校准值统计" in "".join(drawing.itertext())
        assert len(grouped(before)) == 3 and grouped(before) == grouped(after)
    saved = load_workbook(dst).active
    assert saved["F2"].value == "=SUM(D2:D4)" and saved["F2"].number_format == "0.00"
    assert saved["F3"].value == "=F2/COUNT(D2:D4)" and len(saved._charts) == 1
    assert saved["A2"].value == "0034567890123456782"


def draft(folder):
    src, dst = folder/"calibration.xlsx", folder/"draft.xlsx"
    with ZipFile(src) as z:
        sheets = {name: (path, state) for path, name, state in worksheets(z)}
        parts, summary = edit(z, sheets, {"校准!F2": "=SUM(D2:D4)", "校准!G2": '=IF(F3>=10,"达标","复核")'},
                              formulas=True)
        assert summary is None
        save(z, dst, parts, keep=drop_chain(z, parts))
    check_parts(src, dst)
    sheet = load_workbook(dst, data_only=True).active
    assert sheet["F2"].value is None and sheet["G2"].value is None
    assert sheet["D4"].value == 18
    for f in ("=TRUE()", "=ROUND(-D2,2)", "=SUMIFS(D2:D4,B2:B4,5)", "='校准'!$F$2/COUNT(D2:D4)"):
        assert expression(f, sheets) == f[1:]


def guards(folder):
    src, data, out = folder/"calibration.xlsx", folder/"fix.json", folder/"invalid.xlsx"
    original = src.read_bytes()
    for addr, value, issue in [
        ("D2", "=B2", "shared formula"), ("D3", "=B3", "shared formula"),
        ("A2", "=B2", "--replace-values"), ("G9", "=C2", "missing"),
        ("F2", 36, "ordinary formula"), ("F2", "=SUM(D2:D4", "incomplete"),
        ("F2", "=[1]Data!B3", "local worksheet"), ("F2", "=Missing!A1", "local worksheet"),
        ("F2", '=INDIRECT("C2")', "unsupported formula"), ("F2", "=ROUND(D2)", "argument count"),
        ("F2", "=SUMIFS(D2:D4,B2:B4)", "argument count"), ("F2", "=D2#", "malformed"),
    ]:
        data.write_text(json.dumps({"校准!"+addr: value}), encoding="utf-8")
        rejected(issue, "workbook.py", "formula", src, data, out)
    data.write_text('{"校准!C2":1,"校准!C2":2}', encoding="utf-8")
    rejected("duplicate JSON key", "workbook.py", "edit", src, data, out)
    data.write_text(json.dumps({"校准!F2": 36}), encoding="utf-8")
    rejected("cannot overwrite formula", "workbook.py", "edit", src, data, out)
    assert src.read_bytes() == original
    with xlsxwriter.Workbook(folder/"array.xlsx") as wb:
        sheet = wb.add_worksheet("固定")
        sheet.write_column("A1", [5, 6])
        sheet.write_array_formula("B1:B2", "{=A1:A2*2}")
    data.write_text(json.dumps({"固定!B2": "=A2"}), encoding="utf-8")
    rejected("array formula", "workbook.py", "formula", folder/"array.xlsx", data, out)


def recalc(folder):
    src, data, dst = folder/"calibration.xlsx", folder/"fix.json", folder/"saved.xlsx"
    original = src.read_bytes()
    data.write_text(json.dumps({"校准!F2": "=SUM(D2:D4)"}), encoding="utf-8")
    cli("workbook.py", "formula", src, data, dst)
    check_parts(src, dst)
    cli("validate.py", dst, "--final")
    raw = load_workbook(src, data_only=True).active
    assert raw["F2"].value == 18 and raw["F3"].value == 6
    readings = [raw["B"+str(i)].value for i in (2, 3, 4)]
    saved = load_workbook(dst, data_only=True).active
    total = sum(readings)*raw["C2"].value
    assert (saved["F2"].value, saved["F3"].value) == (total, total/len(readings))
    cases = [{"set": {"校准!C2": k}, "expect": {"校准!F2": sum(readings)*k,
             "校准!F3": sum(readings)*k/len(readings)}} for k in (3, 0)]
    data.write_text(json.dumps(cases), encoding="utf-8")
    rows, = cli("workbook.py", "trial", dst, data)
    assert len(rows) == len(cases) and all(r["passed"] for r in rows)
    assert src.read_bytes() == original


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        fixtures.calibration(folder)
        {"draft": draft, "guards": guards, "recalc": recalc}[sys.argv[1]](folder)
