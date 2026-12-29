"""One source edit must not repair unrelated chart series."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
import xlsxwriter

from local import PART, only_sheet
from round1 import cli


def fixture(folder):
    raw, dst = folder/"raw.xlsx", folder/"history.xlsx"
    with xlsxwriter.Workbook(raw) as wb:
        sheet = wb.add_worksheet("测'量")
        sheet.write_row("A1", ["标提", "当前", "历史"])
        sheet.write_column("B2", [4, 5, 6])
        sheet.write_column("C2", [7, 8, 9])
        for where, cols in (("E1", "BC"), ("E20", "C")):
            chart = wb.add_chart({"type": "column"})
            for col in cols:
                chart.add_series({"name": f"='测''量'!${col}$1", "values": f"='测''量'!${col}$2:${col}$4"})
            sheet.insert_chart(where, chart)
    with ZipFile(raw) as before, ZipFile(dst, "x") as after:
        for part in before.namelist():
            data = before.read(part)
            if part.startswith("xl/charts/chart"):
                root = ET.fromstring(data)
                for ref in root.findall(".//{*}val/{*}numRef"):
                    if "$C$2" in ref.findtext("{*}f"):
                        ref.find('.//{*}pt[@idx="1"]/{*}v').text = "88"
                data = ET.tostring(root)
            after.writestr(part, data)
    return dst


def edit(src, dst, cell, value):
    data = dst.with_suffix(".json")
    data.write_text(json.dumps({"'测''量'!"+cell: value}), encoding="utf-8")
    (report,), = cli("workbook.py", "edit", src, data, dst, local=True)
    return report


def issues(src):
    _, result = cli("workbook.py", "check", src, fails=True, local=True)
    assert len(result["charts"]) == 2
    assert all(item["reference"] == "'测''量'!$C$2:$C$4" for item in result["charts"])


def run(folder):
    src = fixture(folder)
    original = src.read_bytes()
    issues(src)
    label = folder/"label.xlsx"
    stats = edit(src, label, "A1", "标题")
    assert stats["validation"] == "local", stats
    only_sheet(src, label)
    for cell, value, role, index in (("B3", 12, "val", 1), ("B1", "本期", "tx", 0)):
        dst = folder/(cell+".xlsx")
        assert edit(src, dst, cell, value)["validation"] == "charts"
        with ZipFile(src) as before, ZipFile(dst) as after:
            part = "xl/charts/chart1.xml"
            assert before.namelist() == after.namelist()
            assert {p for p in before.namelist() if before.read(p) != after.read(p)} == {PART, part}
            old, new = [ET.fromstring(z.read(part)) for z in (before, after)]
            untouched = ".//{*}ser"
            assert ET.tostring(old.findall(untouched)[1]) == ET.tostring(new.findall(untouched)[1])
            target = new.find(untouched)
            assert target.findtext(f'.//{{*}}{role}//{{*}}pt[@idx="{index}"]/{{*}}v') == str(value)
        issues(dst)
    # Both charts read C3. Updating it must refresh both caches.
    both = folder/"both.xlsx"
    assert edit(src, both, "C3", 16)["validation"] == "charts"
    cli("workbook.py", "check", both, local=True)
    assert src.read_bytes() == original


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(tmp))
