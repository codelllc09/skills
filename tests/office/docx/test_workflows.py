"""Document-level workflows on generated copies, independent of the small-edit checks."""
from copy import deepcopy
import csv
from io import BytesIO
from importlib.util import find_spec
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from docx import Document
from lxml import etree as ET
import xlsxwriter

from test_docx import (CEX, CID, DOC, W, change, cli, defaults, edit, image_fixture, modern,
                       native, plain, review, sec, tree)
from validate_docx import Schemas, audit


class Workflows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schemas = Schemas(Path(os.environ["OFFICE_SCHEMAS"])) if os.environ.get("OFFICE_SCHEMAS") else None

    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(work.name)
        doc = defaults(Document())
        doc.add_heading("运行记录", level=1)
        p = doc.add_paragraph("数据来自")
        p.add_run("第二轮").italic = True
        doc.add_paragraph("附件")
        doc.save("draft.docx")
        self.raw = Path("draft.docx").read_bytes()

    def tearDown(self):
        self.assertEqual(self.raw, Path("draft.docx").read_bytes())
        self.assertFalse(Path("bad.docx").exists())

    def valid(self, *files):
        for name in files:
            self.assertFalse(audit(Path(name), self.schemas)[0], name)
            Document(name)

    def test_section_preferences_and_selective_watermark(self):
        sec("set", "draft.docx", "paper.docx", 1, "--paper", "a4", "--margins-mm", 23, 25, 30, 20)
        sec("set", "draft.docx", "bad.docx", 1, "--margins-mm", 30, 150, 30, 150, fail=True)
        self.assertAlmostEqual(Document("paper.docx").sections[0].left_margin.mm, 20, places=1)
        for mode in ("comments", "readOnly", "forms", "trackedChanges"):
            path = mode+".docx"
            sec("restrict", "paper.docx", path, mode)
            pref = tree(path, "word/settings.xml").find(W+"documentProtection")
            self.assertEqual((pref.get(W+"edit"), pref.get(W+"enforcement")), (mode, "1"))
            sec("restrict", path, "off-"+path, "off")
            self.assertIsNone(tree("off-"+path, "word/settings.xml").find(W+"documentProtection"))
            self.valid(path, "off-"+path)
        sec("add-watermark", "paper.docx", "wm.docx", "--text", "DRAFT")
        sec("add-watermark", "wm.docx", "both.docx", "--text", "REFERENCE")
        self.assertEqual([r["text"] for r in sec("watermarks", "both.docx")], ["DRAFT", "REFERENCE"])
        sec("remove-watermarks", "both.docx", "left.docx", "--text", "DRAFT")
        self.assertEqual([r["text"] for r in sec("watermarks", "left.docx")], ["REFERENCE"])
        sec("remove-watermarks", "left.docx", "bad.docx", "--text", "DRAFT", fail=True)
        self.valid("paper.docx", "both.docx", "left.docx")

    def test_control_scope(self):
        native("control", "draft.docx", "first.docx", 2, "第二轮", "Phase")
        box = next(tree("first.docx").iter(W+"sdt"))
        sec("story", "first.docx", "head.docx", 1, "header", "--text", "类别")
        def add(root):
            other = deepcopy(box)
            other.find(W+"sdtPr/"+W+"id").set(W+"val", "417")
            root.find(W+"p").append(other)
        change("head.docx", "ready.docx", add, "word/header1.xml")
        data = Path("data.json")
        data.write_text(json.dumps({"Phase": "复测阶段"}))
        native("fill", "ready.docx", "bad.docx", data, "--running", fail=True)
        native("fill", "ready.docx", "body.docx", data)
        rows = native("controls", "body.docx", "--running")
        self.assertEqual({r["part"]: r["text"] for r in rows}, {DOC: "复测阶段", "word/header1.xml": "第二轮"})
        native("fill", "ready.docx", "done.docx", data, "--running", "--all-matches")
        self.assertEqual([r["text"] for r in native("controls", "done.docx", "--running")], ["复测阶段"]*2)
        self.valid("body.docx", "done.docx")
        def merge_field(root):
            from sections import field_runs
            sdt = next(root.iter(W+"sdt"))
            start, instr, sep, cached, end = field_runs("MERGEFIELD Phase")
            for n in (start, instr, sep):
                sdt.addprevious(n)
            sdt.addnext(end)
        change("first.docx", "merged.docx", merge_field)
        native("fill", "merged.docx", "bad.docx", data, fail=True)
        sec("restrict", "first.docx", "locked.docx", "readOnly")
        native("fill", "locked.docx", "bad.docx", data, fail=True)

    def test_compose_notes_hyperlinks_and_numbering(self):
        from package_io import RID, relpath
        for i in (1, 2):
            doc = defaults(Document())
            doc.add_paragraph("观测"+str(i))
            doc.add_paragraph("追加资料")
            doc.save(f"raw{i}.docx")
            native("list", f"raw{i}.docx", f"list{i}.docx", 1, "decimal" if i == 1 else "roman")
            cli("links", "add", f"list{i}.docx", f"link{i}.docx", 2, "资料", f"https://example.org/data/{i}")
            native("note", f"link{i}.docx", f"note{i}.docx", 1, "观测", f"附录 {i}", "--link-text", "附录",
                   "--url", f"https://example.org/appendix/{i}")
        originals = [Path(f"note{i}.docx").read_bytes() for i in (1, 2)]
        row, = cli("compose", "append", "note1.docx", "note2.docx", "both.docx")
        self.assertEqual((row["blocks"], row["notes"]), (2, 1))
        self.valid("both.docx")
        body = tree("both.docx")
        self.assertEqual(len({n.get(W+"val") for n in body.iter(W+"numId")}), 2)
        ids = [n.get(W+"id") for n in body.iter(W+"footnoteReference")]
        self.assertEqual(len(set(ids)), 2)
        for path, label in [(DOC, "data"), ("word/footnotes.xml", "appendix")]:
            target = {n.get("Id"): n.get("Target") for n in tree("both.docx", relpath(path))}
            names = [target[n.get(RID+"id")] for n in tree("both.docx", path).iter(W+"hyperlink")]
            self.assertEqual(names, [f"https://example.org/{label}/{i}" for i in (1, 2)])
        self.assertEqual(originals, [Path(f"note{i}.docx").read_bytes() for i in (1, 2)])
        review("comment", "note2.docx", "annotations.docx", 2, "追加", "要保留", "--author", "甲")
        cli("compose", "append", "note1.docx", "annotations.docx", "bad.docx", fail=True)

    def test_apply_style_pack_retains_body(self):
        from docx.shared import Pt
        reference = defaults(Document())
        reference.styles["Heading 1"].font.size = Pt(18)
        reference.styles["Normal"].font.name = "Example Serif"
        reference.add_paragraph("不要带入这一行")
        reference.save("reference.docx")
        cli("compose", "styles", "draft.docx", "reference.docx", "styled.docx")
        self.valid("styled.docx")
        doc = Document("styled.docx")
        self.assertEqual(doc.styles["Heading 1"].font.size.pt, 18)
        self.assertEqual(doc.styles["Normal"].font.name, "Example Serif")
        with ZipFile("styled.docx") as a, ZipFile("draft.docx") as b:
            self.assertEqual(a.read(DOC), b.read(DOC))
        cli("compose", "styles", "draft.docx", "reference.docx", "draft.docx", fail=True)

    def test_audit_and_explicit_cleanup(self):
        from docx.shared import Pt
        doc = Document("draft.docx")
        doc.paragraphs[1].runs[1].font.size = Pt(19)
        doc.paragraphs[1].runs[1].font.name = "Sample Serif"
        doc.add_heading("步骤", 3)
        doc.add_paragraph("点击这里")
        doc.add_picture(image_fixture())
        tr = doc.add_table(2, 2).rows[1]._tr
        ET.SubElement(tr.get_or_add_trPr(), W+"tblHeader")
        doc.save("raw.docx")
        cli("links", "add", "raw.docx", "annotate.docx", 5, "这里", "https://example.org/notes")
        row, = cli("quality", "audit", "annotate.docx")
        self.assertEqual(row["direct_fonts"], {"Sample Serif": 1})
        self.assertEqual({r["issue"] for r in row["findings"]}, {
            "heading-level-jump", "check-link-text", "missing-alt-text", "check-table-header"})
        cli("quality", "normalize", "annotate.docx", "clean.docx", "--style", "Normal", "--runs")
        cli("quality", "normalize", "clean.docx", "spaced.docx", "--heading-after-pt", 6)
        self.valid("clean.docx", "spaced.docx")
        doc = Document("spaced.docx")
        r = doc.paragraphs[1].runs[1]
        self.assertTrue(r.italic)
        self.assertIsNone(r.font.size)
        self.assertIsNone(r.font.name)
        self.assertEqual(doc.paragraphs[3].paragraph_format.space_after.pt, 6)
        self.assertIsNone(doc.paragraphs[1].paragraph_format.space_after)

    def test_mask_and_repair_comment_mapping(self):
        review("comment", "draft.docx", "comment.docx", 3, "附件", "数据来自第三轮", "--author", "甲")
        review("reply", "comment.docx", "thread.docx", 0, "收到", "--author", "乙")
        modern("thread.docx", "mapped.docx")
        opts = ("--pattern", "来自第[二三]轮")
        row, = cli("quality", "mask", "mapped.docx", "masked.docx", "--comments", *opts)
        self.assertEqual(row["masked"], {DOC: 1, "word/comments.xml": 1})
        self.assertIn("数据█████", plain(tree("masked.docx")))
        self.assertIn("数据█████", plain(tree("masked.docx", "word/comments.xml")))
        changes = {DOC: tree("masked.docx")}
        first = next(changes[DOC].iter(W+"t"))
        first.text = " "+first.text
        pairs = [("word/commentsIds.xml", CID), ("word/commentsExtensible.xml", CEX)]
        for path, ns in pairs:
            changes[path] = tree("masked.docx", path)
            changes[path][0].set(ns+"durableId", "F0000001")
        edit("masked.docx", "broken.docx", **changes)
        row, = cli("quality", "repair", "broken.docx", "fixed.docx")
        self.assertEqual(row, {"spaces": 1, "comment_ids": 1})
        self.valid("fixed.docx")
        self.assertEqual(next(tree("fixed.docx").iter(W+"t")).get("{http://www.w3.org/XML/1998/namespace}space"),
                         "preserve")
        ids = [[n.get(ns+"durableId") for n in tree("fixed.docx", path)] for path, ns in pairs]
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(len(set(ids[0])), 2)
        for path, ns in pairs:
            changes[path][0].set(ns+"durableId", changes[path][1].get(ns+"durableId"))
        edit("masked.docx", "ambiguous.docx", **changes)
        cli("quality", "repair", "ambiguous.docx", "bad.docx", fail=True)

    def test_navigation_and_header_reference(self):
        native("bookmark", "draft.docx", "b.docx", 2, "第二轮", "Cycle")
        native("reference", "b.docx", "jump.docx", 3, "附件", "Cycle", "--link")
        link = next(tree("jump.docx").iter(W+"hyperlink"))
        self.assertEqual((plain(link), link.get(W+"anchor")), ("附件", "Cycle"))
        sec("story", "jump.docx", "head.docx", 1, "header", "--text", "TARGET")
        header = "word/header1.xml"
        native("reference", "head.docx", "ref.docx", 1, "TARGET", "Cycle", "--part", header)
        self.assertIn("REF Cycle", next(tree("ref.docx", header).iter(W+"fldSimple")).get(W+"instr"))
        cli("contents", "snapshot", "ref.docx", "fixed.docx", "--bookmark", "Cycle")
        fixed = tree("fixed.docx", header)
        self.assertEqual(plain(fixed), "第二轮")
        self.assertIsNone(next(fixed.iter(W+"fldSimple", W+"instrText"), None))
        self.assertEqual(plain(tree("ref.docx")), plain(tree("fixed.docx")))
        native("reference", "b.docx", "empty.docx", 3, "附件", "Cycle", "--page")
        cli("contents", "snapshot", "empty.docx", "bad.docx", fail=True)
        row, = cli("contents", "links", "draft.docx", "index.docx", 1, "--back", "返回")
        self.assertEqual(row, {"links": 1, "backlinks": 1})
        root = tree("index.docx")
        starts = {b.get(W+"name") for b in root.iter(W+"bookmarkStart")}
        self.assertEqual({h.get(W+"anchor") for h in root.iter(W+"hyperlink")}, starts)
        self.assertEqual([plain(h) for h in root.iter(W+"hyperlink")], ["运行记录", "返回"])
        self.valid("jump.docx", "ref.docx", "fixed.docx", "index.docx")
        def detach(root):
            node = next(root.iter(W+"headerReference"))
            node.getparent().remove(node)
        change("head.docx", "orphan.docx", detach)
        native("reference", "orphan.docx", "bad.docx", 1, "TARGET", "Cycle", "--part", header, fail=True)
        review("replace", "orphan.docx", "bad.docx", 1, "TARGET", "ok", "--part", header,
               "--all-linked", "--plain", fail=True)
        def unpair(root):
            node = next(root.iter(W+"bookmarkEnd"))
            node.getparent().remove(node)
        change("ref.docx", "unpaired.docx", unpair)
        cli("contents", "snapshot", "unpaired.docx", "bad.docx", fail=True)
        sec("restrict", "draft.docx", "protected.docx", "readOnly")
        native("bookmark", "protected.docx", "bad.docx", 2, "第二轮", "Cycle", fail=True)

    def test_labels_and_masking_do_not_expose_revisions_or_match_partial_words(self):
        doc = Document("draft.docx")
        doc.paragraphs[0].add_run("hidden").font.hidden = True
        doc.add_paragraph("Alice")
        p = doc.add_paragraph("Ali")
        deleted = ET.SubElement(p._p, W+"del", {W+"id": "4", W+"author": "A"})
        ET.SubElement(ET.SubElement(deleted, W+"r"), W+"delText").text = "x"
        p.add_run("ce")
        doc.save("names.docx")
        cli("quality", "mask", "names.docx", "bad.docx", "--pattern", "Alice", fail=True)
        cli("contents", "links", "names.docx", "bad.docx", 1, fail=True)
        native("bookmark", "draft.docx", "label.docx", 2, "第二轮", "Cycle")
        def revised(root):
            next(root.iter(W+"bookmarkEnd")).addprevious(deepcopy(deleted))
        change("label.docx", "changed.docx", revised)
        native("reference", "changed.docx", "bad.docx", 3, "附件", "Cycle", fail=True)
        def hide(root):
            r = next(root.iter(W+"bookmarkStart")).getnext()
            ET.SubElement(r.find(W+"rPr"), W+"vanish")
        change("label.docx", "hidden.docx", hide)
        native("reference", "hidden.docx", "bad.docx", 3, "附件", "Cycle", "--plain", fail=True)
        doc = Document("draft.docx")
        doc.add_paragraph("PreAlicePost")
        doc.save("whole.docx")
        native("bookmark", "whole.docx", "word.docx", 4, "Alice", "Name")
        for pat in (r"\bAlice\b", "^Alice$", "(?<!Pre)Alice(?!Post)"):
            cli("quality", "mask", "word.docx", "bad.docx", "--pattern", pat, fail=True)

    def test_append_numbering_dependencies(self):
        from docx.enum.style import WD_STYLE_TYPE
        doc = defaults(Document())
        style = doc.styles.add_style("Indexed", WD_STYLE_TYPE.PARAGRAPH)
        doc.add_paragraph("清单", style)
        doc.save("base.docx")
        props = ET.SubElement(style.element, W+"pPr")
        ET.SubElement(ET.SubElement(props, W+"numPr"), W+"numId", {W+"val": "1"})
        doc.save("donor.docx")
        cli("compose", "append", "base.docx", "donor.docx", "bad.docx", fail=True)
        doc.styles.add_style("BulletFace", WD_STYLE_TYPE.CHARACTER)
        doc.save("with-style.docx")
        def style_bullet(root):
            for level in root.iter(W+"lvl"):
                props = level.find(W+"rPr")
                if props is None:
                    props = ET.SubElement(level, W+"rPr")
                props.insert(0, ET.Element(W+"rStyle", {W+"val": "BulletFace"}))
        change("with-style.docx", "bullets.docx", style_bullet, "word/numbering.xml")
        cli("compose", "append", "draft.docx", "bullets.docx", "bad.docx", fail=True)

    def test_chart_source_is_outside_plotted_range(self):
        data = dict(title="采样率", categories=["001", "002"], series={"值": [6, 5]},
                    category_header="工况", source="校准记录", font="Example Sans")
        Path("chart.json").write_text(json.dumps(data), encoding="utf-8")
        native("chart", "draft.docx", "chart.docx", 2, "chart.json")
        self.valid("chart.docx")
        with ZipFile("chart.docx") as package:
            chart = package.read("word/charts/chart1.xml")
            self.assertIn(b"Example Sans", chart)
            self.assertNotIn("校准记录".encode(), chart)
            labels = ET.fromstring(chart).findall(".//{*}cat/{*}strRef/{*}strCache/{*}pt/{*}v")
            self.assertEqual([t.text for t in labels], ["001", "002"])
            with ZipFile(BytesIO(package.read("word/embeddings/data1.xlsx"))) as book:
                strings = ["".join(s.itertext()) for s in ET.fromstring(book.read("xl/sharedStrings.xml"))]
                sheet = ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
                cells = {c.get("r"): strings[int(c[0].text)] for c in sheet.iterfind(".//{*}c[@t='s']")}
                self.assertEqual((cells["A1"], cells["A5"]), ("工况", "校准记录"))
        Path("chart.json").write_text('{"title":"T","series":{"A":[1],"A":[2]},"categories":["k"]}')
        native("chart", "draft.docx", "bad.docx", 2, "chart.json", fail=True)

    def test_manual_caption_fixed_number_without_style_or_separator(self):
        for i, sep in enumerate(("—", "", "  ")):
            path = f"caption{i}.docx"
            opts = ("--label", "Fig.", "--fixed-number", 1)
            native("caption", "draft.docx", path, 1, "分布", "--bookmark", "one", "--separator", sep, *opts)
            native("caption", path, "bad.docx", 3, "变化", "--bookmark", "two", *opts, fail=True)
        d = defaults(Document())
        d.add_paragraph("圖 1  校正裝置")
        d.add_paragraph("结果")
        d.save("caption.docx")
        native("caption", "caption.docx", "bad.docx", 2, "配置", "--bookmark", "caption", "--label", "圖", fail=True)

    @unittest.skipUnless(find_spec("openpyxl"), "optional exchange group")
    def test_worksheet_to_native_table_and_csv(self):
        with xlsxwriter.Workbook("input.xlsx") as book:
            sheet = book.add_worksheet("状态")
            sheet.write_row("B2", ["信号", "幅值"])
            sheet.write_row("B3", ["甲,乙", 0])
            sheet.write("B4", "Δ")
            sheet.write_formula("C4", "=3/4", None, .75)
        m, = cli("exchange", "sheet", "input.xlsx", "data.json", "--sheet", "状态", "--range", "B2:C4")
        self.assertEqual(m, dict(rows=3, columns=2, uses_cached_values=True))
        native("table", "draft.docx", "table.docx", 2, 3, 2, "--data", "data.json")
        self.valid("table.docx")
        cli("exchange", "csv", "table.docx", "cells.csv", "--table", 1)
        with open("cells.csv", encoding="utf-8-sig", newline="") as f:
            self.assertEqual(list(csv.reader(f)), [["信号", "幅值"], ["甲,乙", "0"], ["Δ", "0.75"]])
        cli("exchange", "csv", "table.docx", "missing.csv", "--table", 2, fail=True)
        self.assertFalse(Path("missing.csv").exists())

    def test_text_and_visual_comparison(self):
        review("replace", "draft.docx", "words.docx", 2, "第二轮", "复测", "--plain")
        row, = cli("exchange", "compare", "draft.docx", "words.docx", "changed", "--text-only")
        self.assertTrue(row["text_changed"])
        self.assertIn("+数据来自复测", Path("changed/text.diff").read_text(encoding="utf-8"))
        if os.environ.get("OFFICE_RENDER") == "1" and find_spec("PIL"):
            review("format", "draft.docx", "format.docx", 2, "第二轮", "--color", "EB0011")
            row, = cli("exchange", "compare", "draft.docx", "format.docx", "diff")
            self.assertFalse(row["text_changed"])
            self.assertEqual([p["status"] for p in row["pages"]], ["changed"])
            self.assertTrue(Path("diff/difference-1.png").is_file())

    def test_width_follows_logical_columns(self):
        doc = defaults(Document())
        table = doc.add_table(4, 4)
        table.cell(0, 0).merge(table.cell(0, 1)).text = "组别"
        table.cell(1, 3).merge(table.cell(2, 3)).text = "记录"
        doc.save("wide.docx")
        native("layout", "wide.docx", "narrow.docx", 1, "--width-mm", 110)
        self.valid("narrow.docx")
        root = tree("narrow.docx")
        widths = [int(c.get(W+"w")) for c in root.iter(W+"gridCol")]
        self.assertEqual(sum(widths), round(110*14400/254))
        self.assertEqual(int(next(root.iter(W+"tcW")).get(W+"w")), sum(widths[:2]))
        self.assertEqual(len(list(root.iter(W+"vMerge"))), 2)
        self.assertEqual(plain(root), "组别记录")
        change("wide.docx", "invalid.docx", lambda r: next(r.iter(W+"gridSpan")).set(W+"val", "4"))
        native("layout", "invalid.docx", "bad.docx", 1, "--width-mm", 110, fail=True)
