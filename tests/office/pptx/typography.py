"""Font checks are read-only and report uncertainty separately from a confirmed substitution."""
import json
import os
from pathlib import Path
from shutil import which
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lxml import etree as ET
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.oxml.ns import qn
from pptx.util import Inches

from edit import SCRIPTS, cli

sys.path.insert(0, str(SCRIPTS))
from font_inventory import inventory, missing_glyphs
from fonts import compare_pdf, same_face


def add_text(container, value, latin, east):
    box = container.add_textbox(*map(Inches, [1, 1, 6, .8]))
    run = box.text_frame.paragraphs[0].add_run()
    run.text, run.font.name = value, latin
    ET.SubElement(run._r.get_or_add_rPr(), qn("a:ea"), typeface=east)
    return box.shape_id


def fixture(path):
    deck = Presentation()
    first = deck.slides.add_slide(deck.slide_layouts[1])
    first.shapes.title.text = "测试 A12"
    first.placeholders[1].text = "说明 B34"
    add_text(first.shapes, "Normal 123", "Alpha", "NotUsed")
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide._element.set("show", "0")
    group = slide.shapes.add_group_shape()
    bad = add_text(group.shapes, "测验", "NotUsed", "Alpha")
    table = slide.shapes.add_table(2, 1, *map(Inches, [1, 2, 3, 1]))
    cell = table.table.cell(0, 0)
    cell.text = "Year 2026"
    cell.text_frame.paragraphs[0].runs[0].font.name = "AbsentTable"
    data = CategoryChartData()
    data.categories = ["甲", "乙"]
    data.add_series("总数", [12, 13])
    chart = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, *map(Inches, [1, 4, 5, 2]), data)
    axis = chart.chart.part._element.find(".//{*}catAx")
    props = ET.SubElement(axis, qn("c:txPr"))
    ET.SubElement(props, qn("a:bodyPr"))
    para = ET.SubElement(ET.SubElement(props, qn("a:p")), qn("a:pPr"))
    ET.SubElement(ET.SubElement(para, qn("a:defRPr")), qn("a:ea"), typeface="AbsentChart")
    deck.save(path)
    return bad, table.shape_id, chart.shape_id


def check_inventory():
    raw = "Alpha,Alias\t20-7e 100-104\nAlpha\t103-106 6d4b\n"
    with patch("font_inventory.subprocess.check_output", return_value=raw):
        data = inventory()
    assert data["aliases"] == {"Alias": "Alpha"}
    assert list(missing_glyphs("A测验Ć", data["coverage"]["Alpha"])) == ["U+9A8C"]
    for bad in ["FF-0", "0-110000", "2-xx"]:
        try:
            list(missing_glyphs("X", bad))
        except ValueError:
            continue
        raise AssertionError(bad)


def check_pdf_match():
    assert same_face("Arial-BoldMT", "Arial")
    assert same_face("TimesNewRomanPSMT", "Times New Roman")
    assert not same_face("ArialNarrow", "Arial")
    records = {(2, "table", "SimSun"): {"五月", "六月", "七月", "八月"},
               (3, "chart", "Alpha"): {"五月"}}
    output = []
    result = compare_pdf(records, {"五月": {"Unknown"}, "六月": {"SimSun"},
                                  "七月": {"Alpha", "SimSun"}, "八月": {"Different"}}, {}, output)
    assert result == dict(matched=2, candidates=4)
    assert output == [dict(shape=2, kind="table", font="SimSun", reason="rendered_font", actual="Different")]


def rendered(tmp):
    # Optional independent export exercises Poppler without relying on any named fallback.
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    add_text(slide.shapes, "ProbeABC123", "PptxMissingTestFace", "Unused")
    path = tmp/"render.pptx"
    deck.save(path)
    target = tmp/"families.json"
    target.write_text('["PptxMissingTestFace"]')
    subprocess.run([which("libreoffice") or "soffice", "-env:UserInstallation="+(tmp/"profile").as_uri(),
                    "--headless", "--convert-to", "pdf", "--outdir", tmp, path], check=True, timeout=60)
    row = json.loads(cli("fonts", path, "--target", target, "--pdf", path.with_suffix(".pdf"), fails=True))
    issue, = row["issues"]
    assert issue["reason"] == "rendered_font" and issue["actual"]
    assert row["coverage_unknown"] == ["PptxMissingTestFace"]


def main(tmp):
    check_inventory()
    check_pdf_match()
    source, target = tmp/"test.pptx", tmp/"target.json"
    group, table, chart = fixture(source)
    before = source.read_bytes()
    target.write_text(json.dumps({"families": ["SimSun", "Calibri", "Alpha"], "aliases": {"宋体": "SimSun"},
                                  "coverage": {"Alpha": "20-7e 6d4b", "Calibri": "20-7e"}}))
    first, = cli("fonts", source, "--target", target, "--slide", "1")
    assert not first["issues"] and set(first["fonts"]) == {"Alpha", "Calibri", "宋体"}
    assert first["coverage_unknown"] == ["宋体"]
    rows = cli("fonts", source, "--target", target, fails=True)
    clean, hidden = map(json.loads, rows.splitlines())
    assert clean == first and hidden["hidden"] and hidden["slide"] == 2
    issues = {i["shape"]: i for i in hidden["issues"]}
    assert set(issues) == {group, table, chart}
    assert issues[group]["codepoints"] == ["U+9A8C"]
    assert issues[table]["reason"] == "missing_family" and issues[table]["kind"] == "table"
    assert issues[chart]["font"] == "AbsentChart" and issues[chart]["kind"] == "chart"
    assert "NotUsed" not in rows and source.read_bytes() == before
    if os.getenv("OFFICE_RENDER") == "1" and which("pdftohtml"):
        rendered(tmp)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        main(Path(directory).resolve())
