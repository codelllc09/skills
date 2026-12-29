"""Model acceptance tests. Never use a submitted formula to compute its expected value."""
from datetime import datetime
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook

import models
from local import PART, rejected
from round1 import cli
from package_io import save
from scenarios import compare, edit
from workbook import worksheets


def payload(folder, value):
    path = folder/"data.json"
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def dates(folder, live):
    models.dates(folder)
    day = {"周转!B2": {"date": "2024-02-29"}}
    for year, number in ((1900, 45351), (1904, 43889)):
        src, draft = folder/f"dates-{year}.xlsx", folder/f"draft-{year}.xlsx"
        if live:
            rules = [{"set": day, "expect": {"周转!C2": 3, "周转!D2": {"date": "2024-03-02"}}}]
            rows, = cli("workbook.py", "trial", src, payload(folder, rules))
            assert rows[0]["actual"] == rules[0]["expect"]
            continue
        with ZipFile(src) as book:
            parts, stats = edit(book, {s: (p, state) for p, s, state in worksheets(book)}, day, allow_local=True)
            assert stats is None
            save(book, draft, parts)
        with ZipFile(draft) as z:
            sheet = ET.fromstring(z.read(PART))
            assert int(sheet.findtext('.//{*}c[@r="B2"]/{*}v')) == number
        assert load_workbook(draft).active["B2"].value == datetime(2024, 2, 29)
        assert compare(draft, day, 0)["passed"]
        assert not compare(draft, {"周转!B2": "2024-02-29"}, 0)["passed"]
    for ref, value, reason in (("B2", "2023-02-29", "invalid calendar date"),
                               ("B2", "2024-2-9", "YYYY-MM-DD"), ("A1", "2024-02-29", "date-formatted")):
        rule = {"周转!"+ref: {"date": value}}
        rejected(reason, "workbook.py", "edit", src, payload(folder, rule), folder/"bad.xlsx")


def dilution(folder):
    models.dilution(folder)
    src, out = folder/"dilution.xlsx", folder/"scaled.xlsx"
    source = load_workbook(src, data_only=True).active
    results = [c.value*3 for c in source["A"][1:]]
    cli("workbook.py", "edit", src, payload(folder, {"浓度!D2": 3}), out)
    ws = load_workbook(out, data_only=True).active
    assert [c.value for c in ws["B"][1:]] == results and ws["C2"].value == sum(results)
    assert load_workbook(out).active["B2"].value.ref == "B2:B4"


def quality(folder):
    models.quality(folder)
    src, out = folder/"quality.xlsx", folder/"filtered.xlsx"
    formula = "=SUMIF('A''组 读数'!$A$2:$A$5,A2,'A''组 读数'!$B$2:$B$5)"
    cli("workbook.py", "formula", src, payload(folder, {"汇总!B2": formula}), out)
    with ZipFile(src) as a, ZipFile(out) as b:
        assert a.read(PART) == b.read(PART)
    rows = list(load_workbook(src, data_only=True).active.values)[1:]
    passed = sum(n for status, n in rows if status == "合格")
    assert load_workbook(out, data_only=True)["汇总"]["B2"].value == passed
    rules = [{"set": {"汇总!A2": "复验", "'A''组 读数'!B3": 11}, "expect": {"汇总!B2": 12}}]
    result, = cli("workbook.py", "trial", out, payload(folder, rules))
    assert result[0]["actual"] == rules[0]["expect"]


def alarms(folder):
    models.alarms(folder)
    src, out = folder/"alarms.xlsx", folder/"corrected.xlsx"
    cli("workbook.py", "check", src, local=True)
    report, = cli("workbook.py", "verify", src, fails=True)
    assert set(report["stale_cells"]) == {"温控!B2", "温控!B3", "温控!C2"}
    cli("workbook.py", "recalc", src, out)
    book = load_workbook(out, data_only=True)
    assert book["参数"].sheet_state == "hidden"
    flags = [row[1] for row in list(book["温控"].values)[1:]]
    assert all(type(v) is bool for v in flags) and flags == [False, True, False]
    assert book["温控"]["C2"].value == sum(flags)


def defects(folder):
    models.defect_rate(folder)
    src, out = folder/"defects.xlsx", folder/"safe.xlsx"
    assert load_workbook(src, data_only=True).active["C2"].data_type == "e"
    cli("workbook.py", "formula", src, payload(folder, {"抽检!C2": '=IF(A2=0,"",B2/A2)'}), out)
    assert compare(out, {"抽检!C2": ""}, 0)["passed"]
    assert load_workbook(out).active["C2"].number_format == "0.0%"
    rules = [{"set": {"抽检!A2": 8, "抽检!B2": n}, "expect": {"抽检!C2": n/8}} for n in (0, 1)]
    rows, = cli("workbook.py", "trial", out, payload(folder, rules))
    assert [r["actual"] for r in rows] == [r["expect"] for r in rules]


def template(folder, live):
    models.template(folder)
    src, draft, out = folder/"accept.xltx", folder/"book.xlsx", folder/"accepted.xlsx"
    original = src.read_bytes()
    cli("package_io.py", src, draft, local=True)
    assert src.read_bytes() == original and not load_workbook(draft).template
    changes = {}
    for i in (2, 3):
        changes[f"验收!E{i}"] = f"=MAX(0,B{i}-A{i})"
        changes[f"验收!C{i}"] = f'=IF(B{i}<=A{i},"通过","超限")'
    if not live:
        rejected("missing", "workbook.py", "formula", draft, payload(folder, changes), out)
        for key, error in (("C4", "missing template rows"), ("G2", "outside"), ("C6", "outside")):
            data = payload(folder, {"验收!"+key: "=A2"})
            rejected(error, "workbook.py", "formula", "--fill-missing", draft, data, out)
        return
    cli("workbook.py", "formula", draft, payload(folder, changes), out, "--fill-missing")
    cli("validate.py", out, "--final")
    with ZipFile(draft) as before, ZipFile(out) as after:
        assert set(before.namelist()) == set(after.namelist())
        assert {n for n in before.namelist() if before.read(n) != after.read(n)} == {PART}
        row = ET.fromstring(after.read(PART)).find('.//{*}row[@r="2"]')
        assert [c.get("r") for c in row.findall("{*}c")] == [col+"2" for col in "ABCDEF"]
    ws = load_workbook(out, data_only=True).active
    assert (ws["C2"].value, ws["E2"].value, ws["C3"].value, ws["E3"].value) == ("通过", 0, "超限", 1)
    assert ws["C1"].comment.text == "等于上限算通过" and ws["A5"].value == "签字"
    assert str(ws.data_validations.dataValidation[0].sqref) == "D2:D3"


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        dates(folder, sys.argv[1] == "live")
        template(folder, sys.argv[1] == "live")
        if sys.argv[1] == "live":
            for check in (dilution, quality, alarms, defects):
                check(folder)
