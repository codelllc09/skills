"""Challenge an edit plan and compare two independent copies of a deck."""
from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import Workbook, load_workbook
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.opc.constants import CONTENT_TYPE as CT
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from edit import SCRIPTS, batch, cli
from charts import replace_book, rewrite_part
from fixture import defense
from samples import MC, P, P14, objects, structured
from templates import fixed

sys.path.insert(0, str(SCRIPTS))
from roundtrip import compare


def rewrite(source, output, part, change):
    with ZipFile(source) as left, ZipFile(output, "w") as right:
        for name in left.namelist():
            data = left.read(name)
            if name == part:
                root = ET.fromstring(data)
                change(root)
                data = ET.tostring(root)
            right.writestr(name, data)


def check(src, dest, *args, ok=False):
    result = cli("spot", src, *args, "--verify", dest, fails=not ok)
    report = result[0] if ok else json.loads(result)
    assert report["verified"] == ok
    assert not any(s in str(report) for s in ("私密", "example.org", "季度"))
    return report


def local(tmp):
    src, good, bad = (tmp/n for n in ("source.pptx", "good.pptx", "bad.pptx"))
    d = Presentation()
    for _ in range(2):
        page = d.slides.add_slide(d.slide_layouts[6])
        for y, word in ((1, "私密标题"), (3, "私密部门")):
            box = page.shapes.add_textbox(*map(Inches, [1, y, 6, 1]))
            box.text = word
            run = box.text_frame.paragraphs[0].runs[0]
            run.font.size = Pt(32)
            run.font.color.rgb = RGBColor.from_string("FFFFFF")
    d.save(src)
    original = src.read_bytes()
    edit = ["--slide", 1, "--shape", 2, "--size", 36]
    cli("spot", src, *edit, "-o", good)
    expected, = check(src, good, *edit, ok=True)["details"]
    assert expected == dict(slide=1, shape=2, layer="slide", paragraph=1, offset=0,
                            property="size", before=32, after=36, status="expected")
    args = (src, bad, *edit)
    part = "ppt/slides/slide1.xml"

    def color(root):
        root.findall(".//"+qn("a:srgbClr"))[1].set("val", "9B1520")

    rewrite(good, bad, part, color)
    untouched = bad.read_bytes()
    report = check(*args)
    assert report["mismatched_parts"] == [part] and report["review_slides"] == [1]
    one, two = report["details"]
    assert one == expected
    assert two == dict(slide=1, shape=3, layer="slide", paragraph=1, offset=0,
                       property="color", before="FFFFFF", after="9B1520", status="unexpected")
    whole = json.loads(cli("roundtrip", src, bad, fails=True))
    assert whole["changes"] == [[1, "formats"]] and not whole["review"]
    assert whole["formats"] == [{k: v for k, v in item.items() if k != "status"} for item in (one, two)]
    assert src.read_bytes() == original and bad.read_bytes() == untouched
    rewrite(src, bad, part, color)
    assert [r["status"] for r in check(*args)["details"]] == ["missing", "unexpected"]
    rewrite(good, bad, part, lambda r: r.find(".//"+qn("a:rPr")).set("sz", "3400"))
    wrong, = check(*args)["details"]
    assert (wrong["status"], wrong["expected"], wrong["after"]) == ("wrong", 36, 34)

    def split(root):
        run = root.find(".//"+qn("a:r"))
        suffix = deepcopy(run)
        run.find(qn("a:t")).text = "私密"
        suffix.find(qn("a:t")).text = "标题"
        run.addnext(suffix)

    rewrite(good, bad, part, split)
    assert check(*args, ok=True)["details"] == [expected]
    assert not compare(good, bad)["changes"]
    rewrite(good, bad, "ppt/slides/slide2.xml", color)
    report = check(*args)
    assert report["other_parts"] == ["ppt/slides/slide2.xml"] and report["review_slides"] == [2]
    rewrite(good, bad, "ppt/slideMasters/slideMaster1.xml", lambda r: r.find(P+"cSld").set("name", "test"))
    assert check(*args)["review_deck"]

    # Screening untouched parts must not open them, even if the directory flags one.
    probe = """
import sys
sys.path.insert(0, sys.argv.pop(1))
for name in ("pptx", "PIL", "openpyxl", "deck", "validate"):
    sys.modules[name] = None
import spot
read = spot.ZipFile.open
def limited(self, path, *args, **kwargs):
    assert path in ("ppt/presentation.xml","ppt/_rels/presentation.xml.rels","ppt/slides/slide1.xml"), path
    return read(self, path, *args, **kwargs)
spot.ZipFile.open = limited
spot.main()
"""
    run = subprocess.run([sys.executable, "-c", probe, str(SCRIPTS), src, *map(str, edit), "--verify", bad],
                         env={**os.environ, "PATH": ""}, capture_output=True, timeout=20)
    assert run.returncode == 1 and not run.stderr and json.loads(run.stdout)["review_deck"]


def selected(tmp):
    src, saved, bad = tmp/"mix.pptx", tmp/"planned.pptx", tmp/"off.pptx"
    structured(src)
    jobs = [
        ["--slide", "1", "--title", "--size", "28"],
        ["--slide", "2", "--shape", "2", "--text", "第三季度", "--link", "https://example.org/info"],
        ["--slide", "2", "--shape", "3", "--cell", "2,2", "--text", "35", "--replace", "36"],
        ["--slide", "2", "--shape", "5", "--text", "申请截止日", "--italic"],
        ["--slide", "2", "--notes", "--level", "0", "--color", "123456"],
    ]
    batch(src, saved, jobs)
    plan = ["--batch", saved.with_suffix(".json")]
    result = check(src, saved, *plan, ok=True)
    assert result["edits"] == 5 and result["checked_slides"] == [1, 2]
    assert any(d.get("cell") == [2, 2] and d["property"] == "text" for d in result["details"])
    assert any(d["layer"] == "notes" and d["property"] == "color" for d in result["details"])
    assert any(d["shape"] == 5 and d["property"] == "italic" for d in result["details"])
    assert all(d["status"] == "expected" for d in result["details"])
    rels = "ppt/slides/_rels/slide2.xml.rels"
    rewrite(saved, bad, rels, lambda root: root[-1].set("Target", "https://example.org/else"))
    result = check(src, bad, *plan)
    assert result["mismatched_parts"] == [rels] and result["review_slides"] == [2]
    link, = [d for d in result["details"] if d["property"] == "link"]
    assert link["slide"] == 2 and link["shape"] == 2 and link["status"] == "wrong"
    cli("spot", saved, "--slide", 2, "--shape", 3, "--cell", "2,1", "--bold", "-o", tmp/"extra.pptx")
    result = check(src, tmp/"extra.pptx", *plan)
    entry, = [d for d in result["details"] if d["status"] == "unexpected"]
    assert entry["cell"] == [2, 1] and entry["property"] == "bold"


def reorder(tmp):
    src, reversed_deck, extra = tmp/"thesis.pptx", tmp/"reversed.pptx", tmp/"added.pptx"
    defense(src)

    def move(root):
        ids = root.find(P+"sldIdLst")
        ids.insert(0, ids[1])

    rewrite(src, reversed_deck, "ppt/presentation.xml", move)
    result = compare(src, reversed_deck)
    assert result["changes"] == [["deck", "order"]] and result["moves"] == [[2, 1], [1, 2]]
    cli("spot", reversed_deck, "--slide", 1, "--shape", 2, "--size", 36, "-o", extra)
    result = compare(src, extra)
    assert result["changes"] == [["deck", "order"], [1, "formats"]]
    assert result["formats"][0]["before"] == 30 and result["formats"][0]["after"] == 36
    cli("compose", src, tmp/"four.pptx", "--slides", "1,2,2,3")
    # The dynamic page number on the last slide changes when a copy is inserted.
    assert compare(src, tmp/"four.pptx")["changes"] == [
        ["deck", "slides"], [3, "added"], [4, "objects"], [4, "numbers"]]
    assert compare(tmp/"four.pptx", src)["changes"] == [
        ["deck", "slides"], [3, "removed"], [3, "objects"], [3, "numbers"]]


def inherited(tmp):
    src, saved = tmp/"inherited.pptx", tmp/"master.pptx"
    d = Presentation()
    a, b = [d.slides.add_slide(d.slide_layouts[1]) for _ in range(2)]
    a.shapes.title.text = b.shapes.title.text = "季度"
    b.shapes.title.text_frame.paragraphs[0].runs[0].font.size = Pt(29)
    b.element.set("showMasterSp", "0")
    label = fixed(a, a.slide_layout, "私密", 90, group=True)
    run = label.text_frame.paragraphs[0].runs[0]
    run.font.color.rgb = RGBColor.from_string("282828")
    style = d.slide_master.element.find(".//"+P+"titleStyle/"+qn("a:lvl1pPr")+"/"+qn("a:defRPr"))
    style.set("sz", "4400")
    d.save(src)
    style.set("sz", "3900")
    run.font.color.rgb = RGBColor.from_string("980000")
    d.save(saved)
    report = compare(src, saved)
    assert report["changes"] == [[1, "formats"]]
    assert [(r["layer"], r["before"], r["after"]) for r in report["formats"]] == [
        ("slide", 44, 39), ("layout", "282828", "980000")]
    assert "私密" not in str(report)
    rewrite(src, saved, "ppt/theme/theme1.xml",
            lambda r: r.find(".//"+qn("a:accent1")+"/"+qn("a:srgbClr")).set("val", "338800"))
    assert compare(src, saved)["changes"] == [[1, "theme"], [2, "theme"]]
    bar = fixed(a, a.slide_layout, "", 97)
    bar.fill.solid()
    bar.fill.fore_color.rgb = RGBColor.from_string("972D20")
    d.save(src)
    bar.element.getparent().remove(bar.element)
    d.save(saved)
    result = compare(src, saved)
    assert result["changes"] == [[1, "formats"]]
    assert any(f["layer"] == "layout" and f["before"] == "972D20" and f["after"] is None
               for f in result["formats"])


def shared_positions(tmp):
    src, dst = tmp/"anchors.pptx", tmp/"moved.pptx"
    for layer in ("layout", "master"):
        d = Presentation()
        first, second = [d.slides.add_slide(d.slide_layouts[6]) for _ in range(2)]
        second.element.set("showMasterSp", "0")
        owner = first.slide_layout if layer == "layout" else d.slide_master
        stamp = fixed(first, owner, "内部", 75)
        d.save(src)
        stamp.left += Inches(.5)
        d.save(dst)
        report = compare(src, dst)
        assert report["changes"] == [[1, "formats"]], report
        move, = report["formats"]
        assert move["layer"] == layer and move["property"] == "x" and move["ordinal"] > 0
        assert move["before"] == 1 and move["after"] == 1.5 and "内部" not in str(report)
        stamp.left -= Inches(.5)
        stamp.element.find(".//"+P+"cNvPr").set("id", "203")
        d.save(dst)
        assert not compare(src, dst)["changes"]
        origin = stamp.element.find(".//"+qn("a:xfrm")+"/"+qn("a:off"))
        origin.set("x", "72pt")
        d.save(dst)
        assert not compare(src, dst)["changes"]
        origin.set("x", str(Inches(1)))
        group = fixed(first, owner, "方向", 84, group=True)
        d.save(src)
        group.width -= Inches(1)
        d.save(dst)
        report = compare(src, dst)
        assert report["changes"] == [[1, "formats"]] and report["formats"][0]["property"] == "width", report

    d = Presentation()
    group = d.slides.add_slide(d.slide_layouts[6]).shapes.add_group_shape()
    group.shapes.add_textbox(*map(Inches, (1, 2, 3, .8))).text = "范围"
    xf = group.element.find(P+"grpSpPr/"+qn("a:xfrm"))
    for tag, attr, field in [("chOff", "x", "child_x"), ("chExt", "cy", "child_height")]:
        d.save(src)
        node = xf.find(qn("a:"+tag))
        node.set(attr, str(int(node.get(attr))+Inches(.2)))
        d.save(dst)
        report = compare(src, dst)
        assert report["changes"] == [[1, "formats"]] and report["formats"][0]["property"] == field, report
        assert report["formats"][0]["shape"] == group.shape_id and "范围" not in str(report)


def styles(tmp):
    src, saved = tmp/"fills.pptx", tmp/"fonts.pptx"
    d = Presentation()
    page = d.slides.add_slide(d.slide_layouts[6])
    box = page.shapes.add_group_shape().shapes.add_textbox(*map(Inches, [1, 1, 6, 1]))
    box.text = "私密 80"
    run = box.text_frame.paragraphs[0].runs[0]
    run.font.name = "Arial"
    east = ET.SubElement(run._r.get_or_add_rPr(), qn("a:ea"), typeface="SimSun")
    table = page.shapes.add_table(1, 2, *map(Inches, [1, 3, 6, 1]))
    cell = table.table.cell(0, 1)
    cell.text = "中文"
    for item in (box, cell, page.background):
        item.fill.solid()
        item.fill.fore_color.rgb = RGBColor.from_string("FFFFFF")
    d.save(src)
    run.font.name = "Times New Roman"
    east.set("typeface", "SimHei")
    cell.text_frame.paragraphs[0].runs[0].font.bold = True
    for item in (box, cell, page.background):
        item.fill.fore_color.rgb = RGBColor.from_string("666666")
    d.save(saved)
    report = compare(src, saved)
    assert report["changes"] == [[1, "formats"]]
    assert {(r["shape"], r["property"], r["after"]) for r in report["formats"]} == {
        (box.shape_id, "ea", "SimHei"), (box.shape_id, "latin", "Times New Roman"),
        (box.shape_id, "fill", "666666"), (0, "background", "666666"),
        (table.shape_id, "fill", "666666"), (table.shape_id, "bold", True)}
    assert all(r["cell"] == (1, 2) for r in report["formats"] if r["shape"] == table.shape_id)


def boundaries(tmp):
    src, saved = tmp/"mixed.pptx", tmp/"boundary.pptx"
    d = Presentation()
    shape = d.slides.add_slide(d.slide_layouts[6]).shapes.add_textbox(*map(Inches, [1, 1, 7, 1]))
    para = shape.text_frame.paragraphs[0]
    prefix, suffix = para.add_run(), para.add_run()
    prefix.text, suffix.text = "本季", "预期收入"
    suffix.font.bold = True
    d.save(src)
    prefix.text, suffix.text = "本季预期", "收入"
    d.save(saved)
    item, = compare(src, saved)["formats"]
    assert item["property"] == "bold" and item["offset"] == 2
    prefix.text, suffix.text = "下一年度", "预期收入"
    d.save(saved)
    assert compare(src, saved)["changes"] == [[1, "objects"]]
    args = ["--slide", 1, "--shape", 2, "--text", "本季", "--replace", "下一年度"]
    text, = check(src, saved, *args, ok=True)["details"]
    assert text["property"] == "text" and text["status"] == "expected"


def charts(tmp):
    src, saved = tmp/"original-chart.pptx", tmp/"changed-chart.pptx"
    defense(src)
    d = Presentation(src)
    frame, = [s for s in d.slides[1].shapes if s.has_chart]
    chart = frame.chart
    chart.font.size = Pt(22)
    fill = chart.series[0].format.fill
    fill.solid()
    fill.fore_color.rgb = RGBColor.from_string("931413")
    d.save(saved)
    report = compare(src, saved)
    assert report["changes"] == [[2, "formats"]]
    assert all(r["shape"] == frame.shape_id and r["layer"] == "chart" for r in report["formats"])
    assert {(r["component"], r["property"], r["after"]) for r in report["formats"]} == {
        ("chart/plotArea/barChart/ser", "fill", "931413"), ("txPr", "size", 22)}


def assets(tmp):
    src, saved = tmp/"data.pptx", tmp/"wrong-cache.pptx"
    defense(src)
    original = src.read_bytes()

    def cache(root):
        points = root.findall(".//{*}ser/{*}val/{*}numRef/{*}numCache/{*}pt/{*}v")
        assert points[-1].text == "85"
        points[-1].text = "92.5"

    rewrite(src, saved, "ppt/charts/chart1.xml", cache)
    report = compare(src, saved)
    assert report["changes"] == [[2, "objects"]]
    assert report["locations"] == [dict(slide=2, shape=4, kind="cache", series=1, plot=1, field="val", point=3)]
    assert "92.5" not in str(report) and "平均分" not in str(report)
    sheet = "xl/worksheets/sheet1.xml"
    data = tmp/"wrong-book.pptx"
    replace_book(saved, data, lambda blob: rewrite_part(blob, sheet, lambda b: b.replace(b">85<", b">92.5<")))
    both = compare(src, data)
    assert both["changes"] == [[2, "objects"], [2, "workbooks"]]
    assert dict(slide=2, shape=4, kind="workbook", part=sheet, cell="B4") in both["locations"]
    assert report["locations"][0] in both["locations"]
    assert "92.5" not in str(both) and "样本" not in str(both)
    for stem, transform in (("repacked", repack), ("unreadable", lambda b: b"not an xlsx")):
        altered = tmp/(stem+".pptx")
        replace_book(src, altered, transform)
        result = compare(src, altered)
        assert result["changes"] == [[2, "workbooks"]]
        assert result["locations"] == [dict(slide=2, shape=4, kind="workbook", reason=stem)]
    assert src.read_bytes() == original

    def pictures(path, color):
        d = Presentation()
        slide = d.slides.add_slide(d.slide_layouts[6])
        group = slide.shapes.add_group_shape()
        for i, shade in enumerate(("gray", color)):
            stream = BytesIO()
            Image.new("RGB", (60, 40), shade).save(stream, format="PNG")
            group.shapes.add_picture(stream, *map(Inches, [1+i*3, 1, 2, 1]))
        d.save(path)
    pics, swapped = tmp/"images.pptx", tmp/"image-change.pptx"
    pictures(pics, "#229988")
    pictures(swapped, "#338811")
    images = compare(pics, swapped)
    assert images["changes"] == [[1, "images"]], images
    assert images["locations"] == [dict(slide=1, shape=4, kind="image", layer="slide", index=1)]


def source_table(tmp):
    """Keep a workbook's two limits distinct through a second, title-only edit."""
    sheet = tmp/"limits.xlsx"
    source, filled, final = [tmp/(n+".pptx") for n in ("corporate", "filled", "shorter")]
    expected = [["직급", "최저(만원)", "최고(만원)"], ["A", "0", "3800"], ["B", "4500", "7800"]]
    book = Workbook()
    book.active.append(expected[0])
    book.active.append(["A", 0, 3800])
    book.active.append(["B", 4500, 7800])
    book.save(sheet)
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "급여 범위 비교 보고서"
    frame = slide.shapes.add_table(3, 3, *map(Inches, [1, 2, 7, 2]))
    deck.slides.add_slide(deck.slide_layouts[5]).shapes.title.text = "附录"
    edits = []
    for r, row in enumerate(load_workbook(sheet, data_only=True).active.values, 1):
        for c, text in enumerate(row, 1):
            frame.table.cell(r-1, c-1).text = "—"
            edits.append(["--slide", "1", "--shape", str(frame.shape_id), "--cell", f"{r},{c}",
                          "--text", "—", "--replace", str(text)])
    deck.save(source)
    batch(source, filled, edits)
    edit = ["--slide", "1", "--title", "--text", "급여 범위 비교 보고서", "--replace", "급여 범위"]
    cli("spot", filled, *edit, "-o", final)
    check(filled, final, *edit, ok=True)
    _, page = cli("deck", final, "--slide", 1)
    assert [obj["rows"] for obj in page["objects"] if "rows" in obj] == [expected]
    with ZipFile(source) as a, ZipFile(final) as b:
        assert a.namelist() == b.namelist()
        assert [p for p in a.namelist() if a.read(p) != b.read(p)] == ["ppt/slides/slide1.xml"]

    def change(fn):
        bad = tmp/"table-edit.pptx"
        rewrite(final, bad, "ppt/slides/slide1.xml", lambda root: fn(root.find(".//"+qn("a:tbl"))))
        report = compare(final, bad)
        assert not any(text in str(report) for text in ["최고", "최저", "7800", "만원"])
        for loc in report.get("locations", []):
            assert loc["kind"] == "table" and loc["slide"] == 1 and loc["shape"] == frame.shape_id
        return report

    def header(tbl):
        return tbl.find(qn("a:tr")).findall(qn("a:tc"))

    def unit(tbl):
        header(tbl)[2].find(".//"+qn("a:t")).text = "최고(원)"

    wrong = change(unit)
    assert wrong["locations"] == [dict(slide=1, shape=frame.shape_id, kind="table", field="text", row=1, column=3)]
    swapped = change(lambda t: t.find(qn("a:tr")).insert(1, header(t)[2]))
    assert [(x["row"], x["column"]) for x in swapped["locations"]] == [(1, 2), (1, 3)]

    def extra(tbl):
        grid = tbl.find(qn("a:tblGrid"))
        grid.append(deepcopy(grid[-1]))
        for row, text in zip(tbl.findall(qn("a:tr")), ("차이", "3800", "3300"), strict=True):
            cell = deepcopy(row.findall(qn("a:tc"))[-1])
            cell.find(".//"+qn("a:t")).text = text
            row.append(cell)

    inserted = change(extra)
    assert [(x["field"], x["column"]) for x in inserted["locations"]] == [("width", 4)] + [("text", 4)]*3

    def merge(tbl, enabled):
        _, left, right = header(tbl)
        left.set("gridSpan", "2" if enabled else "1")
        right.set("hMerge", "true" if enabled else "false")

    assert not change(lambda t: merge(t, False))["changes"]
    merged = change(lambda t: merge(t, True))
    assert merged["changes"] == [[1, "table_grid"]]
    assert [(x["field"], x["row"], x["column"]) for x in merged["locations"]] == [
        ("merge", 1, 2), ("merge", 1, 3)]
    for tag, attr, field, axis in [("a:gridCol", "w", "width", "column"), ("a:tr", "h", "height", "row")]:
        def shrink(tbl):
            first, second = tbl.findall(".//"+qn(tag))[:2]
            first.set(attr, str(int(first.get(attr)) + int(second.get(attr)) - 1000))
            second.set(attr, "1000")

        result = change(shrink)
        assert result["changes"] == [[1, "table_grid"]]
        assert [(x["field"], x[axis]) for x in result["locations"]] == [(field, 1), (field, 2)]


def repack(blob):
    buffer = BytesIO()
    with ZipFile(BytesIO(blob)) as before, ZipFile(buffer, "w") as after:
        for name in reversed(before.namelist()):
            after.writestr(name, before.read(name))
    return buffer.getvalue()


def limit(tmp):
    src, saved, extra = tmp/"long.pptx", tmp/"large.pptx", tmp/"more.pptx"
    d = Presentation()
    page = d.slides.add_slide(d.slide_layouts[6])
    page.shapes.add_textbox(*map(Inches, [1, 1, 4, 6])).text = "\n".join(["私密"]*54)
    page.shapes.add_textbox(*map(Inches, [6, 1, 3, 1])).text = "私密"
    d.save(src)
    edit = ["--slide", 1, "--shape", 2, "--size", 14]
    cli("spot", src, *edit, "-o", saved)
    cli("spot", saved, "--slide", 1, "--shape", 3, "--bold", "-o", extra)
    report = check(src, extra, *edit)
    assert report["omitted"] == 5 and len(report["details"]) == 50
    assert any(r["status"] == "unexpected" and r["shape"] == 3 for r in report["details"])
    report = compare(src, extra)
    assert report["omitted"] == 5 and len(report["formats"]) == 50


def templates(tmp):
    src, template, saved = tmp/"page.pptx", tmp/"source.potx", tmp/"new.pptx"

    def as_template(root):
        item = root.find(".//*[@PartName='/ppt/presentation.xml']")
        item.set("ContentType", CT.PML_TEMPLATE_MAIN)

    d = Presentation()
    d.save(src)
    rewrite(src, template, "[Content_Types].xml", as_template)
    assert compare(template, src)["review"][0][0] == "deck"
    slide = d.slides.add_slide(d.slide_layouts[1])
    slide.shapes.title.text = "季度"
    d.save(src)
    rewrite(src, template, "[Content_Types].xml", as_template)
    assert not compare(template, src)["changes"]
    edit = ["--slide", 1, "--title", "--size", 31]
    cli("spot", template, *edit, "-o", saved)
    check(template, saved, *edit, ok=True)
    report = json.loads(cli("roundtrip", template, saved, fails=True))
    assert report["changes"] == [[1, "formats"]] and report["formats"][0]["after"] == 31


def paragraph_styles(tmp):
    deck = Presentation()
    page = deck.slides.add_slide(deck.slide_layouts[6])
    box = page.shapes.add_textbox(*map(Inches, [1, 1, 5, 1]))
    box.text = "文字保密。"
    para = box.text_frame.paragraphs[0]
    props = para._p.get_or_add_pPr()
    props.attrib.update({"rtl": "0", "algn": "l"})
    ET.SubElement(props, qn("a:buSzPct"), val="75%")
    ET.SubElement(props, qn("a:buChar"), char="•")
    para.runs[0]._r.get_or_add_rPr().set("lang", "zh-CN")
    src, dest = tmp/"bullets.pptx", tmp/"shift.pptx"
    deck.save(src)
    for tag, attr, value, field in (
            ("rPr", "lang", "ja-JP", "lang"), ("pPr", "rtl", "1", "rtl"),
            ("pPr", "algn", "r", "alignment"), ("buChar", "char", "字", "bullet"),
            ("buSzPct", "val", "110000", "bullet_percent"), ("buSzPct", "val", "401%", "bullet_percent"),
            ("buSzPct", "val", "75000", None), ("pPr", "rtl", "false", None)):
        rewrite(src, dest, "ppt/slides/slide1.xml",
                lambda root: root.find(".//"+qn("a:"+tag)).set(attr, value))
        result = compare(src, dest)
        assert "字" not in str(result)
        if not field:
            assert not result["changes"], result
            continue
        delta, = result["formats"]
        assert (delta["property"], delta["shape"], delta["paragraph"]) == (field, box.shape_id, 1)
        if value == "401%":
            for tool, args in (("deck", ("--slide", "1", "--check")), ("validate_pptx", ("--final",))):
                assert "invalid bullet percentage" in cli(tool, dest, *args, fails=True)


def shape_geometry(tmp):
    path, changed = tmp/"arrow.pptx", tmp/"arrow-changed.pptx"
    deck = Presentation()
    page = deck.slides.add_slide(deck.slide_layouts[6])
    box = page.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, *map(Inches, (1, 2, 6, 2)))
    box.adjustments[0] = .15
    deck.save(path)
    part = "ppt/slides/slide1.xml"

    def test(field, selector, attr, value):
        rewrite(path, changed, part, lambda root: root.find(".//{*}sp/{*}spPr/"+selector).set(attr, value))
        report = compare(path, changed)
        if not field:
            assert not report["changes"], report
            return
        assert report["changes"] == [[1, "formats"]], report
        delta, = report["formats"]
        assert delta["property"] == field and delta["shape"] == box.shape_id
        if field == "adjustments":
            assert delta["indices"] == [1] and "before" not in delta and "after" not in delta
        assert "私密" not in str(report)

    test("preset", "{*}prstGeom", "prst", "leftArrow")
    test("adjustments", "{*}prstGeom/{*}avLst/{*}gd", "fmla", "val 80000")
    test("adjustments", "{*}prstGeom/{*}avLst/{*}gd", "name", "私密")
    test("rotation", "{*}xfrm", "rot", "1620000")
    test("flipH", "{*}xfrm", "flipH", "1")
    test("flipV", "{*}xfrm", "flipV", "true")
    test(None, "{*}xfrm", "rot", "21600000")
    test(None, "{*}xfrm", "flipH", "false")


def ambiguous_ids(tmp):
    """An old collision blocks attribution on its own page, not an entire comparison."""
    source, bad, saved = (tmp/f"id-{name}.pptx" for name in ("ok", "bad", "saved"))
    defense(source)

    def duplicate(root):
        props = root.findall(".//"+P+"cNvPr")
        props[2].set("id", props[1].get("id"))

    rewrite(source, bad, "ppt/slides/slide2.xml", duplicate)
    cli("spot", bad, "--slide", 3, "--shape", 2, "--size", 36, "-o", saved)
    result = json.loads(cli("roundtrip", bad, saved, fails=True))
    assert result["changes"] == [[3, "formats"]] and result["page_only"] == [2], result
    assert result["review_delta"]["both"] == 1 and result["workbooks"] == [1, 1]
    assert compare(bad, source)["changes"] == [[2, "shape_ids"]]
    assert compare(source, bad)["review_delta"]["only_after"] == [(2, "invalid or duplicate shape ID in slide")]
    rewrite(bad, saved, "ppt/slides/slide2.xml",
            lambda r: setattr(r.find(".//"+qn("a:t")), "text", "私密"))
    result = compare(bad, saved)
    assert result["changes"] == [[2, "page_parts"]] and "私密" not in str(result)
    # A repeated slide ID cannot be made unambiguous by falling back to whole pages.
    def conflict(root):
        ids = root.find(P+"sldIdLst")
        ids[1].set("id", ids[0].get("id"))

    rewrite(bad, saved, "ppt/presentation.xml", conflict)
    assert "duplicate slide ID" in cli("roundtrip", bad, saved, fails=True)
    changed = tmp/"id-data.pptx"
    replace_book(bad, changed, lambda data: rewrite_part(data, "xl/worksheets/sheet1.xml",
                                                        lambda b: b.replace(b">85<", b">81<")))
    assert compare(bad, changed)["changes"] == [[2, "page_parts"]]


def notes_master(tmp):
    src, dst = tmp/"notes-master.pptx", tmp/"notes-copy.pptx"
    deck = Presentation()
    for _ in range(3):
        deck.slides.add_slide(deck.slide_layouts[6]).notes_slide.notes_text_frame.text = "私密"
    deck.save(src)
    part = "ppt/notesMasters/notesMaster1.xml"

    def erase(root):
        for shape in root.findall(".//"+P+"sp"):
            shape.getparent().remove(shape)

    rewrite(src, dst, part, erase)
    delta = compare(src, dst)
    assert delta["changes"] == [["deck", "notes_master"]], delta
    assert "私密" not in str(delta)
    assert {p["placeholder"] for p in delta["locations"] if p["field"] == "removed"} == {
        "hdr", "dt", "sldImg", "body", "ftr", "sldNum"}
    assert all(p["slide"] == "deck" and p["kind"] == "notes_master" for p in delta["locations"])
    assert {p["field"] for p in compare(dst, src)["locations"]} == {"added"}

    def move(root):
        body = next(s for s in root.iter(P+"sp") if s.find(".//"+P+"ph[@type='body']") is not None)
        body.find(P+"spPr/"+qn("a:xfrm")+"/"+qn("a:ext")).set("cy", "0")

    rewrite(src, dst, part, move)
    item, = compare(src, dst)["locations"]
    assert item["placeholder"] == "body" and item["field"] == "layout"
    rewrite(src, dst, "ppt/presentation.xml", lambda root: root.find(P+"notesSz").set("cy", "9200000"))
    assert compare(src, dst)["changes"] == [["deck", "notes_size"]]
    rewrite(src, dst, part, lambda root: root.find(".//"+P+"sp/"+P+"nvSpPr/"+P+"cNvPr").set("id", "83"))
    assert compare(src, dst)["changes"] == []
    rewrite(src, dst, "ppt/notesMasters/_rels/notesMaster1.xml.rels",
            lambda root: next(e for e in root if e.get("Type").endswith("/theme")).set(
                "Target", "../theme/theme1.xml"))
    assert compare(src, dst)["locations"] == [
        dict(slide="deck", master=1, kind="notes_master", field="theme_binding")]
    rewrite(src, dst, "ppt/notesSlides/_rels/notesSlide2.xml.rels",
            lambda root: root.remove(next(e for e in root if e.get("Type").endswith("/notesMaster"))))
    assert compare(src, dst)["changes"] == [[2, "notes"]]

    # A note can be the only remaining path to its master.
    alternate = tmp/"only-in-notes.pptx"
    rewrite(src, alternate, "ppt/_rels/presentation.xml.rels",
            lambda root: root.remove(next(e for e in root if e.get("Type").endswith("/notesMaster"))))
    rewrite(alternate, dst, part, erase)
    assert compare(alternate, dst)["changes"] == [["deck", "notes_master"]]


def object_edits(tmp):
    tmp.mkdir()
    defense(tmp/"source.pptx")
    objects(tmp, drawing=True)
    src, dst = tmp/"objects.pptx", tmp/"changed.pptx"

    def check(original, slide, kind, field, **details):
        result = compare(original, dst)
        assert result["changes"] == [[slide, "object_parts"]], result
        assert result["locations"] == [dict(slide=slide, shape=2, layer="slide", kind=kind, field=field, **details)]
        assert "私密" not in str(result) and result["review_delta"]["only_after"] == []

    for part, field in (("dm", "data"), ("lo", "layout"), ("qs", "style"), ("cs", "colors"), ("drawing", "drawing")):
        def mutate(node):
            if part in ("dm", "drawing"):
                node.find(".//"+qn("a:t")).text = "私密"
            else:
                node.set("name", "私密")
        rewrite(src, dst, f"ppt/diagrams/{part}7.xml", mutate)
        check(src, 2, "SmartArt", field, **({"node": 1} if field == "data" else {}))

    def reorder_model(root):
        items = root.find("{*}ptLst")
        items.insert(0, items[1])
    rewrite(src, dst, "ppt/diagrams/dm7.xml", reorder_model)
    check(src, 2, "SmartArt", "data")
    # Replace the embedded presentation while preserving its icon and relationship.
    with ZipFile(src) as package, ZipFile(dst, "w") as output:
        for name in package.namelist():
            output.writestr(name, src.read_bytes() if name.startswith("ppt/embeddings/") else package.read(name))
    check(src, 3, "embedded_object", "payload")

    def unwrap(root):
        group = root.find(".//"+MC+"AlternateContent")
        group.getparent().replace(group, group[0][0])

    standalone = tmp/"formula.pptx"
    part = "ppt/slides/slide1.xml"
    rewrite(src, standalone, part, unwrap)
    for replacement in ("私密", "x+y "):
        def edit_math(root):
            root.find(".//{*}oMath//{*}t").text = replacement
        rewrite(standalone, dst, part, edit_math)
        check(standalone, 1, "equation", "markup")
    # A relationship identifier is local to the part. Renumbering it is harmless.
    with ZipFile(src) as package, ZipFile(dst, "w") as output:
        for name in package.namelist():
            value = package.read(name)
            if name in ("ppt/slides/slide2.xml", "ppt/slides/_rels/slide2.xml.rels", "ppt/diagrams/dm7.xml"):
                value = value.replace(b'"rId2"', b'"rId222"').replace(b'"rId3"', b'"rId333"')
            output.writestr(name, value)
    assert compare(src, dst)["changes"] == []


def compatibility(tmp):
    src, saved = tmp/"old.pptx", tmp/"branches.pptx"
    d = Presentation()
    a, b = [d.slides.add_slide(d.slide_layouts[6]) for _ in range(2)]

    def wrap(page):
        shape = page.shapes.add_textbox(*map(Inches, [1, 1, 4, 1]))
        shape.text = "私密"
        branch = ET.SubElement(shape.element.getparent(), MC+"AlternateContent",
                               nsmap={"mc": MC[1:-1], "p14": P14[1:-1]})
        ET.SubElement(branch, MC+"Choice", Requires="p14").append(shape.element)
        backup = deepcopy(shape.element)
        ET.SubElement(branch, MC+"Fallback").append(backup)
        return backup

    first = wrap(a)
    d.save(src)
    ids = d._element.find(P+"sldIdLst")
    ids.insert(0, ids[1])
    first.find(".//"+qn("a:t")).text += " "
    wrap(b)
    d.save(saved)
    report = compare(src, saved)
    assert report["changes"] == [["deck", "order"], [1, "alternate_content"], [2, "alternate_content"]]
    assert report["review_delta"] == dict(both=1, only_before=[], only_after=[(1, "alternate content")])
    assert "私密" not in str(report)
    assert compare(saved, src)["review_delta"]["only_before"] == [(2, "alternate content")]


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        local(tmp)
        selected(tmp)
        reorder(tmp)
        inherited(tmp)
        shared_positions(tmp)
        styles(tmp)
        boundaries(tmp)
        charts(tmp)
        assets(tmp)
        source_table(tmp)
        limit(tmp)
        templates(tmp)
        paragraph_styles(tmp)
        notes_master(tmp)
        ambiguous_ids(tmp)
        shape_geometry(tmp)
        object_edits(tmp/"complex")
        compatibility(tmp)
