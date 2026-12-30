"""End-to-end local edits on independent, adjacent and overlapping selections."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from docx import Document
from lxml import etree as ET

from test_docx import DOC, W, change, defaults, review, tree
import review as editor


class LocalEdits(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        self.src, self.out = self.folder/"draft.docx", self.folder/"after.docx"
        doc = defaults(Document())
        doc.add_paragraph("说明")
        p = doc.add_paragraph("A 与 B ")
        p._p.append(ET.Element(W+"bookmarkStart", {W+"name": "unit", W+"id": "1"}))
        p.add_run("15").bold = True
        p.add_run("mm").italic = True
        p._p.append(ET.Element(W+"bookmarkEnd", {W+"id": "1"}))
        doc.add_paragraph("气压 98 kPa")
        doc.add_paragraph("aaa")
        doc.add_table(1, 1).cell(0, 0).text = "表格内"
        doc.add_paragraph("结尾")
        doc.save(self.src)
        self.stamp = self.src.read_bytes()
        self.edits = ("--replace", 2, "B", "A", "--replace", 3, "98", "103", "--replace", 2, "15mm", "120mm",
                      "--replace", 2, "A", "B 组", "--replace", 5, "内", "")

    def tearDown(self):
        self.assertEqual(self.src.read_bytes(), self.stamp)

    def check_result(self, dest):
        doc = Document(dest)
        self.assertEqual([p.text for p in doc.paragraphs], ["说明", "B 组 与 A 120mm", "气压 103 kPa", "aaa", "结尾"])
        self.assertEqual(doc.tables[0].cell(0, 0).text, "表格")
        runs = doc.paragraphs[1].runs
        self.assertEqual("".join(r.text for r in runs if r.bold), "120")
        self.assertEqual("".join(r.text for r in runs if r.italic), "mm")
        marks = [n for n in tree(dest).iter(W+"bookmarkStart", W+"bookmarkEnd")]
        self.assertEqual([n.get(W+"id") for n in marks], ["1", "1"])

    def test_save_once_original_positions_preserve_format_and_other_parts(self):
        row, = review("batch", self.src, self.out, "--plain", *self.edits)
        self.assertEqual(row, {"part": DOC, "count": 5, "checked": [2, 3, 5]})
        self.check_result(self.out)
        with ZipFile(self.src) as a, ZipFile(self.out) as b:
            self.assertEqual(a.namelist(), b.namelist())
            self.assertEqual([p for p in a.namelist() if a.read(p) != b.read(p)], [DOC])
        first = self.out.read_bytes()
        review("batch", self.src, self.out, "--plain", *self.edits, fail=True)
        self.assertEqual(self.out.read_bytes(), first)

    def test_reversible_changes_and_final_view_search(self):
        review("batch", self.src, self.out, "--author", "编辑", *self.edits)
        review("check", self.out, "--original", self.src, "--author", "编辑")
        ids = [r.get(W+"id") for r in tree(self.out).iter(W+"del", W+"ins")]
        self.assertEqual(len(set(ids)), 9)
        self.assertEqual(review("inspect", self.out, "--find", "15mm"), [])
        hit, = review("inspect", self.out, "--find", "120mm")
        self.assertEqual((hit["part"], hit["paragraph"], hit["matches"]), (DOC, 2, 1))
        self.assertIn("120mm", hit["context"])
        accepted, rejected = self.folder/"accepted.docx", self.folder/"rejected.docx"
        review("accept", self.out, accepted)
        self.check_result(accepted)
        review("reject", self.out, rejected)
        self.assertEqual([p.text for p in Document(rejected).paragraphs], [p.text for p in Document(self.src).paragraphs])
        self.assertEqual(Document(rejected).tables[0].cell(0, 0).text, "表格内")

    def test_find_is_not_format_verification(self):
        hit, = review("inspect", self.src, "--find", "aa")
        self.assertEqual((hit["matches"], hit["paragraph"]), (2, 4))
        hit, = review("inspect", self.src, "--find", "15mm", "--paragraph", 2)
        self.assertIn("b", hit["pieces"][1]["format"])
        self.assertEqual(review("inspect", self.src, "--find", "15mm", "--paragraph", 3), [])
        self.assertIn("--find", review("inspect", self.src, "--match", "15mm", fail=True))
        review("inspect", self.src, "--find", "", fail=True)

    def test_find_respects_formula_and_visible_object_boundaries(self):
        def boundaries(root):
            p = next(root.iter(W+"p"))
            math = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
            formula = ET.SubElement(p, math+"oMath")
            ET.SubElement(ET.SubElement(formula, math+"r"), math+"t").text = "x"
            r = ET.SubElement(p, W+"r")
            ET.SubElement(r, W+"t").text = "数值"
            ET.SubElement(r, W+"noBreakHyphen")
            ET.SubElement(r, W+"t").text = "单位"
        change(self.src, self.out, boundaries)
        for query in ("说明数值", "数值单位"):
            self.assertEqual(review("inspect", self.out, "--find", query), [])
        self.assertEqual(len(review("inspect", self.out, "--find", "数值\u2011单位")), 1)
        def second_match(root):
            p = next(root.iter(W+"p"))
            ET.SubElement(ET.SubElement(p, W+"r"), W+"t").text = "，说明数值。"
        doc = self.folder/"two.docx"
        change(self.out, doc, second_match)
        for command in ("replace", "batch"):
            target = self.folder/(command+".docx")
            options = ["--replace"] if command == "batch" else []
            review(command, doc, target, *options, 1, "说明数值", "指标", "--plain")
            self.assertTrue(Document(target).paragraphs[0].text.endswith("，指标。"))

    def test_batch_directs_text_boxes_to_single_replace(self):
        def text_box(root):
            p = next(root.iter(W+"p"))
            pict = ET.SubElement(ET.SubElement(p, W+"r"), W+"pict")
            box = ET.SubElement(ET.SubElement(pict, "{urn:schemas-microsoft-com:vml}textbox"), W+"txbxContent")
            ET.SubElement(ET.SubElement(ET.SubElement(box, W+"p"), W+"r"), W+"t").text = "标题"
        source = self.folder/"box.docx"
        change(self.src, source, text_box)
        error = review("batch", source, self.out, "--plain", "--replace", 2, "标题", "副标题",
                       "--replace", 3, "A", "T", fail=True)
        self.assertIn("single replace", error)
        self.assertFalse(self.out.exists())
        review("replace", source, self.out, 2, "标题", "副标题", "--plain")

    def test_fail_whole_plan_on_ambiguous_invalid_missing_or_overlapping_selection(self):
        for extra in [(4, "aa", "x"), (7, "x", "y"), (3, "98", "99"), (2, "mm", "cm"), (0, "A", "b"),
                      (3, "103", "y"), (1, "说明", "说明"), (1, "说明", "a\nb"), (2, " 与 ", "A\tB")]:
            with self.subTest(extra=extra):
                review("batch", self.src, self.out, "--plain", *self.edits, "--replace", *extra, fail=True)
                self.assertFalse(self.out.exists())

    def test_protected_field_or_crossed_bookmark_aborts_batch(self):
        def field(root):
            paragraphs = list(root.iter(W+"p"))
            for p, kind in [(paragraphs[1], "begin"), (paragraphs[3], "end")]:
                ET.SubElement(ET.SubElement(p, W+"r"), W+"fldChar", {W+"fldCharType": kind})
        source = self.folder/"field.docx"
        change(self.src, source, field)
        for n, value in [(2, "B 15"), (3, "98")]:
            review("batch", source, self.out, "--plain", "--replace", 1, "说明", "摘要",
                   "--replace", n, value, "xxx", fail=True)
            self.assertFalse(self.out.exists())

    def test_readback_detects_bad_targets_and_unselected_neighbors(self):
        argv = ["review.py", "batch", str(self.src), str(self.out), "--plain", *map(str, self.edits)]
        write = editor.save_package
        for which in ("format", "text", "neighbor", "bookmark"):
            def defective(package, output, changes, **kwargs):
                ps = list(changes[DOC].iter(W+"p"))
                if which == "format":
                    next(ps[1].iter(W+"b")).set(W+"val", "0")
                elif which == "bookmark":
                    ps[1].remove(ps[1].find(W+"bookmarkStart"))
                else:
                    next(ps[2 if which == "text" else 3].iter(W+"t")).text = "意外修改"
                write(package, output, changes, **kwargs)
            with self.subTest(which=which), patch("sys.argv", argv), patch.object(editor, "save_package", defective):
                with self.assertRaisesRegex(ValueError, "format|anchor|text differs|neighbor"):
                    editor.main()
                self.assertFalse(self.out.exists())

    def test_readback_detects_malformed_or_duplicated_new_revisions(self):
        argv = ["review.py", "batch", str(self.src), str(self.out), "--author", "编辑",
                "--replace", "2", "A", "甲", "--replace", "3", "98", "99"]
        write = editor.save_package
        for error in ("missing", "duplicate", "wrong-tag"):
            def defective(package, output, changes, **kwargs):
                first, second = changes[DOC].iter(W+"del")
                if error == "missing":
                    second.attrib.pop(W+"id")
                elif error == "duplicate":
                    second.set(W+"id", first.get(W+"id"))
                else:
                    next(second.iter(W+"delText")).tag = W+"t"
                write(package, output, changes, **kwargs)
            with self.subTest(error=error), patch("sys.argv", argv), patch.object(editor, "save_package", defective):
                with self.assertRaisesRegex(ValueError, "revision"):
                    editor.main()
                self.assertFalse(self.out.exists())
