"""Independent imports, cross-document rounding, and a formula conversion."""
import csv
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from openpyxl import load_workbook
import xlsxwriter

from local import rejected
from round1 import cli


def intake(folder):
    src, dst = folder/"intake.tsv", folder/"intake.xlsx"
    rows = [
        ["编号", "原文", "采集时间", "浓度"],
        ["0012345678901234567", "=1+2", "2025-03-02T14:06:01+08:00", "0.0025"],
        ["003", "https://example.org", "上午\n复测", "0"],
        ["004", "{=2*2}", "含\t制表符", ""],
        ["", "", "", ""],
    ]
    with src.open("w", encoding="utf-8-sig", newline="") as out:
        csv.writer(out, delimiter="\t").writerows(rows)
    stats, = cli("import_data.py", src, dst, "--number", "浓度", local=True)
    assert stats == {"sheet": "数据", "records": 4, "columns": 4}
    sheet = load_workbook(dst).active
    for i, row in enumerate(sheet, 1):
        assert [c.value for c in row[:3]] == [v or None for v in rows[i-1][:3]]
        assert all(c.data_type != "f" and c.hyperlink is None for c in row)
    assert [c.value for c in sheet["D"]] == ["浓度", 0.0025, 0, None, None]
    assert sheet["B2"].data_type == "s" and sheet["D2"].data_type == "n"
    assert not cli("workbook.py", "check", dst, local=True)[0][0]["formulas"]
    cli("validate.py", dst, "--final", local=True)
    bad, output = folder/"bad.csv", folder/"bad.xlsx"
    for text, issue in (("id,x\n001,"+"字"*32768, "B2"), ("id,x\n001,=1+2", "B2"),
                        ("id,x\n001,1234567890123456", "15 digits"), ("x,x\n5,6", "unique"),
                        ("id,x\n001,1,2", "field count")):
        bad.write_text(text, encoding="utf-8")
        rejected(issue, "import_data.py", "--number", "x", bad, output)
    original = dst.read_bytes()
    assert not cli("import_data.py", src, dst, local=True, fails=True)
    assert dst.read_bytes() == original


def report(path, texts):
    # Minimal Word package, with a split text run and full-width punctuation.
    with ZipFile(path, "x") as z:
        z.writestr("[Content_Types].xml", """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
        <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
        <Override PartName="/word/document.xml"
          ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>""")
        z.writestr("_rels/.rels", """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
        <Relationship Id="rId1" Target="word/document.xml"
        Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"/></Relationships>""")
        body = "".join(f"<w:p><w:r><w:t>抽检</w:t></w:r><w:r><w:t>占比{v}％</w:t></w:r></w:p>" for v in texts)
        z.writestr("word/document.xml",
                   '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   f"<w:body>{body}</w:body></w:document>")


def reconcile(folder):
    with xlsxwriter.Workbook(folder/"source.xlsx") as wb:
        wb.add_worksheet("抽检").write("B2", 0.1235)
    path = folder/"check.json"
    cases = [(["12.4"], "ok"), (["12.3"], "value mismatch"), (["12.4", "12.4"], "ambiguous match")]
    for i, (texts, expected) in enumerate(cases):
        doc = f"report-{i}.docx"
        target = dict(file=doc, text="抽检占比{value}%", scale=100, places=1)
        rule = dict(cell="抽检!B2", expected=0.1235, targets=[target])
        path.write_text(json.dumps(dict(book="source.xlsx", checks=[rule])), encoding="utf-8")
        report(folder/doc, texts)
        before = [(folder/name).read_bytes() for name in ("source.xlsx", doc)]
        (row,), = cli("reconcile.py", path, fails=expected != "ok", local=True)
        assert row["status"] == expected
        assert before == [(folder/name).read_bytes() for name in ("source.xlsx", doc)]


def exchange(folder):
    src, dst, rules = folder/"orders.xlsx", folder/"live.xlsx", folder/"rates.json"
    costs = [10, 71.5, 3.25]
    with xlsxwriter.Workbook(src) as wb:
        ws = wb.add_worksheet("采购")
        ws.write_row("A1", ["批次", "外币", "本币", "汇率"])
        ws.write("D2", 7)
        money = wb.add_format({"num_format": "0.00"})
        for i, cost in enumerate(costs, 2):
            ws.write_string(f"A{i}", f"00{i}")
            ws.write_number(f"B{i}", cost, money)
            ws.write_number(f"C{i}", cost*7, money)
    patch = {f"采购!C{i}": f"=ROUND(B{i}*$D$2,2)" for i in (2, 3, 4)}
    rules.write_text(json.dumps(patch), encoding="utf-8")
    cli("workbook.py", "formula", src, rules, dst, "--replace-values")
    ws = load_workbook(dst).active
    for i in (2, 3, 4):
        assert ws[f"C{i}"].value == patch[f"采购!C{i}"] and ws[f"C{i}"].number_format == "0.00"
        assert ws[f"A{i}"].value == f"00{i}"
    cases = []
    for rate in ("7.22", "6.5"):
        expected = {f"采购!C{i}": float((Decimal(str(cost))*Decimal(rate)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP)) for i, cost in enumerate(costs, 2)}
        cases.append({"set": {"采购!D2": float(rate)}, "expect": expected})
    rules.write_text(json.dumps(cases), encoding="utf-8")
    rows, = cli("workbook.py", "trial", dst, rules)
    assert [r["actual"] for r in rows] == [r["expect"] for r in cases]


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        {"intake": intake, "reconcile": reconcile, "exchange": exchange}[sys.argv[1]](Path(tmp))
