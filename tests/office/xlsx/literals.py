"""Excel reads a single layer of _xHHHH_ escapes, including shared underscores."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
import xlsxwriter

from round1 import cli


def literals(folder):
    # Raw texts confirmed by Excel. Keep the expected XML independent of the writer.
    cases = [
        ("ID_x0041_01", "ID_x005F_x0041_01"),
        ("_x005F_x0041_", "_x005F_x005F_x005F_x0041_"),
        ("_x000D_", "_x005F_x000D_"),
        ("_X0041_", "_X0041_"),
        ("_x00ef_", "_x005F_x00ef_"),
        ("_x0041_x0042_", "_x005F_x0041_x005F_x0042_"),
        ("前\r\n后", "前_x000D_\n后"),
        ("前\n后", "前\n后"),
        ("_x003D_1+2", "_x005F_x003D_1+2"),
        ("=2+3", "=2+3"),
    ]
    data, source, imported, edited = (folder/n for n in ("data.csv", "input.xlsx", "imported.xlsx", "edited.xlsx"))
    with data.open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([["编号"]]+[[v] for v, _ in cases])
    with xlsxwriter.Workbook(source) as book:
        ws = book.add_worksheet("数据")
        ws.write_column("A1", ["编号"]+["旧"]*len(cases))
        ws.write_rich_string("B2", "批次", book.add_format({"bold": True}), "已核")
    changes = {f"数据!A{i}": v for i, (v, _) in enumerate(cases, 2)}
    changes["数据!B2"] = "批次已_x0041_核"
    request = folder/"input.json"
    request.write_text(json.dumps(changes), encoding="utf-8")
    cli("import_data.py", data, imported, local=True)
    (stats,), = cli("workbook.py", "edit", source, request, edited, local=True)
    assert stats["validation"] == "local"
    for path in (imported, edited):
        with ZipFile(path) as book:
            root = ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
            assert not root.findall(".//{*}f")
            for i, (_, xml_text) in enumerate(cases, 2):
                assert root.findtext(f'.//{{*}}c[@r="A{i}"]/{{*}}is/{{*}}t') == xml_text, i
        keys = [f"A{i}" for i in range(2, len(cases)+2)]
        rows = cli("cells.py", path, "数据", *keys, local=True)
        assert [r["value"] for r in rows] == [v for v, _ in cases]
    rich, = cli("cells.py", edited, "数据", "B2", local=True)
    assert rich["value"] == changes["数据!B2"] and rich["runs"][1]["bold"]


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        literals(Path(tmp))
