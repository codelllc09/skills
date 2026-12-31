"""Second-round scenarios. Only the selected parts may change in local edits."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from pptx import Presentation

from edit import SCRIPTS, batch, cli
from samples import P14, objects, pictures, sections, structured


def small_path(source, output):
    """A title edit needs neither a renderer nor XML from any other slide."""
    probe = """
import sys
sys.path.insert(0, sys.argv.pop(1))
for name in ("pptx", "openpyxl", "deck", "validate", "PIL"):
    sys.modules[name] = None
import spot
read = spot.xml
def local(package, path):
    assert path in ("ppt/presentation.xml", "ppt/_rels/presentation.xml.rels", "ppt/slides/slide1.xml"), path
    return read(package, path)
spot.xml = local
spot.main()
"""
    data = subprocess.check_output([sys.executable, "-c", probe, SCRIPTS, source, "--slide", "1",
                                    "--title", "--size", "27", "--color", "164152", "-o", output],
                                   env={**os.environ, "PATH": ""}, timeout=30)
    result = json.loads(data)
    assert result["shape"] == 2 and result["runs"] == [
        dict(paragraph=1, text="秋季报告", size=27, color="164152")]
    assert Presentation(output).slides[0].placeholders[0].text == "正文保留"


def template(source, folder):
    path, output = folder/"input.potx", folder/"from-template.pptx"
    with ZipFile(source) as original, ZipFile(path, "x") as out:
        for name in original.namelist():
            data = original.read(name)
            if name == "[Content_Types].xml":
                data = data.replace(b"presentationml.presentation.main+xml", b"presentationml.template.main+xml")
            out.writestr(name, data)
    before = path.read_bytes()
    _, info = cli("deck", path, "--slide", 1)
    assert info["objects"][0]["text"] == "秋季报告"
    cli("spot", path, "--slide", 1, "--title", "--bold", "-o", output)
    assert before == path.read_bytes()
    cli("validate", output, "--final")
    assert Presentation(output).slides[0].placeholders[100].text_frame.paragraphs[0].runs[0].font.bold
    with ZipFile(path) as old, ZipFile(output) as new:
        assert set(old.namelist()) == set(new.namelist())
        assert {n for n in old.namelist() if old.read(n) != new.read(n)} == {
            "[Content_Types].xml", "ppt/slides/slide1.xml"}


def local(folder):
    source = folder/"structured.pptx"
    structured(source)
    original = source.read_bytes()
    small_path(source, folder/"small.pptx")
    template(source, folder)
    _, info = cli("deck", source, "--slide", 1)
    assert [(s["placeholder"], s["placeholder_type"]) for s in info["objects"]] == [(100, "title"), (0, "obj")]
    jobs = [
        (1, ["--title", "--text", "秋季报告", "--replace", "冬季报告"]),
        (2, ["--shape", 2, "--text", "第三季度", "--replace", "第四季度"]),
        (2, ["--shape", 3, "--cell", "2,2", "--text", "35", "--replace", "36"]),
        (2, ["--notes", "--text", "样本", "--replace", "来源"]),
        (2, ["--shape", 5, "--text", "申请截止日", "--italic"]),
    ]
    for number, (page, args) in enumerate(jobs, 3):
        output = folder/f"CN{number}.pptx"
        cli("spot", source, "--slide", page, *args, "-o", output)
        part = "notesSlides/notesSlide" if number == 6 else "slides/slide"
        with ZipFile(source) as before, ZipFile(output) as after:
            assert set(before.namelist()) == set(after.namelist())
            assert [n for n in before.namelist() if before.read(n) != after.read(n)] == [f"ppt/{part}{page}.xml"]
        slide = Presentation(output).slides[page-1]
        if number == 3:
            assert slide.placeholders[100].text == "冬季报告" and slide.placeholders[0].text == "正文保留"
        elif number == 4:
            box = slide.shapes[0]
            assert box.text == "本期为第四季度，详见附录"
            link = box.text_frame.paragraphs[0].runs[-1]
            assert link.text == "附录" and link.hyperlink.address == "https://example.org/appendix"
        elif number == 5:
            table = slide.shapes[1].table
            assert table.cell(0, 0).is_merge_origin and table.cell(0, 1).is_spanned
            assert [cell.text for cell in table.rows[1].cells] == ["35", "36"]
        elif number == 6:
            assert slide.notes_slide.notes_text_frame.text == "请先说明来源。\n再展示结果。"
        else:
            runs = slide.shapes[2].shapes[0].text_frame.paragraphs[0].runs
            assert [(r.text, r.font.bold, r.font.italic) for r in runs] == [
                ("申请", False, True), ("截止", True, True), ("日", False, True), ("不变", False, None)]
    rejected = folder/"rejected.pptx"
    # A visual heading may be a plain text box. Never guess among zero or two title slots.
    duplicate = folder/"two-titles.pptx"
    deck = Presentation(source)
    deck.slides[0].placeholders[0].element.find(".//{*}ph").set("type", "ctrTitle")
    deck.save(duplicate)
    for path, page, count in [(source, 2, 0), (duplicate, 1, 2)]:
        error = cli("spot", path, "--slide", page, "--title", "--bold", "-o", rejected, fails=True)
        assert f"title placeholder (found {count})" in error and "--shape ID" in error, error
        assert f"--slide {page} --objects top" in error and not rejected.exists()
    for args, message in [
        (["--shape", 5, "--text", "申请截止", "--replace", "报名"], "merge different formats"),
        (["--shape", 3, "--cell", "1,2", "--bold"], "top-left"),
        (["--shape", 2, "--text", "附录", "--link", "https://example.org/other"], "click action"),
        (["--shape", 2, "--text", "本期", "--link", "file:///local"], "HTTP"),
    ]:
        assert message in cli("spot", source, "--slide", 2, *args, "-o", rejected, fails=True)
        assert not rejected.exists()
    plan = folder/"steps.json"
    plan.write_text(json.dumps([["--slide", "1", "--title", "--bold"],
                                ["--slide", "2", "--notes", "--text", "没有", "--italic"]]))
    assert "edit 2" in cli("spot", source, "--batch", plan, "-o", rejected, fails=True)
    assert not rejected.exists() and source.read_bytes() == original
    linked = folder/"linked.pptx"
    url = "https://example.org/report"
    batch(source, linked, [
        ["--slide", "2", "--shape", "2", "--text", "第三季度", "--link", url],
        ["--slide", "2", "--notes", "--level", "0", "--bold"],
    ])
    report, = cli("spot", linked, "--slide", 2, "--shape", 2)
    assert [(r["text"], r["link"]) for r in report["runs"] if "link" in r] == [
        ("第", url), ("三", url), ("季度", url), ("附录", "https://example.org/appendix")]
    notes = Presentation(linked).slides[1].notes_slide.notes_text_frame
    assert [(p.level, p.runs[0].font.bold) for p in notes.paragraphs] == [(0, True), (1, None)]
    assert source.read_bytes() == original


def inspect(folder):
    objects(folder)
    _, math, diagram, embed = cli("deck", folder/"objects.pptx", "--check")
    assert all(s["partial"] for s in [math, diagram, embed])
    assert [(item["kind"], item["runs"]) for item in math["supplement"]] == [
        ("alternate content", ["总量"]), ("equation", ["x+y"])]
    assert diagram["supplement"][0]["labels"] == ["报名", "复核", "录取"]
    assert embed["supplement"][0]["program"] == "PowerPoint.Show.12"
    _, *summaries = cli("deck", folder/"objects.pptx", "--check", "--summary")
    for brief, full in zip(summaries, [math, diagram, embed], strict=True):
        for key in ("slide", "hidden", "layout", "partial", "supplement", "review"):
            assert brief[key] == full[key]
    if os.getenv("OFFICE_RENDER") == "1":
        _, page = cli("deck", folder/"objects.pptx", "--slide", 1, "--preview", folder/"math", "--summary")
        equation, = [item for item in page["partial"] if item["kind"] == "equation"]
        assert "PowerPoint" in equation["preview"] and page["supplement"] == math["supplement"]
    # The compatibility branch is invisible to the shapes API but shares this ID.
    deck = Presentation(folder/"objects.pptx")
    extra = deck.slides[0].shapes.add_textbox(0, 0, 100, 100)
    extra.element.find(".//{*}cNvPr").set("id", math["supplement"][0]["shape"])
    deck.save(folder/"collision.pptx")
    assert "ambiguous IDs" in cli("deck", folder/"collision.pptx", "--slide", 1, "--objects", "2", fails=True)
    pictures(folder)
    cli("deck", folder/"inherited.pptx", "--check")
    failure = cli("deck", folder/"missing.pptx", "--slide", 1, "--check", fails=True)
    assert json.loads(failure.splitlines()[-1])["review"] == [["missing picture geometry", 3]]


def axes(folder):
    """The chart schema accepts some values that prevent native PowerPoint opening a deck."""
    chart = "ppt/charts/chart1.xml"
    with ZipFile(folder/"source.pptx") as z:
        original = {n: z.read(n) for n in z.namelist()}
    for i, (left, right, count) in enumerate([
        (2226939960, 2180972856, 2), (1, 2**31, 1), (2**31-1, 2, 0), (-1, 1, 1), (0, 2**32-1, 2)
    ]):
        source, output = folder/f"axis{i}.pptx", folder/f"axis-fixed{i}.pptx"
        root = ET.fromstring(original[chart])
        nodes = list(root.iter("{*}axId", "{*}crossAx"))
        role = [int(n.get("val"))-1 for n in nodes]
        for n, k in zip(nodes, role, strict=True):
            n.set("val", str((left, right)[k]))
        with ZipFile(source, "x") as z:
            for name, data in original.items():
                z.writestr(name, ET.tostring(root) if name == chart else data)
        if max(left, right) >= 2**31:
            assert "PowerPoint limit" in cli("validate", source, fails=True)
            assert "PowerPoint limit" in cli("deck", source, "--slide", 2, "--check", fails=True)
        info, = cli("compose", source, output, "--repair-axes")
        assert info["axes_fixed"] == count and info["dropped_parts"] == 0
        cli("validate", output, "--final")
        with ZipFile(source) as a, ZipFile(output) as b:
            assert a.namelist() == b.namelist()
            assert [n for n in a.namelist() if a.read(n) != b.read(n)] == ([chart] if count else [])
            result = ET.fromstring(b.read(chart))
            ids = [int(n.get("val")) for n in result.iter("{*}axId", "{*}crossAx")]
            assert len(set(ids)) == 2 and min(ids) > 0 and max(ids) < 2**31
            for j, k in enumerate(role):
                assert ids[j] == ids[role.index(k)]
                if 0 < (left, right)[k] < 2**31:
                    assert ids[j] == (left, right)[k]


def arrange(folder):
    sections(folder)
    source = folder/"sections.pptx"
    with ZipFile(source) as package:
        main = ET.fromstring(package.read("ppt/presentation.xml"))
        group_ids = {s.get("name"): s.get("id") for s in main.iter(P14+"section")}
    duplicate = folder/"duplicate.pptx"
    deck = Presentation(folder/"limit.pptx")
    rows = deck._element.find("{*}sldIdLst")
    rows[1].set("id", "0"+rows[0].get("id"))
    deck.save(duplicate)
    assert "duplicate slide ID" in cli("validate", duplicate, fails=True)
    for tool, extra in [("validate", []), ("deck", ["--check"])]:
        assert "section slide IDs" in cli(tool, folder/"stale.pptx", *extra, fails=True)
    for input_file, order, error in [(source, "2,1,3", "split a section"),
                                     (duplicate, "2,3", "duplicate slide ID"),
                                     (folder/"stale.pptx", "2,3", "section slide IDs")]:
        bad = folder/"split.pptx"
        assert error in cli("compose", input_file, bad, "--slides", order, fails=True)
        assert not bad.exists()
    schemas = ["--schemas", os.environ["OFFICE_SCHEMAS"]] if os.getenv("OFFICE_SCHEMAS") else []
    for num, order, groups in [
        (13, [1, 2, 2, 3], [("引言", 1), ("研究", 3)]),
        (14, [3, 2, 1], [("研究", 2), ("引言", 1)]),
        (15, [2, 3], [("研究", 2)]),
        (16, [1, 2, 2, 3], []),
    ]:
        path = source if groups else folder/"limit.pptx"
        output = folder/f"CN{num}.pptx"
        cli("compose", path, output, "--slides", ",".join(map(str, order)))
        cli("validate", output, "--final", *schemas)
        cli("deck", output, "--check")
        with ZipFile(output) as package:
            main = ET.fromstring(package.read("ppt/presentation.xml"))
            ids = [int(n.get("id")) for n in main.findall("{*}sldIdLst/{*}sldId")]
            assert len(set(ids)) == len(order) and min(ids) >= 256 and max(ids) < 2**31
            entries = main.findall(".//"+P14+"section")
            assert [(s.get("name"), len(s.find(P14+"sldIdLst"))) for s in entries] == groups
            if groups:
                assert all(s.get("id") == group_ids[s.get("name")] for s in entries)
                assert [int(n.get("id")) for s in entries for n in s.iter(P14+"sldId")] == ids
        slides = Presentation(output).slides
        original = Presentation(path).slides
        assert len({s.notes_slide.part for s in slides if s.has_notes_slide}) == len(order)
        for i, (s, n) in enumerate(zip(slides, order, strict=True), 7):
            assert s.shapes[0].text == original[n-1].shapes[0].text
            assert s.notes_slide.notes_text_frame.text == original[n-1].notes_slide.notes_text_frame.text
            assert (s.element.get("show") == "0") == (n == 3)
            for page in (s, s.notes_slide):
                assert page.element.findtext('.//{*}fld[@type="slidenum"]/{*}t') == str(i)
        charts = [s.chart.part for slide in slides for s in slide.shapes if s.has_chart]
        assert len(set(charts)) == len({c.chart_workbook.xlsx_part for c in charts}) == order.count(2)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        local(folder)
        arrange(folder)
        axes(folder)
        inspect(folder)
