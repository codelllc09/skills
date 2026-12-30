"""Small review jobs. No external documents, author accounts or page rendering."""
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy
import os
import unittest

from docx import Document
from lxml import etree as ET

from test_docx import W, change, defaults, native, review, tree
from validate_docx import Schemas, audit


class ReviewMethods(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schemas = Schemas(Path(os.environ["OFFICE_SCHEMAS"])) if os.environ.get("OFFICE_SCHEMAS") else None

    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        doc = defaults(Document())
        p = doc.add_paragraph("重复", style="List Bullet")
        p.add_run("的")
        p.add_run("步骤").italic = True
        doc.add_paragraph("")
        doc.add_paragraph("反馈")
        self.src = self.folder/"input.docx"
        doc.save(self.src)
        self.raw = self.src.read_bytes()

    def tearDown(self):
        self.assertEqual(self.src.read_bytes(), self.raw)

    def valid(self, *files):
        for file in files:
            self.assertEqual(audit(file, self.schemas)[0], [])

    def test_delete_paragraph_followed_by_empty_spacer(self):
        red = self.folder/"red.docx"
        review("delete-paragraph", self.src, red, 1, "--expect", "重复的步骤", "--author", "校对")
        review("check", red, "--original", self.src, "--author", "校对")
        self.valid(red)
        for op in ("accept", "reject"):
            out = self.folder/(op+".docx")
            review(op, red, out)
            items = Document(out).paragraphs
            self.assertEqual([p.text for p in items], (["重复的步骤"] if op == "reject" else [])+["", "反馈"])
            self.assertEqual(items[0].style.name, "List Bullet" if op == "reject" else "Normal")
            if op == "reject":
                self.assertTrue(items[0].runs[2].italic)
            self.valid(out)
        review("delete-paragraph", self.src, self.folder/"last.docx", 3, "--expect", "反馈",
               "--author", "校对", fail=True)

    def test_move_and_existing_insertion(self):
        def move(root):
            first, _, last = root.findall(W+"body/"+W+"p")
            for p, tag, i in [(first, "moveFrom", 23), (last, "moveTo", 42)]:
                node = ET.SubElement(p, W+tag, {W+"author": "乙", W+"id": str(i)})
                ET.SubElement(ET.SubElement(node, W+"r"), W+"t").text = "。"
        src = self.folder/"moved.docx"
        change(self.src, src, move)
        for op in ("accept", "reject"):
            dest = self.folder/(op+".docx")
            review(op, src, dest)
            self.valid(dest)
            a, _, b = Document(dest).paragraphs
            self.assertEqual(a.text.endswith("。"), op == "reject")
            self.assertEqual(b.text.endswith("。"), op == "accept")
        red = self.folder/"red.docx"
        review("insert", self.src, red, 3, "反馈", "已到", "--author", "甲")
        revised = self.folder/"updated.docx"
        rid = next(tree(red).iter(W+"ins")).get(W+"id")
        review("revise-insertion", red, revised, rid, "已发", "--expect", "已到", "--author", "乙")
        self.valid(revised)
        for op, tail in [("accept", "已发"), ("reject", "已到")]:
            out = self.folder/(tail+".docx")
            review(op, revised, out, "--author", "乙")
            self.assertEqual(Document(out).paragraphs[2].text, "反馈"+tail)

    def test_join_only_matching_runs_and_patch_thread(self):
        joined = self.folder/"joined.docx"
        review("merge-runs", self.src, joined)
        self.assertEqual([r.text for r in Document(joined).paragraphs[0].runs], ["重复的", "步骤"])
        a, b, c, d = (self.folder/(s+".docx") for s in "abcd")
        review("comment", joined, a, 1, "步骤", "清点", "--author", "编辑")
        review("reply", a, b, 0, "好", "--author", "作者")
        review("edit-comment", b, c, 0, "核实", "--expect", "清点")
        review("edit-comment", c, d, 0, "数量", "--expect", "核实", "--append")
        records = [r for r in review("inspect", d) if "comment" in r]
        self.assertEqual([(r["text"], r.get("parent")) for r in records], [("核实数量", None), ("好", "0")])
        self.assertEqual(ET.tostring(tree(d)), ET.tostring(tree(b)))
        self.valid(d)
        review("edit-comment", b, self.folder/"bad.docx", 0, "错", "--expect", "已改", fail=True)

    def test_required_empty_or_repeated_footnotes(self):
        review("check", self.src, "--require-footnotes", fail=True)
        good = self.folder/"note.docx"
        native("note", self.src, good, 3, "反馈", "附录一")
        review("check", good, "--require-footnotes")
        def empty(root):
            for t in root.iter(W+"t"):
                t.text = ""
        def twice(root):
            run = next(root.iter(W+"footnoteReference")).getparent()
            run.addnext(deepcopy(run))
        bad = self.folder/"empty.docx"
        change(good, bad, empty, "word/footnotes.xml")
        review("check", bad, "--require-footnotes", fail=True)
        repeated = self.folder/"repeated.docx"
        change(good, repeated, twice)
        review("check", repeated, "--require-footnotes", fail=True)
        def deleted(root):
            run = next(root.iter(W+"footnoteReference")).getparent()
            node = ET.Element(W+"del", {W+"author": "校对", W+"id": "12"})
            run.addprevious(node)
            node.append(run)
        removed = self.folder/"deleted.docx"
        change(good, removed, deleted)
        review("check", removed, "--require-footnotes", fail=True)

    def test_unpaired_moves_and_existing_revisions(self):
        from revisions import resolve
        root = tree(self.src)
        first, mid, last = root.findall(W+"body/"+W+"p")
        def mark(p, kind, key, rid, value):
            ET.SubElement(p, W+kind+"RangeStart", {W+"id": str(rid), W+"name": key})
            rev = ET.SubElement(p, W+kind, {W+"id": str(rid+1), W+"author": "甲"})
            ET.SubElement(ET.SubElement(rev, W+"r"), W+"t").text = value
            ET.SubElement(p, W+kind+"RangeEnd", {W+"id": str(rid)})
        mark(first, "moveFrom", "A", 10, "校准")
        mark(last, "moveTo", "A", 12, "校准")
        self.assertEqual(resolve(deepcopy(root), "ins", "甲"), 2)
        mark(mid, "moveFrom", "B", 14, "保留")
        with self.assertRaisesRegex(ValueError, "destination"):
            resolve(root, "ins", "甲")
        def old_format(root):
            pr = next(root.iter(W+"pPr"))
            ET.SubElement(ET.SubElement(pr, W+"rPr"), W+"rPrChange", {W+"id": "3", W+"author": "乙"})
        old = self.folder/"old.docx"
        change(self.src, old, old_format)
        review("delete-paragraph", old, self.folder/"bad.docx", 1, "--expect", "重复的步骤",
               "--author", "甲", fail=True)
        def same_words(root):
            first, mid, last = root.findall(W+"body/"+W+"p")
            ins = ET.SubElement(mid, W+"ins", {W+"author": "甲", W+"id": "7"})
            ET.SubElement(ET.SubElement(ins, W+"r"), W+"t").text = "反馈"
        def moved(root):
            first, mid, last = root.findall(W+"body/"+W+"p")
            mid[0], last[0] = deepcopy(last[0]), deepcopy(mid[0])
        a, b = self.folder/"a.docx", self.folder/"b.docx"
        change(self.src, a, same_words)
        change(a, b, moved)
        review("check", b, "--original", a, fail=True)
