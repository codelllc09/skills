"""Opt-in native Excel probe on a generated fixture only. Exit 77 if unavailable."""
import argparse
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook

import fixtures
from dependencies import request
from round1 import cli
from formula import check_parts, grouped
from formulas import drop_chain, repair_shared
from package_io import save
from scenarios import edit
from workbook import audit, worksheets


def prepare(folder, case="calibration"):
    if case == "table":
        from table_cases import fixture
        src, dst = folder/"table.xlsx", folder/"fixture.xlsx"
        fixture(src)
        with ZipFile(src) as z:
            sheets = {s: (p, state) for p, s, state in worksheets(z)}
            parts, _ = edit(z, sheets, {"收样!B3": "Qty (pcs)"})
            save(z, dst, parts)
        cli("workbook.py", "check", dst, local=True)
        return dst
    if case == "spill":
        from spill_cases import matrix
        src, dst, data = folder/"matrix.xlsx", folder/"fixture.xlsx", folder/"criteria.json"
        matrix(src)
        data.write_text(json.dumps({"复验!C4": 1, "复验!C7": 1, "复验!B4": 13}), encoding="utf-8")
        (row,), = cli("workbook.py", "edit", src, data, dst, local=True)
        assert row["resized"] == {"E3": "E3:F8", "L3": "L3:L6"}
        return dst
    fixtures.calibration(folder, native=True)
    src, patch, book = (folder/(n+".xlsx") for n in ("fixed", "patch", "fixture"))
    # Use the same repair as the CLI. Excel supplies the calculation engine here.
    with ZipFile(folder/"calibration.xlsx") as z:
        sheets = {s: (p, state) for p, s, state in worksheets(z)}
        save(z, src, repair_shared(z, sheets))
    data = request(folder, "校准!H2", "批次已复核")
    (report,), = cli("workbook.py", "edit", src, data, folder/"text.xlsx", local=True)
    assert report["validation"] == "local"
    with ZipFile(folder/"text.xlsx") as z:
        parts, _ = edit(z, sheets, {"校准!F2": "=SUM(D2:D4)"}, formulas=True)
        save(z, patch, parts, keep=drop_chain(z, parts))
    check_parts(folder/"text.xlsx", patch)
    cli("cells.py", patch, "校准", "D2", "--bold", "-o", book, local=True)
    with ZipFile(src) as before, ZipFile(book) as after:
        assert grouped(before) == grouped(after)
    return book


def verify(path, case="calibration"):
    if case == "spill":
        with ZipFile(path) as archive:
            stats, = audit(archive)
            assert stats["checked_spills"] == stats["spills"] == 8
            assert not (stats.get("stale_spills") or stats["missing"] or stats["errors"])
        sheet = load_workbook(path, data_only=True).active
        assert [sheet[k].value for k in ("B3", "H3", "I3", "J3", "K3", "L7", "M7", "M8", "O5")] == [
            4, 44, 5, 2, 5, 33, 4, -4, 16]
        assert sheet["E7"].value == "0012345678901234505" and sheet["E8"].value is None
        print("FILTER, UNIQUE, SORT, SEQUENCE, four summaries and text IDs OK")
        return
    if case == "table":
        tables = load_workbook(path, data_only=True)
        sheet, report = tables["收样"], tables["汇总"]
        table = sheet.tables["Lines"]
        assert sheet["B3"].value == table.tableColumns[1].name == "Qty (pcs)"
        assert "Qty (pcs)" in table.tableColumns[3].calculatedColumnFormula.text
        assert sheet["B3"].comment.text == "含复验件" and sheet.data_validations.count == 1
        assert sheet["A4"].value == "0012345678901234560"
        assert [sheet[k].value for k in ("D4", "D8", "D9")] == [30, 16, 111]
        assert [report[k].value for k in ("B2", "B3", "B4", "B5")] == [111, 15, 15, "Lines[数量]"]
        model = load_workbook(path)
        assert "Qty (pcs)" in model["收样"]["D8"].value and "Qty (pcs)" in model["汇总"]["B3"].value
        with ZipFile(path) as archive:
            assert not any(r.get("invalid_tables") for r in audit(archive))
            assert any("按到样日统计" in "".join(ET.fromstring(archive.read(n)).itertext())
                       for n in archive.namelist() if n.startswith("xl/drawings/drawing") and n.endswith(".xml"))
        print("Table references, new row, totals, comment, validation and drawing OK")
        return
    saved = load_workbook(path, data_only=True, rich_text=True)
    ws = saved.active
    assert ws.title == "校准" and ws["A2"].value == "0034567890123456782"
    assert [ws[k].value for k in ("C2", "D2", "D3", "D4", "F2", "F3")] == [3, 9, 18, 27, 54, 18]
    assert ws["D2"].font.bold and not ws["D3"].font.bold and len(ws._charts) == 1
    for key, text in (("H2", "已复核"), ("H3", "已核")):
        rich = ws[key].value
        assert str(rich) == "批次"+text and len(rich) == 2, "lost rich text runs"
        assert str(rich[0]) == "批次" and str(rich[1]) == text and rich[1].font.bold, "wrong emphasis"
        assert rich[1].font.color.rgb == "FF803400", "wrong emphasis color"
    assert saved["核对"].sheet_state == "hidden"
    assert [saved["核对"][f"B{i}"].value for i in (2, 3, 4)] == [9, 18, 27], "wrong hidden results"
    model = load_workbook(path)
    for i in (2, 3, 4):
        assert model["核对"][f"B{i}"].value in (f"=校准!D{i}", f"='校准'!D{i}"), "lost hidden reference"
    formulas = model.active
    assert [formulas[k].value for k in ("D2", "D3", "D4", "F2", "F3")] == [
        "=B2*$C$2", "=B3*$C$2", "=B4*$C$2", "=SUM(D2:D4)", "=F2/COUNT(D2:D4)"]
    with ZipFile(path) as book:
        drawings = [n for n in book.namelist() if n.startswith("xl/drawings/drawing") and n.endswith(".xml")]
        assert any("按校准值统计" in "".join(ET.fromstring(book.read(p)).itertext()) for p in drawings)
        # Excel can renumber si. Require the same range, leader and followers.
        group = grouped(book)
        assert [key for key, _, _ in group] == ["D2", "D3", "D4"], "lost shared cells"
        assert group[0][1].get("ref") == "D2:D4" and group[0][2] == "B2*$C$2"
        assert len({attrs["si"] for _, attrs, _ in group}) == 1
        assert all("ref" not in attrs and not text for _, attrs, text in group[1:])
        chart, = [p for p in book.namelist() if p.endswith("/chart1.xml")]
        ref, = ET.fromstring(book.read(chart)).findall(".//{*}val/{*}numRef")
        assert ref.findtext("{*}f") in ("校准!$D$2:$D$4", "'校准'!$D$2:$D$4")
        cache = ref.find("{*}numCache")
        assert cache.find("{*}ptCount").get("val") == "3"
        points = [(int(pt.get("idx")), Decimal(pt.findtext("{*}v"))) for pt in cache.findall("{*}pt")]
        assert sorted(points) == [(0, 9), (1, 18), (2, 27)], "incorrect chart cache"
    print("Shared D2:D4, totals 54 and 18, chart points, rich text, drawing and hidden references OK")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=("calibration", "table", "spill"), default="calibration")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--prepare", type=Path, help="generate inputs in a new directory without starting Excel")
    action.add_argument("--verify", type=Path, help="check the returned XLSX without starting Excel")
    args = parser.parse_args()
    if args.prepare:
        args.prepare.mkdir(mode=0o700)
        print(sha256(prepare(args.prepare, args.case).read_bytes()).hexdigest())
        return 0
    if args.verify:
        verify(args.verify, args.case)
        return 0
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        path = prepare(folder, args.case)
        shell = shutil.which("pwsh") or shutil.which("powershell")
        if sys.platform != "win32" or shell is None:
            print("SKIP: fixture ready, Windows, PowerShell and Excel required")
            return 77
        digest = sha256(path.read_bytes()).hexdigest()
        script = Path(__file__).resolve().with_suffix(".ps1")
        result = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-File", str(script), "-Digest", digest,
                                 "-Case", args.case],
                                cwd=folder, timeout=120)
        if result.returncode:
            return result.returncode
        assert sha256(path.read_bytes()).hexdigest() == digest
        verify(folder/"roundtrip.xlsx", args.case)
        return 0


if __name__ == "__main__":
    sys.exit(main())
