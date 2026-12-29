"""Read outputs independently of the editing commands."""
from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook
from pptx import Presentation

from edit import cli, copy_result, local
from fixture import defense

MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"


def ambiguous(source, folder):
    out = folder/"ambiguous.pptx"
    for option in (["--replace", "86 分"], ["--bold"]):
        error = cli("spot", source, "--slide", 3, "--shape", 3, "--text", "85 分",
                    *option, "-o", out, fails=True)
        assert "unique" in error and not out.exists()


def variant(source, path, wrapped, stale):
    """The second slide is the reordered copy. Change only its last cached point."""
    chart, = [r for r in cli("chart_edit", "list", source) if r["owners"] == [{"slide": 2, "shape": 4}]]
    with ZipFile(source) as z, ZipFile(path, "x") as out:
        main = ET.fromstring(z.read("ppt/presentation.xml"))
        rid = main.findall("{*}sldIdLst/{*}sldId")[1].get("{"+main.nsmap["r"]+"}id")
        rels = ET.fromstring(z.read("ppt/_rels/presentation.xml.rels"))
        part = "ppt/"+next(r.get("Target") for r in rels if r.get("Id") == rid)
        assert part in z.namelist()
        for name in z.namelist():
            data = z.read(name)
            if name == chart["chart"] and stale:
                assert data.count(b">89<") == 1
                data = data.replace(b">89<", b">89.001<")
            if name == part and wrapped:
                root = ET.fromstring(data)
                frame = root.find(".//{*}graphicFrame")
                group = ET.Element(MC+"AlternateContent", nsmap={"mc": MC[1:-1]})
                frame.addprevious(group)
                ET.SubElement(group, MC+"Choice", Requires="p").append(frame)
                ET.SubElement(group, MC+"Fallback").append(deepcopy(frame))
                data = ET.tostring(root)
            out.writestr(name, data)


def caches(source, folder):
    for name, wrapped, stale in [("plain", False, True), ("control", True, False), ("wrapped", True, True)]:
        path = folder/(name+".pptx")
        variant(source, path, wrapped, stale)
        for options in [[], ["--slide", 2]]:
            result = cli("deck", path, "--check", *options, fails=stale)
            if stale:
                rows = list(map(json.loads, result.splitlines()))
                errors = [(s["slide"], e) for s in rows[1:] for e in s["review"]]
                (page, issue), = errors
                assert page == 2 and issue[0] == "chart" and "inconsistent chart cache" in issue[2]
            else:
                assert result[1 if options else 2]["partial"] == [{"kind": "alternate content", "shape": "4"}]
        cli("deck", path, "--slide", 3, "--check")


def check_local(source, result):
    part = "ppt/slides/slide2.xml"
    with ZipFile(source) as before, ZipFile(result) as after:
        assert set(before.namelist()) == set(after.namelist())
        assert [n for n in before.namelist() if before.read(n) != after.read(n)] == [part]
        expected = ET.fromstring(before.read(part))
        size = expected.find(".//{*}sp/{*}txBody/{*}p/{*}r/{*}rPr")
        assert size.get("sz") == "3000"
        size.set("sz", "3200")
        assert ET.tostring(expected) == ET.tostring(ET.fromstring(after.read(part)))


def check_copy(source, result):
    before, after = Presentation(source), Presentation(result)
    assert len(after.slides) == 4 and len(after.slide_masters) == 1
    assert after._element.get("firstSlideNum") == "7"
    assert len({s.notes_slide.part for s in after.slides if s.has_notes_slide}) == 4
    for i, src in enumerate([0, 1, 1, 2]):
        slide, old = after.slides[i], before.slides[src]
        assert slide.notes_slide.notes_text_frame.text == old.notes_slide.notes_text_frame.text
        assert slide.shapes[0].text == old.shapes[0].text
        for page in (slide, slide.notes_slide):
            field, = page.element.findall('.//{*}fld[@type="slidenum"]/{*}t')
            assert field.text == str(7+i)
    with ZipFile(source) as a, ZipFile(result) as b:
        for name in a.namelist():
            if name.startswith(("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/notesMasters/", "ppt/theme/",
                                "ppt/embeddings/", "ppt/charts/")):
                assert a.read(name) == b.read(name), name
    charts = []
    for i, last in [(1, 89), (2, 85)]:
        slide = after.slides[i]
        assert slide.shapes[1].text == f"第三轮均分为 {last} 分"
        chart, = [s.chart for s in slide.shapes if s.has_chart]
        assert list(chart.series[0].values) == [69, 75, last]
        book = chart.part.chart_workbook.xlsx_part
        wb = load_workbook(BytesIO(book.blob))
        assert wb.sheetnames == ["Sheet1", "样本"] and wb["样本"]["A1"].value == 257
        assert [wb["Sheet1"][f"B{row}"].value for row in range(2, 5)] == [69, 75, last]
        assert wb["Sheet1"]["B4"].number_format == "0.00"
        charts.append((chart.part, book))
    assert all(copy is not original for copy, original in zip(*charts))
    cli("deck", result, "--check")


def resave_check(source, folder):
    # Chart values and appearance survive, but an unrelated tab is silently altered.
    same = folder/"identical.pptx"
    same.write_bytes(source.read_bytes())
    report, = cli("roundtrip", source, same)
    assert report["workbooks"] == [2, 2] and not report["changes"] and not report["review"]
    saved = folder/"altered.pptx"
    ppt = Presentation(source)
    chart, = [s.chart for s in ppt.slides[1].shapes if s.has_chart]
    part = chart.part.chart_workbook.xlsx_part
    book = load_workbook(BytesIO(part.blob))
    book["样本"]["A1"] = 258
    buf = BytesIO()
    book.save(buf)
    with ZipFile(source) as src, ZipFile(saved, "x") as dest:
        for name in src.namelist():
            dest.writestr(name, buf.getvalue() if name == str(part.partname).lstrip("/") else src.read(name))
    cli("deck", saved, "--check")
    report = json.loads(cli("roundtrip", source, saved, fails=True))
    assert report["changes"] == [[2, "workbooks"]], report


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        source, small, full = (folder/name for name in ("input.pptx", "local.pptx", "copy.pptx"))
        defense(source)
        original = source.read_bytes()
        local(source, small)
        check_local(source, small)
        ambiguous(source, folder)
        copy_result(source, full)
        check_copy(source, full)
        resave_check(full, folder)
        if os.getenv("OFFICE_SCHEMAS"):
            cli("validate", full, "--schemas", os.environ["OFFICE_SCHEMAS"], "--final")
        caches(full, folder)
        assert source.read_bytes() == original
