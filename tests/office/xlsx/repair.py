"""Keep ordinary references and healthy groups when repairing Excel-incompatible groups."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook

from dependencies import grouped_book, request
from local import rejected
from round1 import change_cell, cli


def guards(folder, src):
    dst = folder/"refused.xlsx"
    (visible, hidden), = cli("workbook.py", "check", src, local=True, fails=True)
    assert "incompatible_shared" not in visible and hidden["incompatible_shared"] == 1
    assert hidden["examples"][0][0] == "B2" and "repair-shared" in hidden["examples"][0][1]
    report, = cli("validate.py", src, "--final", local=True, fails=True)
    assert len(report["issues"]) == 1 and "repair-shared" in report["issues"][0][1]
    data = request(folder, "'A''组'!A1", "本周收样")
    rejected("repair-shared", "workbook.py", "edit", src, data, dst)
    rejected("repair-shared", "workbook.py", "recalc", src, dst)
    rejected("LibreOffice is required", "workbook.py", "repair-shared", src, dst)
    literal = folder/"literal.xlsx"
    change_cell(src, literal, 2, "B2", lambda c: setattr(c.find("{*}f"), "text", 'LEN("A!A2")'))
    cli("workbook.py", "check", literal, local=True)
    cli("validate.py", literal, "--final", local=True)
    rejected("no sheet-qualified", "workbook.py", "repair-shared", literal, dst)
    for n, (key, issue, change) in enumerate((
        ("B4", "incomplete", lambda c: c.remove(c.find("{*}f"))),
        ("B3", "metadata", lambda c: c.set("cm", "1")),
        ("B2", "protected", lambda c: ET.SubElement(c.getroottree().getroot(), c.tag[:-1]+"sheetProtection")),
        ("B2", "local worksheet", lambda c: setattr(c.find("{*}f"), "text", "'[Else.xlsx]Sheet'!A2")),
        ("B2", "invalid formula range", lambda c: setattr(c.find("{*}f"), "text", "'核对'!A1048576")),
        ("B2", "unsupported formula function", lambda c: setattr(c.find("{*}f"), "text", "UNKNOWN('核对'!A1)")),
    )):
        broken = folder/f"case{n}.xlsx"
        change_cell(src, broken, 2, key, change)
        rejected(issue, "workbook.py", "repair-shared", broken, dst)


def live(folder, src):
    # The wrong cache at B4 must be recomputed. Row-relative, fixed-column
    # references shift, but a fixed-row range stays put.
    mixed, dst = folder/"mixed.xlsx", folder/"fixed.xlsx"
    change_cell(src, mixed, 2, "B2", lambda c: setattr(c.find("{*}f"), "text",
                "LEN('A''组'!$A2)+SUM('A''组'!B$2:B$3)"))
    original = mixed.read_bytes()
    cli("workbook.py", "repair-shared", mixed, dst)
    assert mixed.read_bytes() == original
    cli("workbook.py", "check", dst, local=True)
    cli("validate.py", dst, "--final", local=True)
    with ZipFile(dst) as z:
        a, b = (ET.fromstring(z.read(f"xl/worksheets/sheet{i}.xml")) for i in (1, 2))
        assert len(a.findall('.//{*}f[@t="shared"]')) == 3
        assert a.find('.//{*}f[@ref="C2:C4"]').text == "LEN(A2)"
        assert not b.findall('.//{*}f[@t="shared"]')
    wb = load_workbook(dst)
    sheet = wb["核对"]
    assert sheet.sheet_state == "hidden" and sheet["B1"].value == "=LEN(A1)"
    assert [sheet[f"B{i}"].value for i in (2, 3, 4)] == [
        f"=LEN('A''组'!$A{i})+SUM('A''组'!B$2:B$3)" for i in (2, 3, 4)]
    assert load_workbook(dst, data_only=True)["核对"]["B4"].value == 10
    changed = folder/"changed.xlsx"
    data = request(folder, "'A''组'!A4", "复核样")
    cli("workbook.py", "edit", dst, data, changed)
    after = load_workbook(changed, data_only=True)
    assert [after["核对"][f"B{i}"].value for i in (2, 3, 4)] == [10, 10, 12]
    assert after.active["C4"].value == 3


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        src = grouped_book(folder, broken=True)
        (live if sys.argv[1] == "live" else guards)(folder, src)
