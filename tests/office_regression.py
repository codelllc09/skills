"""One-variable regressions. Inputs and outputs live in the test runner's temporary directory."""
from pathlib import Path
from zipfile import ZipFile
import json
import os


def mutate(source, output, part, update):
    from lxml import etree as ET
    with ZipFile(source) as before, ZipFile(output, "x") as after:
        assert part in before.namelist()
        for name in before.namelist():
            data = before.read(name)
            if name == part:
                root = ET.fromstring(data)
                update(root)
                changed = ET.tostring(root)
                assert changed != ET.tostring(ET.fromstring(data))
                data = changed
            after.writestr(name, data)


def pptx(cli, validate):
    from lxml import etree as ET
    from pptx import Presentation
    from pptx.util import Inches
    from io import BytesIO
    import xlsxwriter
    relpart = "ppt/notesMasters/_rels/notesMaster1.xml.rels"
    chart = "ppt/charts/chart1.xml"
    slide = "ppt/slides/slide1.xml"
    with ZipFile("sample.pptx") as z:
        def theme(part):
            return next(r.get("Target") for r in ET.fromstring(z.read(part)) if r.get("Type").endswith("/theme"))
        a, b = theme("ppt/slideMasters/_rels/slideMaster1.xml.rels"), theme(relpart)
        assert a != b, "slide and notes masters must own different themes"
        assert z.read("ppt/"+a[3:]) == z.read("ppt/"+b[3:])
        for part in ("ppt/notesMasters/notesMaster1.xml", "ppt/notesSlides/notesSlide1.xml"):
            shapes = {s.find(".//{*}ph").get("type"): s for s in ET.fromstring(z.read(part)).iterfind(".//{*}sp")}
            for key in ("sldImg", "sldNum", "body"):
                assert int(shapes[key].find(".//{*}xfrm/{*}ext").get("cx")) > 0
    def share(rels):
        next(r for r in rels if r.get("Type").endswith("/theme")).set("Target", a)
    mutate("sample.pptx", "shared.pptx", relpart, share)
    assert "shared master theme" in cli("validate.py", "shared.pptx", fails=True)
    assert "shared master theme" in cli("deck.py", "shared.pptx", "--check", fails=True)
    cli("compose.py", "shared.pptx", "split.pptx", "--repair-themes")
    validate("split.pptx")
    assert cli("deck.py", "split.pptx", "--check")[1]["notes"] == cli("deck.py", "sample.pptx")[1]["notes"]
    mutate("sample.pptx", "numbered.pptx", "ppt/presentation.xml", lambda r: r.set("firstSlideNum", "7"))
    cli("compose.py", "numbered.pptx", "numbered-copy.pptx", "--slides", "1,1")
    with ZipFile("numbered-copy.pptx") as z:
        for i in (1, 2):
            for path in (f"ppt/slides/slide{i}.xml", f"ppt/notesSlides/notesSlide{i}.xml"):
                v = ET.fromstring(z.read(path)).find('.//{*}fld[@type="slidenum"]/{*}t')
                assert v.text == str(6+i), (path, v.text)
    cli("compose.py", "numbered-copy.pptx", "renumbered.pptx", "--slides", "2,1")
    listing = cli("chart_edit.py", "list", "renumbered.pptx")
    assert {r["chart"]: r["owners"] for r in listing} == {
        "ppt/charts/chart1.xml": [{"slide": 2, "shape": 5}], "ppt/charts/chart2.xml": [{"slide": 1, "shape": 5}]}
    cli("deck.py", "renumbered.pptx", "--check")
    def stack(root, series=True):
        bar = root.find(".//{*}barChart")
        bar.find("{*}grouping").set("val", "stacked")
        labels = bar.find("{*}ser/{*}dLbls" if series else "{*}dLbls")
        lead = labels.find("{*}showLegendKey")
        pos = ET.Element("{http://schemas.openxmlformats.org/drawingml/2006/chart}dLblPos", val="outEnd")
        labels.insert(labels.index(lead) if lead is not None else 0, pos)
    mutate("sample.pptx", "group-level.pptx", chart, lambda root: stack(root, False))
    validate("group-level.pptx")
    for output, part, edit, error in [
        ("axes", chart, lambda r: r.find(".//{*}barChart/{*}axId").set("val", "101"), "undefined axis"),
        ("cross", chart, lambda r: r.find(".//{*}crossAx").set("val", "102"), "undefined axis"),
        ("stack", chart, stack, "label position"),
        ("ids", slide, lambda r: r.findall(".//{*}cNvPr")[2].set("id", "2"), "duplicate shape ID"),
    ]:
        path = output+".pptx"
        mutate("sample.pptx", path, part, edit)
        assert error in cli("validate.py", path, fails=True)
        assert error in cli("deck.py", path, "--check", fails=True)
    def repeat(root):
        a, b = root.findall(".//{*}barChart/{*}axId")
        b.set("val", a.get("val"))
    mutate("sample.pptx", "repeat.pptx", chart, repeat)
    assert "repeated axis" in cli("validate.py", "repeat.pptx", fails=True)

    def alternative(root):
        tree = root.find(".//{*}spTree")
        mc = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
        group = ET.SubElement(tree, mc+"AlternateContent")
        branch = ET.SubElement(group, mc+"Choice", Requires="p")
        branch.append(tree.find("{*}sp"))
        ET.SubElement(group, mc+"Fallback")
    mutate("sample.pptx", "alternate.pptx", slide, alternative)
    assert cli("deck.py", "alternate.pptx")[1]["partial"] == [{"kind": "alternate content", "shape": "2"}]
    deck = Presentation()
    page = deck.slides.add_slide(deck.slide_layouts[6])
    obj = page.shapes.add_table(4, 2, Inches(1), Inches(1), Inches(5), Inches(3))
    for i, line in enumerate([("Region", "Amount"), ("A", "120"), ("B", "80"), ("Total", "200")]):
        for j, val in enumerate(line):
            obj.table.cell(i, j).text = val
    rule = dict(slide=1, shape=obj.shape_id, rows=[2, 3], total=4, columns=[2])
    Path("totals.json").write_text(json.dumps([rule]))
    deck.save("correct.pptx")
    cli("deck.py", "correct.pptx", "--totals", "totals.json")
    obj.table.cell(3, 1).text = "250"
    deck.save("incorrect.pptx")
    assert "total mismatch" in cli("deck.py", "incorrect.pptx", "--totals", "totals.json", fails=True)
    original = Presentation("sample.pptx")
    obj = next(s for s in original.slides[0].shapes if s.has_chart)
    workbook = obj.chart.part.chart_workbook.xlsx_part
    buf = BytesIO()
    with xlsxwriter.Workbook(buf, {"in_memory": True}) as wb:
        data = wb.add_worksheet("Sheet1")
        data.write_string("B1", "平均配送天數")
        data.write_column("A2", ["一月", "二月", "三月", "四月"])
        data.write_column("B2", [3.5, 3.3, 2.8, 2.5])
        wb.add_worksheet("Assumptions").write("A1", 257)
    workbook.blob = buf.getvalue()
    original.save("extra.pptx")
    listing, = cli("chart_edit.py", "list", "extra.pptx")
    assert "Sheet1!$B$2:$B$5" in listing["ranges"]
    cli("chart_edit.py", "set", "extra.pptx", "retained.pptx", chart, "Sheet1!B5", "2.4")
    validate("retained.pptx")
    after = cli("deck.py", "retained.pptx", "--check")[1]
    assert next(s for s in after["objects"] if "series" in s)["series"][0]["values"][-1] == 2.4
    with ZipFile("retained.pptx") as z, ZipFile(buf) as before, ZipFile(BytesIO(z.read(listing["workbook"]))) as b:
        assert before.namelist() == b.namelist()
        for name in before.namelist():
            if name != "xl/worksheets/sheet1.xml":
                assert before.read(name) == b.read(name), name
    cli("chart_edit.py", "set", "extra.pptx", "invalid.pptx", chart, "Assumptions!A1", "10", fails=True)
    assert not Path("invalid.pptx").exists()


def docx(cli, validate):
    from copy import deepcopy
    from docx import Document
    from lxml import etree as ET
    from io import BytesIO
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    main = "word/document.xml"

    def native(*args, **kwargs):
        return cli("native.py", *args, **kwargs)

    def root(path, part=main):
        with ZipFile(path) as z:
            return ET.fromstring(z.read(part))

    doc = Document()
    # The bundled python-docx template omits the required zoom percent.
    doc.settings.element.find(w+"zoom").set(w+"percent", "100")
    p = doc.add_paragraph("Volume ")
    p.add_run("42").bold = True
    p.add_run(" units")
    doc.add_paragraph("See HERE.")
    doc.save("from-zero.docx")
    native("note", "from-zero.docx", "notes.docx", "1", "42", "Source A")
    native("note", "notes.docx", "both.docx", "1", "units", "More", "--kind", "endnote")
    validate("both.docx")
    cli("review.py", "check", "both.docx")
    assert [n.tag for n in root("both.docx").iter(w+"footnoteReference", w+"endnoteReference")] == [
        w+"footnoteReference", w+"endnoteReference"]
    for kind in ("footnote", "endnote"):
        data = root("both.docx", "word/"+kind+"s.xml")
        assert len(list(data.iter(w+kind+"Ref"))) == 1
        assert len(list(data.iter(w+"separator"))) == 1
        bad = "miss-"+kind+".docx"
        mutate("both.docx", bad, main, lambda r: r.find(".//"+w+kind+"Reference").set(w+"id", "97"))
        for command in [("validate.py", bad), ("review.py", "check", bad, "--original", "both.docx")]:
            assert "unresolved "+kind in cli(*command, fails=True)
    mutate("sample.docx", "style-id.docx", "word/styles.xml", lambda r: r.append(deepcopy(r.find(w+"style"))))
    assert "duplicate style ID" in cli("review.py", "check", "style-id.docx", fails=True)
    native("control", "both.docx", "template.docx", "1", "42", "AMOUNT")
    assert native("controls", "template.docx")[0]["text"] == "42"
    Path("values.json").write_text(json.dumps({"AMOUNT": "126"}))
    native("fill", "template.docx", "filled.docx", "values.json")
    sdt = root("filled.docx").find(".//"+w+"sdt")
    assert sdt.find(".//"+w+"b") is not None and sdt.find(".//"+w+"t").text == "126"
    validate("filled.docx")
    def lock(r):
        ET.SubElement(r.find(".//"+w+"sdtPr"), w+"lock", {w+"val": "contentLocked"})
    mutate("template.docx", "locked.docx", main, lock)
    native("fill", "locked.docx", "unexpected.docx", "values.json", fails=True)
    assert not Path("unexpected.docx").exists()
    native("caption", "filled.docx", "cap.docx", "1", "Delivery", "--bookmark", "fig_volume", "--label", "Figure")
    native("reference", "cap.docx", "ref.docx", "3", "HERE", "fig_volume")
    fields = [f.get(w+"instr") for f in root("ref.docx").iter(w+"fldSimple")]
    assert "SEQ Figure" in fields[0] and "REF fig_volume" in fields[1]
    assert "HERE" not in "".join(t.text or "" for t in root("ref.docx").iter(w+"t"))
    validate("ref.docx")
    native("reference", "cap.docx", "unexpected.docx", "3", "HERE", "absent", fails=True)
    Path("series.json").write_text(json.dumps({"title": "Sales", "categories": ["A", "B"],
                                             "series": {"2026": [10, 20], "2027": [11, 24]}}))
    native("chart", "ref.docx", "chart.docx", "1", "series.json")
    validate("chart.docx")
    with ZipFile("chart.docx") as z:
        chart = next(n for n in z.namelist() if n.startswith("word/charts/chart") and n.endswith(".xml"))
        embedded = next(n for n in z.namelist() if n.endswith(".xlsx"))
        assert len(list(ET.fromstring(z.read(chart)).iterfind(".//{*}ser"))) == 2
        with ZipFile(BytesIO(z.read(embedded))) as b:
            assert ET.fromstring(b.read("xl/worksheets/sheet1.xml")).find('.//{*}c[@r="C3"]/{*}v').text == "24"
    Document("chart.docx").save("word-reopened.docx")
    validate("word-reopened.docx")
    cli("chart_edit.py", "set", "chart.docx", "newdata.docx", chart, "Data!C3", "35")
    validate("newdata.docx")
    assert root("newdata.docx", chart).findall(".//{*}ser")[1].findall(".//{*}numCache/{*}pt/{*}v")[-1].text == "35"
    cli("review.py", "comment", "sample.docx", "parent.docx", "2", "420 件", "Check", "--author", "A")
    mutate("parent.docx", "lost-end.docx", main, lambda r: r.find(".//"+w+"commentRangeEnd").getparent().remove(
        r.find(".//"+w+"commentRangeEnd")))
    assert "incomplete comment range" in cli("review.py", "check", "lost-end.docx", fails=True)
    cli("review.py", "reply", "lost-end.docx", "invalid.docx", "0", "ok", "--author", "B", fails=True)
    assert not Path("invalid.docx").exists()

    def point(doc):
        for x in doc.iter(w+"commentRangeStart", w+"commentRangeEnd"):
            x.getparent().remove(x)
    mutate("parent.docx", "point.docx", main, point)
    cli("review.py", "check", "point.docx")
    cli("review.py", "reply", "point.docx", "answered.docx", "0", "ok", "--author", "B")
    assert len(list(root("answered.docx").iter(w+"commentReference"))) == 2
    assert not list(root("answered.docx").iter(w+"commentRangeStart"))
    cli("review.py", "check", "answered.docx", "--original", "point.docx")
    with ZipFile("parent.docx") as src, ZipFile("renamed.docx", "x") as out:
        for n in src.namelist():
            content = src.read(n)
            if n in ("[Content_Types].xml", "word/_rels/document.xml.rels"):
                content = content.replace(b"comments.xml", b"comments2.xml")
            out.writestr(n.replace("comments.xml", "comments2.xml"), content)
    assert cli("review.py", "inspect", "renamed.docx")[-1]["part"] == "word/comments2.xml"
    cli("review.py", "reply", "renamed.docx", "thread2.docx", "0", "ok", "--author", "B")
    cli("review.py", "check", "thread2.docx", "--original", "renamed.docx")
    for tag in ("commentReference", "commentRangeStart", "commentRangeEnd"):
        assert {n.get(w+"id") for n in root("thread2.docx").iter(w+tag)} == {"0", "1"}
    validate("thread2.docx")
    def wrong_type(root):
        root.find('*[@PartName="/word/commentsExtended.xml"]').set(
            "ContentType", "application/vnd.ms-word.commentsExtended+xml")
    mutate("thread2.docx", "wrong-mime.docx", "[Content_Types].xml", wrong_type)
    assert "wrong commentsExtended content type" in cli("validate.py", "wrong-mime.docx", fails=True)
    cli("review.py", "remove-comments", "thread2.docx", "clean2.docx")
    validate("clean2.docx")
    assert "comment lost" in cli("review.py", "check", "clean2.docx", "--original", "thread2.docx", fails=True)
    cli("review.py", "check", "clean2.docx", "--original", "thread2.docx", "--clean")
    assert "word/comments2.xml" not in ZipFile("clean2.docx").namelist()
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    doc = Document("from-zero.docx")
    rid = doc.part.relate_to("https://example.org/one", RT.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), rid)
    link.append(doc.paragraphs[0].add_run("site")._r)
    doc.paragraphs[0]._p.append(link)
    doc.save("linked.docx")
    mutate("linked.docx", "redirected.docx", "word/_rels/document.xml.rels",
           lambda r: r.find(f'*[@Id="{rid}"]').set("Target", "https://example.org/two"))
    assert "hyperlink target" in cli("review.py", "check", "redirected.docx", "--original", "linked.docx", fails=True)
    tables = Document("from-zero.docx")
    left, middle, right = tables.add_table(rows=1, cols=3).rows[0].cells
    left.text = "Start"
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), tables.part.relate_to("https://example.org/table", RT.HYPERLINK, is_external=True))
    link.append(middle.paragraphs[0].add_run("OnlyLink")._r)
    middle.paragraphs[0]._p.append(link)
    right.text = "End"
    tables.save("table.docx")
    native("merge", "table.docx", "combined.docx", "1", "1", "1", "2")
    validate("combined.docx")
    row = Document("combined.docx").tables[0].rows[0]
    assert row.cells[0].text == "Start\nOnlyLink" and row.cells[2].text == "End"
    cli("review.py", "check", "combined.docx", "--original", "table.docx")
    native("merge", "combined.docx", "invalid.docx", "1", "1", "1", "2", fails=True)
    mutate("linked.docx", "outside.docx", "word/_rels/document.xml.rels",
           lambda r: r.find(f'*[@Id="{rid}"]').set("Target", "file:///external.docx"))
    assert "linked content" in cli("preview.py", "outside.docx", "blocked", fails=True, local=True)
    assert not Path("blocked").exists()
    if os.getenv("OFFICE_RENDER") == "1":
        doc.add_page_break()
        doc.add_paragraph("Second page only")
        doc.add_page_break()
        doc.add_paragraph("Another ending")
        doc.save("three pages.docx")
        cli("preview.py", "three pages.docx", "range", "--pages", "2")
        assert [p.name for p in Path("range").iterdir()] == ["page-2.png"]
        cli("preview.py", "three pages.docx", "all")
        assert len(list(Path("all").iterdir())) == 3
        assert Path("range/page-2.png").read_bytes() == Path("all/page-2.png").read_bytes()


def xlsx(cli, validate):
    from openpyxl import load_workbook
    from lxml import etree as ET
    import xlsxwriter
    part = "xl/worksheets/sheet1.xml"
    for mode in ("right", "wrong", "array", "dynamic"):
        with xlsxwriter.Workbook(mode+".xlsx") as book:
            sheet = book.add_worksheet("Sales")
            sheet.write_row("A1", ["Units", "Price", "Sales"])
            sheet.write_row("A2", [3, 20])
            sheet.write_row("A3", [6, 10])
            if mode == "array":
                sheet.write_array_formula("C2:C3", "{=A2:A3*B2:B3}")
            elif mode == "dynamic":
                sheet.write_dynamic_array_formula("C2:C3", "=A2:A3*B2:B3")
            else:
                sheet.write_formula("C2", "=A2*B2", None, 60)
                sheet.write_formula("C3", "=A3*B3" if mode == "right" else "=A2*B2", None, 60)
            sheet.write_formula("C4", "=SUM(C2:C3)", None, 120)
            sheet.write_string("D2", "0012345678901234567")
            sheet.write_rich_string("D3", "Normal", book.add_format({"bold": True, "font_size": 11}), " bold")
            sheet.insert_textbox("A6", "Keep me")
    def run(*args, **options):
        return cli("workbook.py", *args, **options)
    run("check", "right.xlsx")
    run("check", "wrong.xlsx")
    def shared(root):
        a, b = [root.find(f'.//{{*}}c[@r="{addr}"]/{{*}}f') for addr in ("C2", "C3")]
        a.attrib.update({"t": "shared", "si": "3", "ref": "C2:C3"})
        b.attrib.update({"t": "shared", "si": "3"})
        b.text = None
    mutate("right.xlsx", "shared.xlsx", part, shared)
    validate("shared.xlsx")
    mutate("shared.xlsx", "unresolved.xlsx", part,
           lambda root: root.find('.//{*}c[@r="C3"]/{*}f').set("si", "4"))
    assert "missing shared formula leader" in cli("validate.py", "unresolved.xlsx", fails=True)
    mutate("array.xlsx", "data-table.xlsx", part,
           lambda root: root.find('.//{*}c[@r="C2"]/{*}f').set("t", "dataTable"))
    assert "dataTable" in run("recalc", "data-table.xlsx", "unexpected.xlsx", fails=True)
    with xlsxwriter.Workbook("strings.xlsx", {"strings_to_formulas": False, "strings_to_urls": False}) as b:
        sheet = b.add_worksheet()
        sheet.write_row("A1", ["=2+3", "{=2+3}", "https://example.org"])
        sheet.write_formula("A2", "=FALSE()", None, 0)
    assert all(c.data_type == "s" and c.hyperlink is None for c in load_workbook("strings.xlsx").active[1])
    changes = Path("change.json")
    changes.write_text(json.dumps({"Sales!B3": 11}))
    before = Path("right.xlsx").read_bytes()
    rules = [{"set": {"Sales!B3": v}, "expect": {"Sales!C3": out, "Sales!C4": out+60}}
             for v, out in ((11, 66), (0, 0), (None, 0))]
    Path("cases.json").write_text(json.dumps(rules))
    Path("one.json").write_text(json.dumps(rules[:1]))
    Path("invalid.json").write_text(json.dumps([{"set": {"Sales!C3": 11}, "expect": {"Sales!C4": 71}}]))
    assert "formula" in run("trial", "right.xlsx", "invalid.json", fails=True)
    assert "dynamic" in run("recalc", "dynamic.xlsx", "unexpected.xlsx", fails=True)
    assert not Path("unexpected.xlsx").exists()
    if os.getenv("OFFICE_RENDER") == "1":
        assert all(row["passed"] for row in run("trial", "right.xlsx", "cases.json")[0])
        result = json.loads(run("trial", "wrong.xlsx", "one.json", fails=True))
        assert result[0]["actual"]["Sales!C4"] == 120 and not result[0]["passed"]
        run("edit", "right.xlsx", "change.json", "revised.xlsx")
        assert load_workbook("revised.xlsx", data_only=True)["Sales"]["C4"].value == 126
        assert Path("right.xlsx").read_bytes() == before
        with ZipFile("revised.xlsx") as after, ZipFile("right.xlsx") as original:
            assert original.namelist() == after.namelist()
            for n in original.namelist():
                if n != part:
                    assert original.read(n) == after.read(n), n
        run("recalc", "array.xlsx", "array-ok.xlsx")
        with ZipFile("array-ok.xlsx") as z:
            xml = ET.fromstring(z.read(part))
            assert xml.find('.//{*}c[@r="C2"]/{*}f').get("ref") == "C2:C3"
            assert xml.find('.//{*}c[@r="C3"]/{*}v').text == "60"
        assert not run("verify", "array-ok.xlsx")[0]["stale_cells"]
        validate("array-ok.xlsx")
        run("edit", "shared.xlsx", "change.json", "revised-shared.xlsx")
        assert load_workbook("revised-shared.xlsx", data_only=True)["Sales"]["C4"].value == 126
        with ZipFile("revised-shared.xlsx") as z:
            assert ET.fromstring(z.read(part)).find('.//{*}c[@r="C3"]/{*}f').get("si") == "3"
        assert "Sheet1!A2" in run("verify", "strings.xlsx", fails=True)
        mutate("shared.xlsx", "unsupported.xlsx", part,
               lambda root: setattr(root.find('.//{*}c[@r="C2"]/{*}f'), "text", "_xlfn.MISSING_EXAMPLE(A2)"))
        run("recalc", "unsupported.xlsx", "unexpected.xlsx", fails=True)
        assert not Path("unexpected.xlsx").exists()


def pdf(cli):
    from reportlab.pdfgen.canvas import Canvas
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject as K, NumberObject, TextStringObject

    def pages(*args, **options):
        return cli("pages.py", *args, **options)

    doc = Canvas("group.pdf", pagesize=(340, 240))
    form = doc.acroForm
    form.textfield(name="code", x=20, y=170, width=120, height=24, maxlen=5, fontSize=0, fieldFlags="comb")
    for i, name in enumerate("AB"):
        form.radio(name="mode", value=name, selected=i == 0, x=20+60*i, y=100)
    form.choice(name="city", options=[("Long Name", "LN"), ("Metro", "M"), "X"], value="M",
                x=20, y=40, width=140, height=22)
    doc.showPage()
    doc.save()
    writer = PdfWriter(clone_from="group.pdf")
    writer.root_object["/AcroForm"]["/Fields"].pop(0)
    page = writer.pages[0]
    page[K("/Annots")] = writer._add_object(page["/Annots"])
    writer.write("orphan.pdf")
    info = pages("inspect", "orphan.pdf")[0]["fields"]
    assert not info["code"]["linked"] and info["code"]["recoverable"]
    assert info["code"]["widgets"][0]["rect"] == [20, 170, 140, 194]
    assert [w["options"] for w in info["mode"]["widgets"]] == [["/A"], ["/B"]]
    assert info["city"]["labels"]["LN"] == "Long Name" and info["city"]["labels"]["X"] == "X"
    pages("assemble", "orphan.pdf", "-o", "invalid.pdf", fails=True)
    values = {"code": "12345", "mode": "/B", "city": "LN"}
    Path("answers.json").write_text(json.dumps(values))
    pages("fill", "orphan.pdf", "answers.json", "recovered.pdf")
    pdf = PdfReader("recovered.pdf")
    assert all(pdf.get_fields()[k]["/V"] == v for k, v in values.items())
    widgets = [r.get_object() for r in pdf.pages[0]["/Annots"]]
    assert [w["/AS"] for w in widgets[1:3]] == ["/Off", "/B"]
    comb = widgets[0]["/AP"]["/N"].get_data()
    assert all(f"({n}) Tj".encode() in comb for n in "12345") and b"(12345) Tj" not in comb
    assert b"Long Name" in widgets[-1]["/AP"]["/N"].get_data()
    pages("fill", "orphan.pdf", "answers.json", "recovered-flat.pdf", "--flatten")
    assert not PdfReader("recovered-flat.pdf").get_fields()
    assert "Long Name" in pages("text", "recovered-flat.pdf")[0]["text"]
    confusing = PdfWriter(clone_from="group.pdf")
    confusing.pages[0]["/Annots"][-1].get_object()[K("/T")] = TextStringObject("code")
    confusing.write("duplicate.pdf")
    assert "ambiguous" in pages("fill", "duplicate.pdf", "answers.json", "invalid.pdf", fails=True)
    grouped = PdfWriter(clone_from="group.pdf")
    fields = grouped.root_object["/AcroForm"]["/Fields"]
    child = fields.pop(0)
    parent = DictionaryObject({K("/T"): TextStringObject("parent"), K("/FT"): K("/Tx"),
                               K("/Ff"): NumberObject(1), K("/MaxLen"): NumberObject(4),
                               K("/Kids"): ArrayObject([child])})
    child.get_object()[K("/Parent")] = grouped._add_object(parent)
    for key in ["/FT", "/MaxLen", "/Ff"]:
        child.get_object().pop(key, None)
    fields.append(parent.indirect_reference)
    grouped.write("inherited.pdf")
    nested = pages("inspect", "inherited.pdf")[0]["fields"]["parent.code"]
    assert nested["readonly"] and nested["max_length"] == 4
    Path("answers.json").write_text(json.dumps({"parent.code": "A"}))
    assert "read-only" in pages("fill", "inherited.pdf", "answers.json", "invalid.pdf", fails=True)
    assert not Path("invalid.pdf").exists()
    broken = PdfWriter(clone_from="group.pdf")
    broken.pages[0]["/Annots"][0].get_object()[K("/P")] = broken._add_object(DictionaryObject())
    broken.write("bad-page.pdf")
    field = pages("inspect", "bad-page.pdf")[0]["fields"]["code"]
    assert field["pages"] == [1] and "widget page mismatch" in field["issues"]
    doc = Canvas("sibling.pdf", pagesize=(300, 200))
    for i in range(2):
        doc.acroForm.textfield(name=f"code{i}", x=20, y=30+65*i, width=100, height=24, value=f"keep{i}")
    doc.showPage()
    doc.save()
    writer = PdfWriter(clone_from="sibling.pdf")
    fields = writer.root_object["/AcroForm"]["/Fields"]
    for ref in fields:
        ref.get_object()[K("/T")] = TextStringObject("code")
    child = fields.pop()
    parent = DictionaryObject({K("/T"): TextStringObject("dept"), K("/Kids"): ArrayObject([child])})
    child.get_object()[K("/Parent")] = writer._add_object(parent)
    fields.append(parent.indirect_reference)
    writer.write("nested.pdf")
    Path("answers.json").write_text(json.dumps({"code": "Z"}))
    pages("fill", "nested.pdf", "answers.json", "root-only.pdf")
    nested = PdfReader("root-only.pdf").get_fields()
    assert nested["code"]["/V"] == "Z" and nested["dept.code"]["/V"] == "keep1"


def checks(name, cli, validate):
    if name == "pdf":
        pdf(cli)
    if name == "xlsx":
        xlsx(cli, validate)
    if name == "docx":
        docx(cli, validate)
    if name == "pptx":
        pptx(cli, validate)
