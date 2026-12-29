"""Opt-in native Excel probe on a generated fixture only. Exit 77 if unavailable."""
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook

import fixtures
from round1 import cli
from formula import check_parts, grouped
from formulas import drop_chain
from package_io import save
from scenarios import edit
from workbook import worksheets


def prepare(folder):
    fixtures.calibration(folder)
    src, patch, book = (folder/(n+".xlsx") for n in ("calibration", "patch", "fixture"))
    with ZipFile(src) as z:
        parts, _ = edit(z, {s: (p, state) for p, s, state in worksheets(z)}, {"校准!F2": "=SUM(D2:D4)"}, formulas=True)
        save(z, patch, parts, keep=drop_chain(z, parts))
    check_parts(src, patch)
    cli("cells.py", patch, "校准", "D2", "--bold", "-o", book, local=True)
    with ZipFile(src) as before, ZipFile(book) as after:
        assert grouped(before) == grouped(after)
    return book


def verify(path):
    ws = load_workbook(path, data_only=True).active
    assert ws.title == "校准" and ws["A2"].value == "0034567890123456782"
    assert [ws[k].value for k in ("C2", "D2", "D3", "D4", "F2", "F3")] == [3, 9, 18, 27, 54, 18]
    assert ws["D2"].font.bold and not ws["D3"].font.bold and len(ws._charts) == 1
    formulas = load_workbook(path).active
    assert all(formulas[k].data_type == "f" for k in ("D2", "D3", "D4", "F2", "F3"))
    with ZipFile(path) as book:
        drawings = [n for n in book.namelist() if n.startswith("xl/drawings/drawing") and n.endswith(".xml")]
        assert any("按校准值统计" in "".join(ET.fromstring(book.read(p)).itertext()) for p in drawings)
        print("Shared formula cells after save:", len(grouped(book)))


def main():
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        path = prepare(folder)
        shell = shutil.which("pwsh") or shutil.which("powershell")
        if sys.platform != "win32" or shell is None:
            print("SKIP: fixture ready, Windows, PowerShell and Excel required")
            return 77
        digest = sha256(path.read_bytes()).hexdigest()
        script = Path(__file__).resolve().with_suffix(".ps1")
        result = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-File", str(script), "-Digest", digest],
                                cwd=folder, timeout=120)
        if result.returncode:
            return result.returncode
        assert sha256(path.read_bytes()).hexdigest() == digest
        verify(folder/"roundtrip.xlsx")
        return 0


if __name__ == "__main__":
    sys.exit(main())
