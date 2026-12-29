"""Equivalent edit requests on different document structures. All inputs are synthetic."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement
from lxml import etree as ET

from test_docx import W, change, defaults, review, tree
from review import amend, describe


class Variants(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        self.src = self.folder/"draft.docx"

    def test_equivalent_on_off_spellings_in_an_independent_save(self):
        doc = defaults(Document())
        r = doc.add_paragraph().add_run("测量值")
        r.italic = True
        doc.save(self.src)
        flags = ("--original", self.src, "--paragraph", 1, "--match", "测量值")
        out = self.folder/"new.docx"
        for value in (None, "true", "on", "1", "0", "false", "off", "unknown"):
            with self.subTest(value=value):
                r.bold = True
                prop = r._r.rPr.find(W+"b")
                if value is not None:
                    prop.set(W+"val", value)
                doc.save(out)
                review("inspect", out, *flags, "--bold" if value in (None, "true", "on", "1") else "--no-bold",
                       fail=value == "unknown")

    def test_control_boundaries_and_run_splits(self):
        for shape in ("tab", "br", "cr", "lastRenderedPageBreak", "text"):
            for split in range(5):
                with self.subTest(shape=shape, split=split):
                    doc = defaults(Document())
                    doc.add_heading("环境记录", level=1)
                    p = doc.add_table(1, 1).cell(0, 0).paragraphs[0]
                    r = p.add_run("浓度")
                    r.italic = True
                    if shape != "text":
                        r._r.append(OxmlElement("w:"+shape))
                    value = "0.91"
                    if split:
                        r.add_text(value[:split])
                    if split < len(value):
                        r = p.add_run(value[split:])
                        r.italic = True
                    r.add_break()
                    r.add_text("mg/L")
                    before = p.text
                    markers = lambda: [ET.tostring(n, method="c14n", exclusive=True) for n in
                                      p._p.iter(W+"br", W+"tab", W+"cr", W+"lastRenderedPageBreak")]
                    old = markers()
                    amend(doc._element, SimpleNamespace(action="replace", paragraph=2, old=value,
                                                       new="0.975", author=None))
                    self.assertEqual(p.text, before.replace(value, "0.975"))
                    self.assertEqual(markers(), old)
                    self.assertTrue(all(run.italic for run in p.runs))

    def test_keep_script_in_clean_and_tracked_corrections(self):
        doc = defaults(Document())
        p = doc.add_paragraph("气体为 ")
        p.add_run("SO")
        p.add_run("2").font.subscript = True
        p.add_run("。")
        doc.save(self.src)
        draft = self.src.read_bytes()
        for new in ("CO2", "NO2", "ZnO2"):
            for mode in ("plain", "author"):
                out = self.folder/(mode+new+".docx")
                flags = ["--plain"] if mode == "plain" else ["--author", "复核"]
                review("replace", self.src, out, 1, "SO2", new, *flags, "--verify")
                row, = review("inspect", out, "--paragraph", 1, "--original", self.src,
                              "--expect-text", "气体为 "+new+"。")
                shown = [(piece["text"], piece.get("format", {}).get("vertAlign", {}).get("val"))
                         for piece in row["pieces"] if piece.get("change") != "del"]
                self.assertEqual([s for s, align in shown if align == "subscript"], ["2"])
                if mode == "author":
                    review("check", out, "--original", self.src, "--author", "复核")
                    rejected = self.folder/("reject-"+new+".docx")
                    review("reject", out, rejected, "--author", "复核")
                    self.assertEqual(Document(rejected).paragraphs[0].text, "气体为 SO2。")
                    self.assertTrue(Document(rejected).paragraphs[0].runs[-2].font.subscript)
        self.assertEqual(self.src.read_bytes(), draft)

    def test_local_readback_detects_loss_and_wrong_range(self):
        doc = defaults(Document())
        doc.add_paragraph("环境")
        p = doc.add_paragraph()
        p._p.append(ET.Element(W+"bookmarkStart", {W+"name": "site", W+"id": "3"}))
        p.add_run("海拔").italic = True
        p.add_run("112 m").bold = False
        p._p.append(ET.Element(W+"bookmarkEnd", {W+"id": "3"}))
        doc.add_paragraph("取样")
        doc.save(self.src)
        out = self.folder/"out.docx"
        review("format", self.src, out, 2, "112", "--bold", "--verify")
        flags = ("--original", self.src, "--paragraph", 2, "--match", "112", "--bold")
        review("inspect", out, *flags)
        leak = self.folder/"leak.docx"
        review("format", self.src, leak, 2, "112 m", "--bold")
        review("inspect", leak, *flags, fail=True)
        wrong = self.folder/"wrong.docx"
        review("format", self.src, wrong, 2, "112", "--no-bold")
        review("inspect", wrong, *flags, fail=True)
        def lost(root):
            p = list(root.iter(W+"p"))[1]
            p.remove(p.find(W+"bookmarkStart"))
        bad = self.folder/"missing.docx"
        change(out, bad, lost)
        self.assertIn("anchor", review("inspect", bad, *flags, fail=True))
        review("paragraph", out, self.folder/"indent.docx", 2, "--left-pt", "8", "--verify")
        review("insert", out, self.folder/"more.docx", 2, "112", "0", "--plain", "--verify")

    def test_bad_save_never_delivers_a_partial_edit(self):
        import review as tool
        doc = defaults(Document())
        p = doc.add_paragraph("实验")
        p.add_run("温度").italic = True
        doc.add_paragraph("湿度")
        doc.save(self.src)
        stamp = self.src.read_bytes()
        dest = self.folder/"output.docx"
        def leak(root, args):
            next(root.iter(W+"p")).find(W+"r").find(W+"t").text = "泄漏"
        for action in ("lost-format", "lost-text", "lost-tracking", "lost-indent"):
            if action == "lost-indent":
                def change_paragraph(package, root, args):
                    from formatting import paragraphs
                    changed = paragraphs(package, root, args)
                    next(root.iter(W+"ind")).set(W+"right", "145")
                    return changed
                fn = patch.object(tool, "paragraphs", change_paragraph)
                argv = ["paragraph", str(self.src), str(dest), "1", "--left-pt", "8"]
            elif action == "lost-tracking":
                def silently_plain(root, args):
                    copy = deepcopy(args)
                    copy.author = None
                    amend(root, copy)
                fn = patch.object(tool, "amend", silently_plain)
                argv = ["replace", str(self.src), str(dest), "1", "温度", "温差", "--author", "编辑"]
            else:
                fn = patch.object(tool, "amend", leak if action == "lost-text" else lambda root, args: None)
                argv = ["format", str(self.src), str(dest), "1", "温度", "--bold"]
            with self.subTest(action=action), fn, patch("sys.argv", ["review.py", *argv]):
                with self.assertRaisesRegex(ValueError, "format|text differs|revision|property"):
                    tool.main()
                self.assertFalse(dest.exists())
                self.assertEqual(stamp, self.src.read_bytes())

    def test_tracked_undo_and_space_are_checked_in_the_saved_file(self):
        import review as tool
        doc = defaults(Document())
        p = doc.add_paragraph("厚度 ")
        p.add_run("0.").italic = True
        p.add_run("25 mm")
        doc.save(self.src)
        dest = self.folder/"wrong.docx"
        argv = ["review.py", "replace", str(self.src), str(dest), "1", "0.25", "0.275", "--author", "乙"]
        for issue in ("offset", "format", "space", "identity"):
            def wrong(root, args):
                amend(root, args)
                p = next(root.iter(W+"p"))
                rev = p.find(W+"del")
                if issue == "offset":
                    p.insert(0, rev)
                elif issue == "format":
                    rev[0].remove(rev[0].find(W+"rPr"))
                elif issue == "space":
                    p[0].find(W+"t").attrib.pop(tool.SPACE)
                else:
                    p.set(tool.W14+"paraId", "00008888")
            with self.subTest(issue=issue), patch.object(tool, "amend", wrong), patch("sys.argv", argv):
                with self.assertRaisesRegex(ValueError, "reversing|anchor|identity"):
                    tool.main()
                self.assertFalse(dest.exists())

    def test_readback_after_appending_at_bookmark_end(self):
        doc = defaults(Document())
        p = doc.add_paragraph("A")
        p._p.append(ET.Element(W+"bookmarkStart", {W+"name": "city", W+"id": "3"}))
        p.add_run("都")
        p._p.append(ET.Element(W+"bookmarkEnd", {W+"id": "3"}))
        p.add_run("B")
        doc.save(self.src)
        out = self.folder/"out.docx"
        review("replace", self.src, out, 1, "都", "都会", "--plain")
        review("inspect", out, "--original", self.src, "--paragraph", 1, "--expect-text", "A都会B")

    def test_no_crossing_anchor_break_or_drawing(self):
        for tag in ("bookmarkStart", "commentRangeEnd", "proofErr", "lastRenderedPageBreak", "drawing", "tab", "br"):
            with self.subTest(tag=tag):
                doc = Document()
                p = doc.add_paragraph()
                r = p.add_run("先")
                if tag in ("bookmarkStart", "commentRangeEnd", "proofErr"):
                    p._p.append(OxmlElement("w:"+tag))
                    p.add_run("后")
                else:
                    r._r.append(OxmlElement("w:"+tag))
                    r.add_text("后")
                value = "先"+{"tab": "\t", "br": "\n"}.get(tag, "")+"后"
                with self.assertRaises(ValueError):
                    amend(doc._element, SimpleNamespace(action="replace", paragraph=1, old=value,
                                                       new="顺序", author=None))
