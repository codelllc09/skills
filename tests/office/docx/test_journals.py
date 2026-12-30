"""Small independent tasks from journal instructions. See README for sources and limits."""
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from docx import Document
from docx.shared import Mm
from lxml import etree as ET

from test_docx import DOC, M, W, change, cli, defaults, eq, image_fixture, native, plain, review, rule_runs, sec, tree
from format_checks import fields
from review import text
from validate_docx import Schemas, audit


DATA = [["Mode", "Time (s)"], ["A", "1.20"], ["B", "1.05"]]


def bib(*args):
    return cli("citations", *args)


def blind(*args):
    return cli("blind", *args)


def monochrome(test, table):
    """Check direct colors on text and rules. Do not accept unresolved theme overrides."""
    for node in table.iter():
        values = [node.get(W+k) for k in ("color", "fill")]
        if node.tag == W+"color":
            values.append(node.get(W+"val"))
        if node.tag == W+"highlight":
            test.assertIn(node.get(W+"val"), ("none", "black", "white"))
        test.assertTrue(all(v is None or v.upper() in ("AUTO", "000000", "FFFFFF") for v in values))
        test.assertFalse(any(W+k in node.attrib for k in ("themeColor", "themeFill", "themeTint", "themeShade")))


class JournalTests(unittest.TestCase):
    """Use only the public CLI to edit. Each check must also reject a plausible wrong answer."""

    @classmethod
    def setUpClass(cls):
        cls.schemas = Schemas(Path(os.environ["OFFICE_SCHEMAS"])) if os.environ.get("OFFICE_SCHEMAS") else None

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.data = self.folder/"data.json"
        self.data.write_text(json.dumps(DATA), encoding="utf-8")
        self.original = self.folder/"input.docx"
        doc = defaults(Document())
        doc.add_paragraph("See FIRST.")
        doc.add_paragraph("Compare SECOND.")
        doc.add_paragraph("End of results.")
        self.source = doc
        self.current = self.original
        self.step = 0

    def edit(self, action, *args, tool=native):
        if not self.step:
            self.source.save(self.original)
            self.baseline = self.original.read_bytes()
        self.step += 1
        dest = self.folder/f"{self.step}.docx"
        tool(action, self.current, dest, *args)
        self.current = dest

    def insert(self, paragraph=1, *options):
        self.edit("table", paragraph, 3, 2, "--data", self.data, *options)

    def check(self, verify, damage, part=DOC):
        self.assertEqual(self.original.read_bytes(), self.baseline)
        self.assertFalse(audit(self.current, self.schemas)[0])
        verify(tree(self.current, part))
        # The wrong answer must still be a well-formed, readable Word file.
        wrong = self.folder/f"counterexample-{damage.__name__}.docx"
        change(self.current, wrong, damage, part)
        self.assertFalse(audit(wrong, self.schemas)[0])
        with self.assertRaises(AssertionError, msg="a broken specimen passed the check"):
            verify(tree(wrong, part))

    def render(self):
        office = shutil.which("libreoffice") or shutil.which("soffice")
        subprocess.run([office, "-env:UserInstallation="+(self.folder/"profile").as_uri(),
                        "--headless", "--convert-to", "pdf", self.current], cwd=self.folder,
                       check=True, capture_output=True, timeout=60)
        pdf = self.current.with_suffix(".pdf")
        data = subprocess.check_output(["pdftotext", "-layout", pdf, "-"], encoding="utf-8", timeout=15)
        return ["".join(p.split()) for p in data.split("\f") if p.strip()]

    def test_j01_roman_caption(self):
        self.insert()
        self.edit("caption", 1, "RUN TIMES", "--above-table", "--bookmark", "times", "--label", "TABLE",
                  "--number", "upperRoman", "--title-below", "--align", "center")

        def verify(root):
            p = root.find(W+"body/"+W+"tbl").getprevious()
            self.assertEqual((p.tag, text(p)), (W+"p", "TABLE I\nRUN TIMES"))
            self.assertEqual(p.find(W+"pPr/"+W+"jc").get(W+"val"), "center")
            self.assertEqual(p.find(W+"fldSimple").get(W+"instr").strip(), r"SEQ TABLE \* ROMAN")

        self.check(verify, lambda root: next(root.iter(W+"fldSimple")).set(W+"instr", r"SEQ TABLE \* ARABIC"))
        if os.environ.get("OFFICE_RENDER") == "1":
            self.assertIn("TABLEIRUNTIMES", self.render()[0])

    def test_j02_numbers_in_citation_order(self):
        self.insert(2)
        self.insert(1)
        for i, title in enumerate(("First run", "Repeat run"), 1):
            self.edit("caption", i, title, "--above-table", "--bookmark", f"t{i}", "--label", "Table",
                      "--fixed-number", i)
        self.edit("reference", 1, "FIRST", "t1", "--plain")
        self.edit("reference", 9, "SECOND", "t2", "--plain")

        def verify(root):
            self.assertFalse(list(root.iter(W+"fldSimple", W+"fldChar", W+"instrText")))
            self.assertEqual([plain(p) for p in root.findall(W+"body/"+W+"p")],
                             ["See Table 1.", "Table 1  First run", "Compare Table 2.", "Table 2  Repeat run",
                              "End of results."])

        def swap_reference(root):
            next(t for t in root.iter(W+"t") if t.text == "Table 1").text = "Table 2"

        self.check(verify, swap_reference)

    def test_j03_superscript_note_below_table(self):
        self.insert()
        self.edit("table-note", 1, "Median of three runs.", "--cell", 2, 2, "--expect", "1.20", "--mark", "a")
        self.edit("table-note", 1, "Single run.", "--cell", 3, 2, "--expect", "1.05", "--mark", "b")

        def verify(root):
            table = root.find(W+"body/"+W+"tbl")
            note = table.getnext()
            for i, (mark, message) in enumerate((("a", "Median of three runs."), ("b", "Single run.")), 1):
                cell = table.findall(W+"tr")[i].findall(W+"tc")[1]
                self.assertEqual((plain(cell), note.tag, plain(note)), (DATA[i][1]+mark, W+"p", mark+" "+message))
                for part in (cell, note):
                    self.assertEqual([(text(node.getparent().getparent()), node.get(W+"val"))
                                      for node in part.iter(W+"vertAlign")], [(mark, "superscript")])
                note = note.getnext()
            self.assertEqual(plain(note), "Compare SECOND.")
            self.assertFalse(list(root.iter(W+"footnoteReference", W+"endnoteReference")))

        self.check(verify, lambda root: next(root.iter(W+"vertAlign")).set(W+"val", "baseline"))

    def test_j04_editable_black_and_white_data(self):
        self.insert()
        self.edit("caption", 1, "Run time by mode", "--above-table", "--label", "Table", "--bookmark", "times")

        def verify(root):
            table = root.find(W+"body/"+W+"tbl")
            self.assertEqual(plain(table.getprevious()), "Table 1  Run time by mode")
            self.assertEqual([[plain(c) for c in r.findall(W+"tc")] for r in table.findall(W+"tr")], DATA)
            self.assertFalse(list(table.iter(*(W+k for k in ("drawing", "pict", "b", "i", "shd", "tl2br", "tr2bl")))))
            monochrome(self, table)

        def emphasize(root):
            run = next(root.iter(W+"tbl")).findall(W+"tr")[1].find(".//"+W+"r")
            run.insert(0, ET.Element(W+"rPr"))
            ET.SubElement(run[0], W+"b")

        self.check(verify, emphasize)

    def test_j05_no_vertical_rules_or_shading(self):
        table = self.source.add_table(rows=3, cols=2, style="Table Grid")
        for row, values in zip(table.rows, DATA):
            for cell, value in zip(row.cells, values):
                cell.text = value
        ET.SubElement(table.cell(0, 1)._tc.tcPr, W+"shd", {W+"val": "clear", W+"fill": "AAFFFF"})
        self.edit("layout", 1, "--preset", "three-line", "--clear-shading")

        def verify(root):
            table = root.find(W+"body/"+W+"tbl")
            self.assertFalse(list(table.iter(W+"shd", W+"tblStyle")))
            borders = table.find(W+"tblPr/"+W+"tblBorders")
            for edge in ("left", "right", "insideV"):
                self.assertEqual(borders.find(W+edge).get(W+"val"), "nil")
            for rules in table.iter(W+"tcBorders"):
                self.assertFalse(list(rules.iter(*(W+side for side in ("left", "right", "start", "end", "insideV")))))
            self.assertEqual([plain(c) for c in table.iter(W+"tc")], sum(DATA, []))

        self.check(verify, lambda root: next(root.iter(W+"insideV")).set(W+"val", "single"))

    def test_j06_first_mention_caption_and_legend(self):
        self.insert()
        self.edit("caption", 1, "Times.", "--above-table", "--bookmark", "tab", "--label", "Table", "--separator", ". ")
        self.edit("reference", 1, "FIRST", "tab")
        self.edit("table-note", 1, "A and B are operating modes.")

        def verify(root):
            body = root.find(W+"body")
            self.assertEqual([n.tag for n in body[:4]], [W+"p", W+"p", W+"tbl", W+"p"])
            self.assertEqual([f.get(W+"instr").strip() for f in root.iter(W+"fldSimple")],
                             [r"REF tab \h", r"SEQ Table \* ARABIC"])
            self.assertEqual([plain(body[i]) for i in (0, 1, 3, 4)],
                             ["See Table 1.", "Table 1. Times.", "A and B are operating modes.", "Compare SECOND."])

        self.check(verify, lambda root: root.find(W+"body").insert(1, ET.Element(W+"p")))

    def test_j07_single_column_figure_table(self):
        section = self.source.sections[0]
        section.page_width = Mm(210)
        section.left_margin = section.right_margin = Mm(12)
        self.edit("set", 1, "--columns", 2, "--gap-pt", 20, tool=sec)
        self.insert(1, "--width-mm", "89")

        def verify(root):
            table = root.find(W+"body/"+W+"tbl")
            width = table.find(W+"tblPr/"+W+"tblW")
            self.assertEqual((width.get(W+"type"), width.get(W+"w")), ("dxa", "5046"))
            grid = [int(n.get(W+"w")) for n in table.iter(W+"gridCol")]
            self.assertEqual(sum(grid), 5046)
            for row in table.findall(W+"tr"):
                self.assertEqual([int(n.get(W+"w")) for n in row.iter(W+"tcW")], grid)
            self.assertEqual(next(root.iter(W+"cols")).get(W+"num"), "2")
            self.assertEqual([s.tag for s in table.find(W+"tblPr/"+W+"tblBorders") if s.get(W+"val") == "single"],
                             [W+"top", W+"bottom"])
            self.assertEqual([e.tag for c in table.iter(W+"tcBorders") for e in c], [W+"bottom"]*2)

        self.check(verify, lambda root: next(root.iter(W+"gridCol")).set(W+"w", "3000"))
        if os.environ.get("OFFICE_RENDER") == "1":
            self.assertEqual(len(self.render()), 1)
            runs = rule_runs(self.current.with_suffix(".pdf"), 1, 480)
            self.assertEqual(len(runs), 3)
            for run in runs:
                self.assertAlmostEqual(max(run)*25.4/144, 89, delta=0.4)

    def test_j08_figure_caption_below_image(self):
        self.source.add_picture(image_fixture())
        self.edit("caption", 4, "Sensor placement.", "--label", "Fig.", "--separator", ". ", "--bookmark", "sensor")
        self.edit("reference", 1, "FIRST", "sensor")

        def verify(root):
            body = root.find(W+"body")
            self.assertEqual(plain(body[0]), "See Fig. 1.")
            self.assertIsNotNone(body[3].find(".//"+W+"drawing"))
            self.assertEqual(plain(body[4]), "Fig. 1. Sensor placement.")
            self.assertEqual(body[4].find(W+"fldSimple").get(W+"instr").strip(), r"SEQ Fig \* ARABIC")

        with ZipFile(self.current) as result, ZipFile(self.original) as original:
            for path in original.namelist():
                if path.startswith("word/media/"):
                    self.assertEqual(result.read(path), original.read(path))
        self.check(verify, lambda root: root.find(W+"body").insert(3, root.find(W+"body")[4]))

    @unittest.skipUnless(shutil.which("pandoc"), "optional Pandoc not available")
    def test_j09_editable_inline_ratio(self):
        self.source.paragraphs[0].text = "The ratio is RATIO."
        self.edit("inline", 1, "RATIO", "--tex", "x/y", tool=eq)

        def verify(root):
            para = root.find(W+"body/"+W+"p")
            self.assertFalse(list(para.iter(W+"drawing", W+"pict", M+"oMathPara", M+"f")))
            self.assertEqual([plain(p) for p in para.iter(W+"r")], ["The ratio is ", "."])
            math = para.findall(M+"oMath")
            self.assertEqual(len(math), 1)
            self.assertEqual("".join(t.text for t in math[0].iter(M+"t")), "x/y")

        self.check(verify, lambda root: next(root.iter(M+"oMath")).clear())

    def test_j10_continuous_lines_and_page_numbers(self):
        self.source.paragraphs[2].paragraph_format.page_break_before = True
        self.edit("set", 1, "--line-numbers", "continuous", tool=sec)
        self.edit("story", 1, "footer", "--text", "Page {PAGE}", "--align", "center", tool=sec)
        details, = sec("list", self.current)
        self.assertEqual(details["line_numbers"], "continuous")
        footer = details["stories"]["footer.default"]
        self.assertEqual(footer["fields"], ["PAGE"])
        self.assertEqual(tree(self.current, footer["part"]).find(W+"p/"+W+"pPr/"+W+"suppressLineNumbers")
                         .get(W+"val"), "1")

        def verify(root):
            line = root.find(W+"body/"+W+"sectPr/"+W+"lnNumType")
            self.assertEqual((line.get(W+"restart"), line.get(W+"countBy"), line.get(W+"start")),
                             ("continuous", "1", None))
            self.assertEqual(plain(root), plain(tree(self.original)))

        self.check(verify, lambda root: next(root.iter(W+"lnNumType")).set(W+"restart", "newPage"))
        if os.environ.get("OFFICE_RENDER") == "1":
            self.assertEqual(self.render(), ["1SeeFIRST.2CompareSECOND.Page1", "3Endofresults.Page2"])

    def test_j11_single_column_double_spacing(self):
        cols = self.source.sections[0]._sectPr.find(W+"cols")
        cols.set(W+"num", "2")
        cols.set(W+"sep", "1")
        for p in self.source.paragraphs:
            p.paragraph_format.line_spacing = 1.0
        self.edit("set", 1, "--columns", 1, tool=sec)
        self.edit("paragraph", 1, "--through", 3, "--line", 2, tool=review)
        self.assertEqual(sec("list", self.current)[0]["columns"], 1)

        def verify(root):
            cols = root.find(W+"body/"+W+"sectPr/"+W+"cols")
            self.assertEqual((cols.get(W+"num"), len(cols), cols.get(W+"sep")), ("1", 0, None))
            self.assertEqual([(s.get(W+"line"), s.get(W+"lineRule")) for s in root.iter(W+"spacing")],
                             [("480", "auto")]*3)
            self.assertEqual(plain(root), plain(tree(self.original)))

        self.check(verify, lambda root: next(root.iter(W+"spacing")).set(W+"lineRule", "exact"))

    @unittest.skipUnless(shutil.which("pandoc"), "optional Pandoc not available")
    def test_j12_equation_order_and_alignment(self):
        self.source.paragraphs[0].text = "First expression."
        self.source.paragraphs[1].text = "Second expression."
        self.source.paragraphs[2].text = "See SECOND and FIRST."
        self.edit("insert", 2, "--tex", "E=mc^2", "--bookmark", "eqB", tool=eq)
        self.edit("reference", 4, "SECOND", "eqB")
        self.edit("insert", 1, "--tex", r"v=\frac{d}{t}", "--bookmark", "eqA", tool=eq)
        self.edit("reference", 5, "FIRST", "eqA")

        def verify(root):
            ps = root.findall(W+"body/"+W+"p")
            self.assertEqual([plain(ps[n]) for n in (1, 3, 4)], ["(1)", "(2)", "See (2) and (1)."])
            self.assertEqual([f.get(W+"instr").strip() for f in root.iter(W+"fldSimple")],
                             [r"SEQ Equation \* ARABIC"]*2+[r"REF eqB \h", r"REF eqA \h"])
            for n in (1, 3):
                self.assertEqual([(t.get(W+"val"), t.get(W+"pos")) for t in
                                  ps[n].findall(W+"pPr/"+W+"tabs/"+W+"tab")],
                                 [("center", "4320"), ("right", "8640")])
                self.assertEqual(len(ps[n].findall(M+"oMath")), 1)
            self.assertEqual((len(list(root.iter(M+"f"))), len(list(root.iter(M+"sSup")))), (1, 1))

        def stale(root):
            list(root.iter(W+"fldSimple"))[2].find(".//"+W+"t").text = "(1)"

        self.check(verify, stale)
        if os.environ.get("OFFICE_RENDER") == "1":
            self.assertIn("See(2)and(1).", self.render()[0])
            bbox = subprocess.check_output(["pdftotext", "-bbox", self.current.with_suffix(".pdf"), "-"], timeout=15)
            labels = [w for w in ET.fromstring(bbox).iter("{*}word")
                      if w.text in ("(1)", "(2)") and float(w.get("xMin")) > 470]
            self.assertEqual([w.text for w in labels], ["(1)", "(2)"])
            for word in labels:
                self.assertAlmostEqual(float(word.get("xMax")), 522, delta=1)

    def load_sources(self):
        rows = [
            {"id": "late", "type": "article-journal", "title": "Synthetic measurements",
             "container-title": "Example Journal", "issued": {"date-parts": [[2025]]},
             "author": [{"family": "Author"+n, "given": "Jane"} for n in "ABCDEFG"]},
            {"id": "unused", "type": "book", "title": "Not cited"},
            {"id": "early", "type": "book", "title": "Example methods",
             "author": [{"literal": "Test Group"}], "issued": {"date-parts": [[2026]]}},
        ]
        self.data.write_text(json.dumps(rows), encoding="utf-8")
        self.edit("import", self.data, tool=bib)

    @unittest.skipUnless(shutil.which("pandoc"), "optional Pandoc not available")
    def test_j13_citations_follow_first_use(self):
        self.source.paragraphs[0].text = "See FIRST and SECOND."
        self.source.paragraphs[1].text = "Repeat FIRST, then cite BOTH."
        self.load_sources()
        for n, mark, key in [(1, "FIRST", "early"), (1, "SECOND", "late"), (2, "FIRST", "early")]:
            self.edit("cite", key, "--paragraph", n, "--match", mark, tool=bib)
        self.edit("cite", "early", "--also", "late", "--paragraph", 2, "--match", "BOTH", tool=bib)
        self.edit("add", "--title", "References", tool=bib)
        self.edit("render", "--numeric", tool=bib)
        info, = bib("check", self.current)
        self.assertEqual((info["order"], info["unused"], info["missing"]), (["early", "late"], ["unused"], []))

        def verify(root):
            self.assertEqual([f.kind for f in fields(root)], ["CITATION"]*4+["BIBLIOGRAPHY"])
            ps = [text(p) for p in root.iter(W+"p")]
            self.assertEqual(ps[:4], ["See [1] and [2].", "Repeat [1], then cite [1, 2].",
                                     "End of results.", "References"])
            self.assertEqual(len(ps), 6)
            self.assertTrue(ps[4].startswith("1.\tTest Group. Example methods."))
            self.assertTrue(ps[5].startswith("2.\tAuthorA J"))
            self.assertNotIn("Not cited", text(root))

        def wrong_repeat(root):
            p = root.findall(W+"body/"+W+"p")[1]
            next(t for t in p.iter(W+"t") if t.text == "[1]").text = "[3]"

        self.check(verify, wrong_repeat)

    @unittest.skipUnless(shutil.which("pandoc"), "optional Pandoc not available")
    def test_j14_six_authors_then_et_al(self):
        self.load_sources()
        self.edit("cite", "late", "--paragraph", 1, "--match", "FIRST", tool=bib)
        self.edit("add", "--title", "References", tool=bib)
        self.edit("freeze", "--numeric", tool=bib)

        def verify(root):
            self.assertFalse(list(fields(root)))
            p = root.findall(W+"body/"+W+"p")[-1]
            self.assertEqual(text(p), "1.\tAuthorA J, AuthorB J, AuthorC J, AuthorD J, AuthorE J, AuthorF J, "
                                      "et al. Synthetic measurements. Example Journal. 2025.")

        def shorten(root):
            t = next(t for t in root.iter(W+"t") if "AuthorF" in (t.text or ""))
            t.text = t.text.replace("AuthorF J, ", "")

        self.check(verify, shorten)
        if os.environ.get("OFFICE_RENDER") == "1":
            self.assertIn("AuthorFJ,etal.", self.render()[0])

    @unittest.skipUnless(shutil.which("pandoc"), "optional Pandoc not available")
    def test_j15_superscript_after_punctuation(self):
        self.source.paragraphs[0].text = "A measured change.FIRST"
        self.load_sources()
        self.edit("cite", "early", "--paragraph", 1, "--match", "FIRST", tool=bib)
        self.edit("add", "--title", "References", tool=bib)
        style = self.folder/"test.csl"
        style.write_text("""<style xmlns="http://purl.org/net/xbiblio/csl" version="1.0" class="in-text">
        <info><title>Test style</title><id>urn:example:citations</id><updated>2026-12-01T00:00:00Z</updated></info>
        <citation><layout vertical-align="sup"><text variable="citation-number"/></layout></citation>
        <bibliography><layout><text variable="citation-number" suffix=". "/><text variable="title"/></layout>
        </bibliography></style>""", encoding="utf-8")
        self.edit("freeze", "--csl", style, tool=bib)

        def verify(root):
            p = root.find(W+"body/"+W+"p")
            self.assertEqual(text(p), "A measured change.1")
            last = p[-1]
            self.assertEqual((text(last), last.find(W+"rPr/"+W+"vertAlign").get(W+"val")), ("1", "superscript"))
            self.assertEqual(plain(root.findall(W+"body/"+W+"p")[-1]), "1. Example methods")

        self.check(verify, lambda r: next(r.iter(W+"vertAlign")).set(W+"val", "baseline"))

    def test_j16_insert_earlier_figure_and_repeat_reference(self):
        self.source.paragraphs[2].text = "Repeat SECOND, then FIRST."
        opts = ["--label", "Fig", "--separator", ". "]
        self.edit("caption", 2, "Measured response.", "--bookmark", "response", *opts)
        self.edit("reference", 2, "SECOND", "response")
        self.edit("caption", 1, "Device layout.", "--bookmark", "device", "--renumber", *opts)
        self.edit("reference", 1, "FIRST", "device")
        self.edit("reference", 5, "SECOND", "response")
        self.edit("reference", 5, "FIRST", "device")
        self.edit("renumber", "--label", "Fig", "--require-order")

        def verify(root):
            self.assertEqual([text(p) for p in root.findall(W+"body/"+W+"p")],
                             ["See Fig 1.", "Fig 1. Device layout.", "Compare Fig 2.",
                              "Fig 2. Measured response.", "Repeat Fig 2, then Fig 1."])
            self.assertEqual([f.code for f in fields(root) if f.kind == "REF"],
                             [r"REF device \h", r"REF response \h", r"REF response \h", r"REF device \h"])

        def stale(root):
            refs = [f.start for f in fields(root) if f.kind == "REF"]
            next(refs[1].iter(W+"t")).text = "Fig 1"

        self.check(verify, stale)
        if os.environ.get("OFFICE_RENDER") == "1":
            self.assertIn("RepeatFig2,thenFig1.", self.render()[0])

    def test_j17_freeze_after_table_renumbering(self):
        self.insert(2)
        self.insert(1)
        opts = ["--label", "Table", "--above-table"]
        self.edit("caption", 2, "Repeat run", "--bookmark", "repeat", *opts)
        self.edit("reference", 8, "SECOND", "repeat")
        self.edit("caption", 1, "First run", "--bookmark", "first", "--renumber", *opts)
        self.edit("reference", 1, "FIRST", "first")
        self.edit("renumber", "--label", "Table", "--require-order", "--freeze")

        def verify(root):
            self.assertEqual([text(p) for p in root.findall(W+"body/"+W+"p")],
                             ["See Table 1.", "Table 1  First run", "Compare Table 2.",
                              "Table 2  Repeat run", "End of results."])
            self.assertFalse(list(root.iter(W+"fldSimple", W+"fldChar", W+"instrText")))
            tables = root.findall(W+"body/"+W+"tbl")
            self.assertEqual(len(tables), 2)
            for t, title in zip(tables, ["Table 1  First run", "Table 2  Repeat run"]):
                self.assertIsNotNone(t.getprevious())
                self.assertEqual(text(t.getprevious()), title)
                self.assertEqual([text(c) for c in t.iter(W+"tc")], sum(DATA, []))

        def leave_field(root):
            t = next(n for n in root.iter(W+"t") if n.text == "Table 2")
            p = t.getparent().getparent()
            node = ET.SubElement(p, W+"fldSimple", {W+"instr":r" REF repeat \h "})
            p.replace(t.getparent(), node)
            node.append(t.getparent())

        self.check(verify, leave_field)

        def lose_tables(root):
            for t in root.findall(W+"body/"+W+"tbl"):
                t.getparent().remove(t)

        self.check(verify, lose_tables)

    def test_j18_single_column_editable_graph(self):
        section = self.source.sections[0]
        section.page_width = Mm(210)
        section.left_margin = section.right_margin = Mm(12)
        self.edit("set", 1, "--columns", 2, "--gap-pt", 20, tool=sec)
        self.data.write_text(json.dumps(dict(title="Signal", type="column", categories=["Low", "High"],
                                             series={"Counts": [12, 26]}, legend="none")), encoding="utf-8")
        self.edit("chart", 1, self.data, "--width-mm", 89, "--height-mm", 55, "--align", "center")

        def verify(root):
            frame, = root.iter("{*}inline")
            size = frame.find("{*}extent")
            self.assertEqual((size.get("cx"), size.get("cy")), ("3204000", "1980000"))
            self.assertIsNotNone(frame.find(".//{*}chart"))
            self.assertFalse(list(frame.iter("{*}pic")))
            with ZipFile(self.current) as package, ZipFile(BytesIO(package.read("word/embeddings/data1.xlsx"))) as book:
                data = ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
                self.assertEqual([c.findtext("{*}v") for c in data.iter("{*}c") if c.get("t") != "s"], ["12", "26"])
                chart = ET.fromstring(package.read("word/charts/chart1.xml"))
                self.assertEqual([n.text for n in chart.find(".//{*}numCache").iter("{*}v")], ["12", "26"])

        self.check(verify, lambda r: next(r.iter("{*}extent")).set("cx", "4572000"))
        if os.environ.get("OFFICE_RENDER") == "1":
            self.assertEqual(len(self.render()), 1)
            bbox = subprocess.check_output(["pdftotext", "-bbox", self.current.with_suffix(".pdf"), "-"], timeout=15)
            labels = [w for w in ET.fromstring(bbox).iter("{*}word") if w.text in ("Signal", "Low", "High")]
            self.assertEqual(len(labels), 3)
            self.assertTrue(all(33 <= float(w.get("xMin")) < float(w.get("xMax")) < 290 for w in labels))

    def test_j19_anonymous_metadata(self):
        props = self.source.core_properties
        props.author, props.last_modified_by, props.title = "Ava Vale", "A. Vale", "Signal timing"
        self.edit("prepare", tool=blind)
        self.assertFalse(blind("audit", self.current, "--strict")[0]["blocked"])
        with ZipFile(self.current) as result, ZipFile(self.original) as original:
            self.assertEqual(result.read(DOC), original.read(DOC))

        def verify(root):
            self.assertEqual(root.findtext("{*}title"), "Signal timing")
            self.assertFalse(any(root.findtext("{*}"+k) for k in ("creator", "lastModifiedBy")))

        def restore(root):
            ET.SubElement(root, "{"+ET.QName(root).namespace+"}lastModifiedBy").text = "A. Vale"

        self.check(verify, restore, "docProps/core.xml")

    def test_j20_anonymous_header_and_byline(self):
        self.data.write_text('["Ava Vale", "Sample Institute"]', encoding="utf-8")
        line = self.source.paragraphs[0]
        line.text = "Submitted by Ava "
        line.add_run("Vale").bold = True
        self.source.sections[0].header.paragraphs[0].text = "Methods / Sample Institute"
        self.edit("prepare", "--terms", self.data, "--mask", tool=blind)
        self.assertFalse(blind("audit", self.current, "--terms", self.data, "--strict")[0]["hits"])
        p = next(tree(self.current).iter(W+"p"))
        self.assertEqual(plain(p), "Submitted by "+"█"*8)
        self.assertIsNotNone(p.findall(W+"r")[-1].find(W+"rPr/"+W+"b"))

        def verify(root):
            self.assertEqual(plain(root), "Methods / "+"█"*16)

        def restore(root):
            next(root.iter(W+"t")).text = "Methods / Sample Institute"

        self.check(verify, restore, "word/header1.xml")

    def test_j21_anonymous_chart(self):
        chart = "word/charts/chart1.xml"
        self.data.write_text(json.dumps(dict(title="Signal", type="column", categories=["Low", "High"],
                                             series={"Counts": [12, 26]}, legend="none")), encoding="utf-8")
        self.edit("chart", 1, self.data)
        self.data.write_text('["Ava Vale"]', encoding="utf-8")

        def graph(*args):
            return cli("chart_format", *args)

        self.edit("edit", chart, "--title", "Signal by Ava Vale", tool=graph)
        identified = self.current
        self.assertEqual(blind("audit", identified, "--terms", self.data)[0]["hits"], [["chart", 1]])
        self.edit("edit", chart, "--title", "Signal", tool=graph)
        self.edit("prepare", "--terms", self.data, tool=blind)
        with ZipFile(self.current) as result, ZipFile(identified) as before:
            name = "word/embeddings/data1.xlsx"
            self.assertEqual(result.read(name), before.read(name))

        def title(root):
            return root.find(".//{*}title//{*}t")

        def verify(root):
            self.assertEqual(title(root).text, "Signal")
            self.assertEqual([n.text for n in root.find(".//{*}numCache").iter("{*}v")], ["12", "26"])

        def restore(root):
            title(root).text = "Signal by Ava Vale"

        self.check(verify, restore, chart)
        if os.environ.get("OFFICE_RENDER") == "1":
            page, = self.render()
            self.assertIn("Signal", page)
            self.assertNotIn("Vale", page)

    def test_j22_submission_without_line_or_page_numbers(self):
        self.source.paragraphs[2].paragraph_format.page_break_before = True
        self.edit("set", 1, "--line-numbers", "continuous", tool=sec)
        self.edit("story", 1, "footer", "--text", "Page {PAGE}", tool=sec)
        self.edit("set", 1, "--line-numbers", "off", tool=sec)
        self.edit("story", 1, "footer", "--clear", tool=sec)
        self.assertFalse(sec("list", self.current)[0]["stories"]["footer.default"]["fields"])

        def verify(root):
            self.assertFalse(list(root.iter(W+"lnNumType")))
            self.assertEqual(plain(root), plain(tree(self.original)))

        def restore(root):
            next(root.iter(W+"cols")).addprevious(ET.Element(W+"lnNumType", {W+"countBy": "1"}))

        self.check(verify, restore)
        if os.environ.get("OFFICE_RENDER") == "1":
            self.assertEqual(self.render(), ["SeeFIRST.CompareSECOND.", "Endofresults."])
