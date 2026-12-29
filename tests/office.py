"""One isolated interpreter per skill. All documents live in the caller's temporary directory."""
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

NAME = sys.argv[1]
SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / NAME / "scripts"


def cli(script, *args, fails=False, local=False):
    env = {**os.environ, "PATH": str(Path.cwd()/"no-external-tools")} if local else None
    result = subprocess.run([sys.executable, "-X", "utf8", SCRIPTS / script, *args],
                            encoding="utf-8", capture_output=True, timeout=90, env=env)
    assert result.returncode == int(fails), (args, result.stdout, result.stderr)
    if fails:
        assert "Traceback" not in result.stderr, result.stderr
        return result.stderr + result.stdout
    return [json.loads(line) for line in result.stdout.splitlines()]


def rewrite(source, dest, part, old, new):
    with ZipFile(source) as before, ZipFile(dest, "x") as after:
        assert old in before.read(part), part
        for name in before.namelist():
            data = before.read(name)
            after.writestr(name, data.replace(old, new, 1) if name == part else data)


def unchanged(source, dest, changed):
    with ZipFile(source) as before, ZipFile(dest) as after:
        assert set(before.namelist()) == set(after.namelist())
        assert {n for n in before.namelist() if before.read(n) != after.read(n)} == set(changed)


def validate(source, *options):
    schemas = ["--schemas", os.environ["OFFICE_SCHEMAS"]] if os.getenv("OFFICE_SCHEMAS") else []
    report, = cli("validate.py", source, *options, *schemas)
    assert not report["issues"]
    if schemas:
        assert report["schema_checked"] > 0
    return report


def package_tests(source):
    from lxml import etree as ET
    validate(source)
    ext, family = {"docx": ("dotx", "wordprocessingml.document"), "pptx": ("potx", "presentationml.presentation"),
                   "xlsx": ("xltx", "spreadsheetml.sheet")}[NAME]
    template = "source."+ext
    rewrite(source, template, "[Content_Types].xml", (family+".main+xml").encode(),
            (family.split(".")[0]+".template.main+xml").encode())
    validate(template)
    output = "from-template."+NAME
    cli("package_io.py", template, output, local=True)
    validate(output)
    with ZipFile(source) as before, ZipFile(output) as after:
        assert all(before.read(n) == after.read(n) for n in before.namelist() if n != "[Content_Types].xml")
    bad = "broken-links."+NAME
    with ZipFile(source) as z:
        links = ET.fromstring(z.read("_rels/.rels"))
        dest = next(r.get("Target") for r in links if r.get("Type").endswith("/officeDocument"))
    rewrite(source, bad, "_rels/.rels", dest.encode(), b"missing.xml")
    assert "missing target" in cli("validate.py", bad, fails=True)
    report = validate(bad, "--original", bad)
    assert report["preexisting"] >= 1 and any(row[1]=="missing target" for row in report["inherited"])
    assert "missing target" in cli("validate.py", bad, "--original", bad, "--final", fails=True)


def docx():
    from docx import Document

    def review(*args, **options):
        return cli("review.py", *args, **options)

    package_tests("sample.docx")
    sample = Document("sample.docx")
    assert sample.tables[0].cell(1, 1).text == "240 件"
    assert sample.paragraphs[2].style.name == "Heading 1"
    p = sample.add_paragraph()
    p.add_run("交付 ").bold = True
    p.add_run("日期").italic = True
    p.add_run(" 待定")
    sample.sections[0].header.paragraphs[0].text = "交付期限 五天"
    sample.add_comment(sample.paragraphs[0].runs[0], text="請覆核", author="校對")
    sample.save("source.docx")
    rows = review("inspect", "source.docx")
    assert any(row.get("text") == "請覆核" for row in rows)
    n = max(r["paragraph"] for r in rows if r["part"] == "word/document.xml")
    review("replace", "source.docx", "tracked.docx", str(n), "付 日期", "付 時間", "--author", "校對")
    row, = review("inspect", "tracked.docx", "--paragraph", str(n))
    edits = [p for p in row["pieces"] if "change" in p]
    assert [(e["change"], e["text"]) for e in edits] == [
        ("del", "付 "), ("del", "日期"), ("ins", "付 "), ("ins", "時間")]
    assert [e["format"] for e in edits] == [{"b": {}}, {"i": {}}]*2
    deleted, inserted = edits[0]["id"], edits[2]["id"]
    assert deleted.isdecimal() and inserted.isdecimal() and deleted != inserted
    assert [e["id"] for e in edits] == [deleted, deleted, inserted, inserted]
    assert all(e["author"] == "校對" for e in edits)
    for mode, expected in (("accept", "交付 時間 待定"), ("reject", "交付 日期 待定")):
        review(mode, "tracked.docx", mode+".docx")
        revised = Document(mode+".docx")
        assert revised.paragraphs[-1].text == expected
        assert list(revised.comments)[0].text == "請覆核"
        assert revised.paragraphs[-1].runs[0].bold
        assert revised.paragraphs[-1].runs[-1].text == " 待定"
        assert [run.text for run in revised.paragraphs[-1].runs if run.italic] == [
            "時間" if mode == "accept" else "日期"]
    review("replace", "source.docx", "plain.docx", str(n), "待定", "已定", "--plain")
    assert Document("plain.docx").paragraphs[-1].text.endswith("已定")
    review("replace", "source.docx", "bad.docx", str(n), " ", "X", "--plain", fails=True)
    assert not Path("bad.docx").exists()
    before = Path("source.docx").read_bytes()
    review("accept", "tracked.docx", "source.docx", fails=True)
    assert Path("source.docx").read_bytes() == before
    review("format", "source.docx", "font.docx", str(n), "付 日期", "--bold", "--size", "13.5",
           "--color", "164152", local=True)
    row, = review("inspect", "font.docx", "--paragraph", str(n), local=True)
    assert row["pieces"][1]["format"]["sz"]["val"] == "27"
    assert row["pieces"][2]["format"]["color"]["val"] == "164152"
    assert "i" in row["pieces"][2]["format"]
    unchanged("source.docx", "font.docx", ["word/document.xml"])
    review("check", "tracked.docx", "--original", "source.docx", "--author", "校對")
    review("check", "tracked.docx", "--original", "source.docx", "--author", "他人", fails=True)
    review("check", "tracked.docx", "--clean", fails=True)
    review("check", "sample.docx", "--clean")
    part = "word/header1.xml"
    for mode, dest in ((["--plain"], "lost.docx"), (["--author", "校對"], "all.docx")):
        review("replace", "tracked.docx", dest, "1", "五天", "三天", "--part", part, *mode)
    assert part in review("check", "lost.docx", "--original", "source.docx", fails=True)
    assert review("check", "all.docx", "--original", "tracked.docx", "--author", "校對")[0]["new_revisions"] == 2
    review("reject", "all.docx", "back.docx", "--part", "all")
    assert Document("back.docx").sections[0].header.paragraphs[0].text.endswith("五天")
    assert Document("back.docx").paragraphs[-1].text == "交付 日期 待定"
    review("comment", "sample.docx", "remark.docx", "2", "420 件", "请核对合计", "--author", "审阅")
    review("reply", "remark.docx", "thread.docx", "0", "已核对", "--author", "作者")
    remarks = review("inspect", "thread.docx")
    assert remarks[-1]["parent"] == "0" and remarks[-1]["text"] == "已核对"
    assert any(r.get("comments") == ["0", "1"] and r["paragraph"] == 2 for r in remarks)
    assert review("check", "thread.docx", "--original", "sample.docx")[0]["comments"] == 2
    review("reply", "thread.docx", "bad.docx", "999", "error", "--author", "作者", fails=True)
    assert not Path("bad.docx").exists()
    review("remove-comments", "thread.docx", "clean.docx")
    review("check", "clean.docx", "--original", "sample.docx", "--clean")
    assert not list(Document("clean.docx").comments)
    validate("clean.docx")
    review("replace", "thread.docx", "one.docx", "2", "37 件", "39 件", "--author", "甲")
    review("replace", "one.docx", "two.docx", "2", "25 件", "27 件", "--author", "乙")
    review("check", "two.docx", "--original", "one.docx", "--author", "乙")
    review("reject", "two.docx", "one-again.docx", "--author", "乙")
    assert review("check", "one-again.docx", "--original", "one.docx")[0]["new_revisions"] == 0
    review("replace", "two.docx", "bad.docx", "2", "39 件", "40 件", "--plain", fails=True)
    review("replace", "two.docx", "bad.docx", "2", "成 420 件", "40 件", "--plain", fails=True)
    assert not Path("bad.docx").exists()
    validate("thread.docx")
    validate("font.docx", "--original", "source.docx")


def pptx():
    from pptx import Presentation
    from pptx.util import Inches
    from pptx.chart.data import CategoryChartData

    package_tests("sample.pptx")
    cmd = ["sample.pptx", "--check"]
    if os.getenv("OFFICE_RENDER") == "1":
        cmd.extend(["--preview", "preview"])
    header, slide = cli("deck.py", *cmd)
    assert header["slides"] == 1 and "REPORT" in header["layouts"][0]
    assert slide["notes"] and not slide["review"]
    assert any(o.get("categories") == ["一月", "二月", "三月", "四月"] for o in slide["objects"])
    if "--preview" in cmd:
        assert Path("preview/overview-1.png").is_file()
    chart_info = next(o for o in slide["objects"] if "series" in o)
    assert "2.5" in chart_info["alt"] and not chart_info["data_issues"]
    rewrite("sample.pptx", "stale.pptx", "ppt/charts/chart1.xml", b"<c:v>2.5</c:v>", b"<c:v>25</c:v>")
    assert "inconsistent chart cache" in cli("deck.py", "stale.pptx", "--check", fails=True)
    shape = next(o for o in slide["objects"] if o.get("text", "").startswith("2.5 "))
    target = ["--slide", "1", "--shape", str(shape["id"])]
    style, = cli("spot.py", "sample.pptx", *target, "--text", "2.5", "--size", "45", "--no-bold",
                 "--color", "335588", "-o", "local.pptx", local=True)
    value, unit = style["runs"]
    assert value["size"] == 45 and not value["bold"] and value["color"] == "335588"
    assert unit["size"] == 52 and unit["bold"] and unit["text"] == " 天"
    unchanged("sample.pptx", "local.pptx", ["ppt/slides/slide1.xml"])
    validate("local.pptx")
    cli("spot.py", "sample.pptx", *target, "--text", "absent", "--replace", "new", "-o", "bad.pptx", fails=True)
    assert not Path("bad.pptx").exists()
    cli("compose.py", "sample.pptx", "twice.pptx", "--slides", "1,1")
    duplicated = Presentation("twice.pptx")
    second = duplicated.slides[1]
    alt = CategoryChartData()
    alt.categories = ["May", "June"]
    alt.add_series("Days", [2.2, 2.3])
    next(s.chart for s in second.shapes if s.has_chart).replace_data(alt)
    second.notes_slide.notes_text_frame.text = "different"
    duplicated.save("distinct.pptx")
    _, first, last = cli("deck.py", "distinct.pptx", "--check")
    assert first["notes"] == slide["notes"] and last["notes"] == "different"
    assert next(o for o in first["objects"] if "series" in o)["series"] == chart_info["series"]
    assert next(o for o in last["objects"] if "series" in o)["series"][0]["values"] == [2.2, 2.3]
    validate("distinct.pptx")
    from pptx.chart.data import BubbleChartData
    from pptx.enum.chart import XL_CHART_TYPE
    bubble = Presentation()
    point_slide = bubble.slides.add_slide(bubble.slide_layouts[6])
    points = BubbleChartData()
    dots = points.add_series("Points")
    dots.add_data_point(1, 2, 3)
    dots.add_data_point(4, 5, 6)
    point_slide.shapes.add_chart(XL_CHART_TYPE.BUBBLE, Inches(1), Inches(1), Inches(6), Inches(4), points)
    bubble.save("bubble.pptx")
    cli("compose.py", "bubble.pptx", "normalized.pptx", "--repair-axes")
    validate("normalized.pptx")
    scatter = cli("deck.py", "normalized.pptx", "--check")[1]["objects"][0]["series"][0]
    assert scatter["xVal"] == ["1", "4"] and scatter["bubbleSize"] == ["3", "6"]
    reordered, = cli("compose.py", "distinct.pptx", "only.pptx", "--slides", "2")
    assert reordered["dropped_parts"] > 0
    validate("only.pptx")
    assert cli("deck.py", "only.pptx", "--check")[1]["notes"] == "different"
    with ZipFile("only.pptx") as selected:
        assert "ppt/charts/chart1.xml" not in selected.namelist()
    if "--preview" in cmd:
        cli("deck.py", "distinct.pptx", "--slide", "2", "--preview", "one")
        assert [p.name for p in Path("one").iterdir()] == ["slide-2.png"]
        duplicated.slides[0].element.set("show", "0")
        duplicated.save("hidden.pptx")
        cli("deck.py", "hidden.pptx", "--preview", "visible")
        assert [p.name for p in Path("visible").glob("slide-*.png")] == ["slide-2.png"]
    presentation = Presentation("sample.pptx")
    page = presentation.slides[0]
    chart = next(s.chart for s in page.shapes if s.has_chart)
    data = CategoryChartData()
    data.categories = ["一月", "二月", "三月", "四月"]
    data.add_series("天數", [3.5, 3.3, 2.8, 2.4])
    chart.replace_data(data)
    for _ in range(2):
        box = page.shapes.add_textbox(Inches(-1), 0, Inches(2), Inches(2))
        box.text = "test"
    presentation.save("changed.pptx")
    _, after = cli("deck.py", "changed.pptx", "--slide", "1")
    assert after["notes"] == slide["notes"]
    assert next(o for o in after["objects"] if "series" in o)["series"][0]["values"][-1] == 2.4
    assert {i[0] for i in after["review"]} == {"outside", "overlap"}
    cli("deck.py", "changed.pptx", "--check", fails=True)


def xlsx():
    from openpyxl import Workbook, load_workbook
    import xlsxwriter
    sys.path.insert(0, str(SCRIPTS))
    from workbook import copy_book

    def book(*args, **options):
        return cli("workbook.py", *args, **options)

    wb = Workbook()
    wb.active.append([3, 14, "=A1*B1", "#DIV/0!"])
    wb.save("broken.xlsx")
    stats = book("inspect", "broken.xlsx")[0][0]
    assert (stats["missing"], stats["errors"], stats["formulas"]) == (1, 1, 1)
    book("check", "broken.xlsx", fails=True)
    for target, calculated in (("input.xlsx", False), ("calc.xlsx", True)):
        with xlsxwriter.Workbook(target) as wb:
            for name in (["彙總", "明細"] if calculated else ["明細", "彙總"]):
                ws = wb.add_worksheet(name)
                if name == "明細":
                    ws.write_row(0, 0, [3, 14])
                    ws.write_formula("C1", "=A1*B1", None, 42 if calculated else 0)
                    chart = wb.add_chart({"type": "column"})
                    chart.add_series({"values": "='明細'!$A$1:$B$1"})
                    ws.insert_chart("A3", chart)
                else:
                    ws.write_formula("A1", "='明細'!C1*2", None, 84 if calculated else 0)
    with ZipFile("input.xlsx") as original, ZipFile("calc.xlsx") as calc:
        copy_book(original, "mock.xlsx", calc)
    package_tests("mock.xlsx")
    row, = cli("cells.py", "mock.xlsx", "明細", "C1", "--bold", "--color", "335588", "--fill", "FEFAFA",
               "-o", "style.xlsx", local=True)
    assert row["formula"] == "A1*B1" and row["value"] == "42" and row["bold"]
    unchanged("mock.xlsx", "style.xlsx", ["xl/worksheets/sheet1.xml", "xl/styles.xml"])
    assert not load_workbook("style.xlsx")["明細"]["A1"].font.bold
    assert load_workbook("style.xlsx", data_only=True)["明細"]["C1"].value == 42
    value, blank = cli("cells.py", "style.xlsx", "明細", "C1", "D1", local=True)
    assert value["value"] == "42" and blank == dict(cell="D1", type="blank", value=None, exists=False)
    cli("cells.py", "style.xlsx", "明細", "C1", "D1", "--bold", "-o", "absent.xlsx", fails=True)
    assert not Path("absent.xlsx").exists()
    validate("style.xlsx")
    rewrite("mock.xlsx", "stale.xlsx", "xl/charts/chart1.xml", b"<c:v>14</c:v>", b"<c:v>1</c:v>")
    assert "chart cache differs" in book("check", "stale.xlsx", fails=True)
    with xlsxwriter.Workbook("linked.xlsx") as wb:
        ws = wb.add_worksheet("成本 表")
        ws.write_row(0, 0, [3, 14])
        ws.write_formula("C1", "=A1*B1", None, 0)
        ws.write_formula("D1", "=C1+8", None, 0)
        chart = wb.add_chart({"type": "line"})
        chart.add_series({"values": "='成本 表'!$C$1:$D$1"})
        ws.insert_chart("A3", chart)
    results = ["mock.xlsx"]
    if os.getenv("OFFICE_RENDER") == "1":
        book("recalc", "input.xlsx", "live.xlsx")
        results.append("live.xlsx")
        assert "成本 表!C1" in book("verify", "linked.xlsx", fails=True)
        book("recalc", "linked.xlsx", "updated.xlsx")
        book("check", "updated.xlsx")
        assert not book("verify", "updated.xlsx")[0]["stale_cells"]
        unchanged("linked.xlsx", "updated.xlsx", ["xl/worksheets/sheet1.xml", "xl/charts/chart1.xml"])
        with ZipFile("updated.xlsx") as fixed:
            for value in (b"<c:v>42</c:v>", b"<c:v>50</c:v>"):
                assert value in fixed.read("xl/charts/chart1.xml")
        validate("updated.xlsx")
    for target in results:
        assert book("check", target)[0][0]["formulas"] == 1
        assert load_workbook(target)["明細"]["C1"].value == "=A1*B1"
        cached = load_workbook(target, data_only=True)
        assert cached["明細"]["C1"].value == 42
        assert cached["彙總"]["A1"].value == 84
        with ZipFile("input.xlsx") as before, ZipFile(target) as after:
            assert set(before.namelist()) == set(after.namelist())
            assert all(before.read(n) == after.read(n) for n in before.namelist()
                       if not n.startswith("xl/worksheets/sheet"))
    book("recalc", "input.xlsx", "input.xlsx", fails=True)
    reconcile()


def reconcile():
    """Isolate paragraph selection, revision projection and presentation order."""
    word = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    pres = "http://schemas.openxmlformats.org/presentationml/2006/main"
    draw = "http://schemas.openxmlformats.org/drawingml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with ZipFile("memo.docx", "x") as z:
        z.writestr("word/document.xml", f"""<w:document xmlns:w="{word}"><w:body>
          <w:p><w:r><w:t>金额</w:t></w:r><w:del><w:r><w:t>420</w:t></w:r></w:del>
          <w:ins><w:r><w:t>４２</w:t></w:r></w:ins><w:r><w:t>元</w:t></w:r></w:p>
          <w:p><w:r><w:t>收入 4 2 元</w:t></w:r></w:p></w:body></w:document>""")
    with ZipFile("report.pptx", "x") as z:
        z.writestr("ppt/presentation.xml", f"""<p:presentation xmlns:p="{pres}" xmlns:r="{rel}">
          <p:sldIdLst><p:sldId r:id="b"/><p:sldId r:id="a"/></p:sldIdLst></p:presentation>""")
        z.writestr("ppt/_rels/presentation.xml.rels", f"""<Relationships>
          <Relationship Id="a" Type="{rel}/slide" Target="slides/slide1.xml"/>
          <Relationship Id="b" Type="{rel}/slide" Target="slides/slide2.xml"/></Relationships>""")
        for i, amount in enumerate(["4.20%", "4.25%"], 1):
            z.writestr(f"ppt/slides/slide{i}.xml", f'<a:p xmlns:a="{draw}"><a:r><a:t>增长{amount}</a:t></a:r></a:p>')
    word_target = dict(file="memo.docx", text="金额{value}元")
    slide_target = dict(file="report.pptx", page=2, text="增长{value}%", scale=0.1, places=2)

    def verify(targets, expected=42, fails=False):
        rule = dict(cell="'明細'!C1", expected=expected, targets=targets)
        Path("checks.json").write_text(json.dumps(dict(book="mock.xlsx", checks=[rule])))
        return cli("reconcile.py", "checks.json", fails=fails)

    assert [t["status"] for t in verify([word_target, slide_target])[0]] == ["ok", "ok"]
    assert "source differs" in verify([word_target], expected=0, fails=True)
    assert "value mismatch" in verify([dict(slide_target, page=1)], fails=True)
    assert "ambiguous" in verify([dict(slide_target, page=None)], fails=True)
    assert "no matching" in verify([dict(word_target, text="收入{value}元")], fails=True)
    assert "relative" in verify([dict(word_target, file="../memo.docx")], fails=True)


def pdf():
    import reportlab
    from reportlab.pdfgen import canvas
    from pypdf import PdfReader
    from PIL import Image, ImageChops, ImageDraw, ImageFont
    font = Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"

    def pages(*args, **options):
        return cli("pages.py", *args, **options)

    c = canvas.Canvas("plain.pdf", pagesize=(240, 160))
    for label in ["First", "Second"]:
        c.drawString(20, 130, label)
        c.grid([10, 110, 210], [100, 60, 20])
        c.drawString(20, 70, "Total")
        c.drawString(120, 70, "42")
        c.showPage()
    c.save()
    assert pages("tables", "plain.pdf", "--pages", "1")[0]["tables"][0][0] == ["Total", "42"]
    pages("assemble", "plain.pdf", "--pages", "2,1", "--rotate", "90", "-o", "rotated.pdf")
    selected = pages("inspect", "rotated.pdf", "--pages", "1", local=True)[0]["selected"]
    assert len(selected) == 1 and selected[0]["rotation"] == 90
    assert pages("text", "rotated.pdf")[0]["text"].startswith("Second")
    assert all(p.rotation == 90 for p in PdfReader("rotated.pdf").pages)
    pages("assemble", "plain.pdf", "rotated.pdf", "-o", "all.pdf")
    assert pages("inspect", "all.pdf")[0]["pages"] == 4
    pages("assemble", "plain.pdf", "--pages", "3", "-o", "bad.pdf", fails=True)
    c = canvas.Canvas("form.pdf", pagesize=(240, 160))
    c.drawString(20, 130, "Name")
    c.acroForm.textfield(name="name", x=20, y=80, width=170, height=25, maxlen=12)
    c.showPage()
    c.acroForm.checkbox(name="ok", x=20, y=80)
    c.showPage()
    c.save()
    fields = pages("inspect", "form.pdf")[0]["fields"]
    assert fields["name"]["max_length"] == 12 and fields["ok"]["pages"] == [2]
    answer = {"name": "Ada", "ok": "/Yes"}
    Path("input.json").write_text(json.dumps(answer))
    pages("fill", "form.pdf", "input.json", "filled.pdf")
    saved = PdfReader("filled.pdf").get_fields()
    assert all(saved[name]["/V"] == value for name, value in answer.items())
    for doc in ("form", "filled"):
        pages("render", doc+".pdf", doc, "--dpi", "72")
    for i in (1, 2):
        with Image.open(f"form/page-{i:04}.png") as blank, Image.open(f"filled/page-{i:04}.png") as filled:
            assert ImageChops.difference(blank.convert("RGB"), filled.convert("RGB")).getbbox()
    for invalid in ({"name": "x"*13}, {"ok": "Y"}, {"missing": "test"}, {"name": "李明"}):
        Path("input.json").write_text(json.dumps(invalid))
        msg = pages("fill", "form.pdf", "input.json", "bad.pdf", fails=True)
        assert "李明" not in msg and not Path("bad.pdf").exists()
    pages("assemble", "form.pdf", "-o", "bad.pdf", fails=True)
    assert set(pages("inspect", "filled.pdf", "--pages", "2")[0]["fields"]) == {"ok"}
    Path("input.json").write_text(json.dumps(answer))
    pages("fill", "form.pdf", "input.json", "static.pdf", "--font", font, "--flatten", local=True)
    assert not PdfReader("static.pdf").get_fields()
    assert "Ada" in pages("text", "static.pdf", "--pages", "1")[0]["text"]
    pages("render", "static.pdf", "static", "--dpi", "72")
    with Image.open("form/page-0002.png") as blank, Image.open("static/page-0002.png") as marked:
        assert ImageChops.difference(blank.convert("RGB"), marked.convert("RGB")).getbbox()
    layout, = pages("layout", "plain.pdf", "--pages", "1")
    assert layout["size"] == [240, 160] and layout["words"][0]["text"] == "First"
    entry = dict(page=2, box=[15, 103, 105, 135], text="Ada", align=1)
    Path("overlay.json").write_text(json.dumps([entry]))
    pages("overlay", "plain.pdf", "overlay.json", "labeled.pdf", "--font", font, local=True)
    first, second = pages("text", "labeled.pdf")
    assert "Ada" not in first["text"] and "Ada" in second["text"]
    for bad in [[entry, entry], [dict(entry, box=[21, 30, 26, 53], size=6)], [dict(entry, page=3)],
                [dict(entry, box=[-1, 20, 30, 50])], [dict(entry, text="中文")]]:
        Path("overlay.json").write_text(json.dumps(bad))
        pages("overlay", "plain.pdf", "overlay.json", "bad.pdf", "--font", font, fails=True)
        assert not Path("bad.pdf").exists()
    cjk = os.getenv("OFFICE_CJK_FONT")
    if cjk:
        answer["name"] = "李明 A36"
        Path("input.json").write_text(json.dumps(answer))
        for output, opts in (("cjk.pdf", []), ("printed.pdf", ["--flatten"])):
            pages("fill", "form.pdf", "input.json", output, "--font", cjk, *opts)
        assert PdfReader("cjk.pdf").get_fields()["name"]["/V"] == answer["name"]
        assert "李明 A36" in pages("text", "printed.pdf", "--pages", "1")[0]["text"]
    if data := os.getenv("OFFICE_TESSDATA"):
        scan = canvas.Canvas("scan.pdf", pagesize=(420, 150))
        for msg in ("First page", "Order total 420"):
            image = Image.new("RGB", (840, 300), "white")
            ImageDraw.Draw(image).text((32, 110), msg, font=ImageFont.truetype(str(font), 55), fill="black")
            scan.drawInlineImage(image, 0, 0, 420, 150)
            scan.showPage()
        scan.save()
        assert not pages("text", "scan.pdf", "--pages", "2")[0]["text"]
        result, = pages("ocr", "scan.pdf", "--tessdata", data, "--lang", "eng", "--pages", "2", "--layout", "line")
        assert result["page"] == 2 and result["text"].strip() == "Order total 420"
        pages("ocr", "scan.pdf", "--tessdata", data, "--lang", "no_such_language", fails=True)


if __name__ == "__main__":
    from office_regression import checks
    {"docx": docx, "pptx": pptx, "xlsx": xlsx, "pdf": pdf}[NAME]()
    checks(NAME, cli, validate)
