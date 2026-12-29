"""Test the native return-file judge with synthetic XML, without claiming an Excel run."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET

from local import PART
from native import prepare, verify
from format_checks import X


def sample(src, dst, fault):
    with ZipFile(src) as book, ZipFile(dst, "x") as result:
        for part in book.namelist():
            data = book.read(part)
            if part == PART:
                root = ET.fromstring(data)
                for key, value in {"C2": 3, "D2": 9, "D3": 18, "D4": 27, "F2": 54, "F3": 18}.items():
                    cell = root.find(f'.//{{*}}c[@r="{key}"]')
                    cache = cell.find("{*}v")
                    if cache is None:
                        cache = ET.SubElement(cell, X+"v")
                    cache.text = str(value)
                    if key.startswith("D"):
                        formula = cell.find("{*}f")
                        if fault == "expanded":
                            formula.attrib.clear()
                            formula.text = "B"+key[1]+"*$C$2"
                        else:
                            formula.set("si", "0")
                if fault == "flattened":
                    inline = root.find('.//{*}c[@r="H2"]/{*}is')
                    inline.clear()
                    ET.SubElement(inline, X+"t").text = "批次已复核"
                data = ET.tostring(root)
            if part == "xl/worksheets/sheet2.xml":
                root = ET.fromstring(data)
                for i in (2, 3, 4):
                    cell = root.find(f'.//{{*}}c[@r="B{i}"]')
                    cell.find("{*}v").text = str(9*(i-1))
                    if fault == "constant" and i == 4:
                        cell.remove(cell.find("{*}f"))
                data = ET.tostring(root)
            if part.endswith("/chart1.xml"):
                root = ET.fromstring(data)
                for point in root.findall(".//{*}val//{*}pt"):
                    i = int(point.get("idx"))
                    point.find("{*}v").text = "99" if fault == "stale" and i == 1 else str(9*(i+1))
                data = ET.tostring(root)
            result.writestr(part, data)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        src = prepare(folder)
        for fault, message in (("renumbered", None), ("expanded", "lost shared cells"), ("stale", "incorrect chart cache"),
                               ("flattened", "lost rich text runs"), ("constant", "lost hidden reference")):
            dst = folder/(fault+".xlsx")
            sample(src, dst, fault)
            try:
                verify(dst)
            except AssertionError as exc:
                assert message and str(exc) == message, exc
            else:
                assert message is None, fault
