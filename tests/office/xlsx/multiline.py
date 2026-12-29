"""Check text caches against the original strings and independently counted lengths."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from lxml import etree as ET
import xlsxwriter

from local import PART, rejected
from round1 import cli
from calc_text import excel_result
from package_io import save
from scenarios import compare, edit
from workbook import copy_book, recalc, worksheets

TEXT = ["前\n后", "前\r后", "前\r\n后", '="a"\n&1+2', "a\tb", "前 后", "foo\nbar\nqux"]


def fixture(folder, rows, *, inspect=False):
    src = folder/"source.xlsx"
    with xlsxwriter.Workbook(src) as wb:
        data = wb.add_worksheet("原文")
        result = wb.add_worksheet("结果")
        for i, value in enumerate(rows, 1):
            data.write_string(f"A{i}", value)
            result.write_formula(f"A{i}", f"=LEN('原文'!A{i})")
            result.write_formula(f"B{i}", f"='原文'!A{i}")
        if inspect:
            result.write_formula("C1", "=ISFORMULA('原文'!A1)")
    return src


def guards(folder):
    src = fixture(folder, TEXT, inspect=True)
    rejected("multiline cell types", "workbook.py", "recalc", src, folder/"bad.xlsx")
    # A different second calculation cannot silently replace a volatile result.
    try:
        excel_result("ID_x005F_x0041_", "结果", "B1", lambda: {("结果", "B1"): "other_x0041_"})
    except ValueError as exc:
        assert "ambiguous" in str(exc)
    else:
        raise AssertionError("different auxiliary result accepted")


def live(folder, escaped):
    rows = TEXT+["ID_x0041_01", "旧"] if escaped else TEXT
    src = fixture(folder, rows)
    if escaped:
        rows[-1] = "_x0041_x0042_"
        with ZipFile(src) as z:
            sheets = {s: (p, state) for p, s, state in worksheets(z)}
            parts, _ = edit(z, sheets, {f"原文!A{len(rows)}": rows[-1]})
            src = folder/"inline.xlsx"
            save(z, src, parts)
    before = src.read_bytes()
    draft, output = folder/"draft.xlsx", folder/"result.xlsx"
    with ZipFile(src) as z:
        copy_book(z, draft)
        with ZipFile(draft) as staged:
            root = ET.fromstring(staged.read(PART))
            assert root.findtext('.//{*}c[@r="A4"]/{*}f') == '"="&CHAR(34)&"a"&CHAR(34)&CHAR(10)&"&1+2"'
        with patch("workbook.subprocess.run", wraps=subprocess.run) as calls:
            stats = recalc(z, output, 60)
            assert stats[0]["formulas"] == 0 and stats[1]["formulas"] == 2*len(rows)
            formats = [c.args[0][c.args[0].index("--convert-to")+1] for c in calls.call_args_list]
            assert formats == (["xlsx", "fods"] if escaped else ["xlsx"]), formats
        with ZipFile(output) as result:
            changed = {n for n in z.namelist() if z.read(n) != result.read(n)}
            assert changed == {"xl/worksheets/sheet2.xml"}
    assert src.read_bytes() == before
    expected = {f"结果!A{i}": len(v) for i, v in enumerate(rows, 1)}
    for sheet, col in (("原文", "A"), ("结果", "B")):
        expected.update({f"{sheet}!{col}{i}": v for i, v in enumerate(rows, 1)})
    report = compare(output, expected, 0)
    assert report["passed"], report
    keys = [f"B{i}" for i in range(1, len(rows)+1)]
    result = cli("cells.py", output, "结果", *keys, local=True)
    assert [r["value"] for r in result] == rows
    assert [r["formula"] for r in result] == [f"'原文'!A{i}" for i in range(1, len(rows)+1)]


if __name__ == "__main__":
    if sys.argv[1] == "guards":
        with TemporaryDirectory() as tmp:
            guards(Path(tmp))
    else:
        for escaped in (False, True):
            with TemporaryDirectory() as tmp:
                live(Path(tmp), escaped)
