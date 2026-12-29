"""Independent, disposable XLSX checks. Only the trial case launches Calc."""
from copy import copy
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

SCRIPTS = Path(__file__).resolve().parents[3]/"skills/xlsx/scripts"
sys.path.insert(0, str(SCRIPTS))
from scenarios import compare
from workbook import audit


def cli(tool, *args, fails=False, local=False):
    env = {**os.environ, "PATH": ""} if local else None
    result = subprocess.run([sys.executable, SCRIPTS/tool, *args], capture_output=True,
                            encoding="utf-8", timeout=90, env=env)
    assert result.returncode == int(fails), (args, result.stdout, result.stderr)
    return [json.loads(line) for line in result.stdout.splitlines()]


def change_cell(src, dst, sheet, address, modify):
    part = f"xl/worksheets/sheet{sheet}.xml"
    with ZipFile(src) as before, ZipFile(dst, "x") as after:
        root = ET.fromstring(before.read(part))
        modify(root.find(f'.//{{*}}c[@r="{address}"]'))
        for name in before.namelist():
            after.writestr(name, ET.tostring(root) if name == part else before.read(name))


def cache(folder):
    src, cached, missing = (folder/f"{name}.xlsx" for name in ("src", "cached", "missing"))
    with xlsxwriter.Workbook(src) as wb:
        sheet = wb.add_worksheet("读数")
        sheet.write_formula("A1", '=IF(B1=0,"",B1)', None, "stale")
        sheet.write_blank("B1", None, wb.add_format({"bold": True}))
        sheet.write_formula("C1", "=1-1", None, 0)
        sheet.write_formula("D1", "=FALSE()", None, False)
        sheet.write_formula("E1", '=" "', None, " ")
    # Mirror a string cache from Calc. A missing <v> must still fail the audit.
    change_cell(src, cached, 1, "A1", lambda c: c.find("{*}v").clear())
    change_cell(cached, missing, 1, "A1", lambda c: c.remove(c.find("{*}v")))
    with ZipFile(cached) as valid, ZipFile(missing) as invalid:
        assert audit(valid)[0]["missing"] == 0
        assert audit(invalid)[0]["missing"] == 1
    expected = {"读数!A1": "", "读数!B1": None, "读数!C1": 0, "读数!D1": False, "读数!E1": " "}
    result = compare(cached, expected, 0)
    assert result["passed"], result
    swapped = {"读数!A1": None, "读数!B1": "", "读数!C1": False, "读数!D1": 0}
    result = compare(cached, swapped, 0)
    assert result["mismatched"] == list(swapped), result


def style(folder):
    fixtures.style(folder)
    src, dst = folder/"style.xlsx", folder/"bold.xlsx"
    original = src.read_bytes()
    targets = ["C2", "C3", "C4"]
    report = cli("cells.py", src, "读数", *targets, "--bold", "-o", dst, local=True)
    assert [item["cell"] for item in report if item["bold"]] == targets
    assert src.read_bytes() == original
    with ZipFile(src) as before, ZipFile(dst) as after:
        assert before.namelist() == after.namelist()
        part = "xl/worksheets/sheet1.xml"
        assert {n for n in before.namelist() if before.read(n) != after.read(n)} == {part, "xl/styles.xml"}
        assert "校准说明" in after.read("xl/drawings/drawing1.xml").decode()
        assert "$C$2:$C$4" in after.read("xl/charts/chart1.xml").decode()
        old, new = [ET.fromstring(z.read(part)) for z in (before, after)]
        for key in targets:
            path = f'.//{{*}}c[@r="{key}"]'
            new.find(path).set("s", old.find(path).get("s"))
        assert ET.tostring(new) == ET.tostring(old)  # includes formulas and caches
    source = load_workbook(src, rich_text=True).active
    saved = load_workbook(dst, rich_text=True).active
    for row in source:
        for c in row:
            b = saved[c.coordinate]
            font = copy(c.font)
            if c.coordinate in targets:
                font.bold = True
            assert b.font == font and b.fill == copy(c.fill) and b.border == copy(c.border)
            assert b.number_format == c.number_format
    assert saved["E2"].value[-1].font.b and len(saved._charts) == 1
    for n in range(2, 5):
        assert saved[f"A{n}"].value == f"003456789012345678{n}"
        assert saved[f"B{n}"].value == f"00{n}"


def blocked(folder):
    # Inert package markers only. Even a broken guard must not launch an engine.
    fixtures.reading(folder)
    src = folder/"reading.xlsx"
    rels = "xl/worksheets/_rels/sheet1.xml.rels"
    external = b"""<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
        <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"
          Target="other.xlsx" TargetMode="External"/></Relationships>"""
    for part, data, reason in ((rels, external, "linked content"), ("xl/vbaProject.bin", b"", "macro-enabled"),
                               ("xl/pivotCache/pivotCacheDefinition1.xml", b"", "pivot")):
        sample, output = folder/(Path(part).stem+".xlsx"), folder/"unexpected.xlsx"
        sample.write_bytes(src.read_bytes())
        with ZipFile(sample, "a") as book:
            book.writestr(part, data)
        result = subprocess.run([sys.executable, SCRIPTS/"workbook.py", "recalc", sample, output],
                                env={**os.environ, "PATH": ""}, text=True, capture_output=True, timeout=10)
        assert result.returncode == 1 and reason in result.stderr and not output.exists(), result


def trial(folder):
    inputs, judge = folder/"inputs", folder/"judge"
    inputs.mkdir()
    judge.mkdir()
    fixtures.reading(inputs)
    src, draft, fixed, static = inputs/"reading.xlsx", folder/"draft.xlsx", folder/"fixed.xlsx", folder/"static.xlsx"
    original = src.read_bytes()
    raw = load_workbook(src, data_only=True)["记录"]
    base = raw["B2"].value * raw["C2"].value
    rate = raw["C3"].value
    cases = []
    for count in (7, 0, None):
        value = "" if count is None else count * rate
        total = "缺测" if count is None else base + value
        cases.append({"set": {"记录!B3": count}, "expect": {"汇总!B3": value, "汇总!B4": total}})
    rules = judge/"cases.json"
    rules.write_text(json.dumps(cases), encoding="utf-8")

    book = load_workbook(src)
    book["汇总"]["B3"] = """=IF(COUNT('记录'!B3)=0,"",'记录'!B3*'记录'!C3)"""
    book.save(draft)
    cli("workbook.py", "recalc", draft, fixed)
    change_cell(fixed, static, 2, "B3", lambda c: c.remove(c.find("{*}f")))
    assert load_workbook(fixed)["汇总"]["B3"].data_type == "f"
    assert load_workbook(static)["汇总"]["B3"].data_type == "n"
    for p in (src, fixed, static):
        ws = load_workbook(p, data_only=True)["汇总"]
        assert (ws["B3"].value, ws["B4"].value) == (24, 48)
    for p in (src, static):
        rows, = cli("workbook.py", "trial", p, rules, fails=True)
        assert len(rows) == 3 and all(r["mismatched"] == ["汇总!B3", "汇总!B4"] for r in rows)
    rows, = cli("workbook.py", "trial", fixed, rules)
    assert [r["actual"] for r in rows] == [case["expect"] for case in cases]
    assert src.read_bytes() == original


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        {"cache": cache, "style": style, "blocked": blocked, "trial": trial}[sys.argv[1]](Path(tmp))
