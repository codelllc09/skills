"""Offline regression tests. Create all specimens locally, outside the skill."""
from collections import Counter
from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import zlib
from zipfile import ZipFile

from docx import Document
from docx.shared import Pt
from lxml import etree as ET

from probes import DOC, M, REL, W, plans, plain, verify
from wordeval import SKILL, inventory

sys.path.insert(0, str(SKILL / "scripts"))
from comments import CID, CEX, W14, W15
from package_io import CT, TYPES, xml, save
from validate_docx import Schemas, audit


def tree(path, name=DOC):
    with ZipFile(path) as z:
        return xml(z, name)


def edit(src, dest, **parts):
    with ZipFile(src) as z:
        save(z, Path(dest), parts)


def change(src, dest, fn, part=DOC):
    root = tree(src, part)
    fn(root)
    edit(src, dest, **{part: root})


def cli(name, *flags, fail=False):
    args = [sys.executable, "-X", "utf8", str(SKILL / "scripts" / (name+".py")), *map(str, flags)]
    p = subprocess.run(args, capture_output=True, encoding="utf-8", timeout=35)
    if (p.returncode == 0) == fail or "Traceback " in p.stderr:
        raise AssertionError(f"{name} {flags}: {p.stdout} {p.stderr}")
    if fail:
        return p.stderr
    return [json.loads(line) for line in p.stdout.splitlines()]


def review(*args, **kwargs):
    return cli("review", *args, **kwargs)


def native(*args, **kwargs):
    return cli("native", *args, **kwargs)


def eq(*args, **kwargs):
    return cli("equations", *args, **kwargs)


def sec(*args, **kwargs):
    return cli("sections", *args, **kwargs)


def image_fixture(width=120, height=80):
    def chunk(tag, value):
        return struct.pack(">I", len(value))+tag+value+struct.pack(">I", zlib.crc32(tag+value))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    data = zlib.compress((b"\0"+b"\x35\x72\x80"*width)*height)
    return BytesIO(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR", header)+chunk(b"IDAT", data)+chunk(b"IEND", b""))


def defaults(document):
    document.settings.element.find(W+"zoom").set(W+"percent", "100")
    return document


def rule_runs(pdf, page, min_width):
    """Contiguous horizontal rules, in pixels at 144 dpi."""
    pgm = subprocess.check_output(["pdftoppm", "-f", str(page), "-l", str(page), "-singlefile",
                                   "-gray", "-r", "144", pdf], timeout=15)
    magic, dimensions, maximum, pixels = pgm.split(b"\n", 3)
    width, height = map(int, dimensions.split())
    if (magic, maximum, len(pixels)) != (b"P5", b"255", width*height):
        raise AssertionError("invalid grayscale raster")
    runs, last = [], -2
    for y in range(height):
        row = pixels[y*width:(y+1)*width]
        length = row.count(0)
        if length >= min_width:
            if y > last+1:
                runs.append([])
            runs[-1].append(length)
            last = y
    return runs


def modern(src, dest):
    """Extend an existing root and reply with Word's durable ID mappings."""
    ids, props = ET.Element(CID+"commentsIds"), ET.Element(CEX+"commentsExtensible")
    comments = tree(src, "word/comments.xml")
    for i, row in enumerate(comments, 1):
        key = row.findall(W+"p")[-1].get(W14+"paraId")
        durable = f"{i:08X}"
        ET.SubElement(ids, CID+"commentId", {CID+"paraId": key, CID+"durableId": durable})
        ET.SubElement(props, CEX+"commentExtensible", {CEX+"durableId": durable})
    rels = tree(src, REL)
    types = tree(src, TYPES)
    parts = {REL: rels, TYPES: types}
    for code, name, ns, root in [(1, "commentsIds", "2016/09", ids), (2, "commentsExtensible", "2018/08", props)]:
        ET.SubElement(rels, rels[0].tag, Id="map"+str(code), Target=name+".xml",
                      Type="http://schemas.microsoft.com/office/"+ns+"/relationships/"+name)
        ET.SubElement(types, CT+"Override", PartName="/word/"+name+".xml",
                      ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml."+name+"+xml")
        parts["word/"+name+".xml"] = root
    edit(src, dest, **parts)


class WordTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schemas = Schemas(Path(os.environ["OFFICE_SCHEMAS"])) if os.environ.get("OFFICE_SCHEMAS") else None

    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(work.name)
        doc = defaults(Document())
        doc.add_heading("第一章  研究设计", level=1)
        p = doc.add_paragraph()
        p.add_run("研究")
        p.add_run("对象").bold = True
        p.add_run("为甲组。")
        doc.add_paragraph("可供替换的位置")
        doc.add_paragraph("第三段正文")
        table = doc.add_table(rows=3, cols=3)
        for i, row in enumerate(table.rows):
            row.height = Pt(i*10+20)
            for j, cell in enumerate(row.cells):
                cell.text = f"数据{i}{j}"
        doc.add_paragraph("参考文献", "Heading 1")
        doc.save("in.docx")
        self.baseline = Path("in.docx").read_bytes()

    def tearDown(self):
        self.assertEqual(Path("in.docx").read_bytes(), self.baseline)
        self.assertFalse(Path("fail.docx").exists())

    def valid(self, name, source="in.docx"):
        errors = Counter(audit(Path(name), self.schemas)[0]) - Counter(audit(Path(source), self.schemas)[0])
        self.assertFalse(errors)
        Document(name)

    def test_chinese_format_and_paragraph_scope(self):
        review("format", "in.docx", "font.docx", 2, "究对", "--font", "Arial", "--east-asia", "宋体",
               "--size", "10.5", "--underline", "double", "--underline-color", "a0b1c2", "--highlight", "yellow")
        p = review("inspect", "font.docx", "--paragraph", 2)[0]
        self.assertEqual([r["text"] for r in p["pieces"]], ["研", "究", "对", "象", "为甲组。"])
        for r in p["pieces"][1:3]:
            self.assertEqual(r["format"]["rFonts"]["eastAsia"], "宋体")
            self.assertEqual(r["format"]["u"]["color"], "A0B1C2")
            self.assertEqual(r["format"]["sz"]["val"], "21")
        self.assertNotIn("b", p["pieces"][1]["format"])
        self.assertIn("b", p["pieces"][2]["format"])
        self.assertNotIn("sz", p["pieces"][3]["format"])
        info, = review("paragraph", "font.docx", "body.docx", 1, "--through", 14, "--only-style", "Normal",
                       "--body-only", "--first-line-chars", 2, "--line", "1.5", "--after", 6, "--align", "justify")
        self.assertEqual((info["first"], info["last"], info["count"]), (2, 4, 3))
        doc = tree("body.docx")
        self.assertEqual([n.get(W+"firstLineChars") for n in doc.iter(W+"ind")], ["200"]*3)
        self.assertEqual([n.get(W+"line") for n in doc.iter(W+"spacing")], ["360"]*3)
        self.assertEqual(ET.tostring(next(doc.iter(W+"tbl"))), ET.tostring(next(tree("in.docx").iter(W+"tbl"))))
        self.valid("body.docx")
        for flag, value in [("--color", "#aa1122"), ("--size", 10.25), ("--font", "")]:
            review("format", "in.docx", "fail.docx", 2, "研究", flag, value, fail=True)
        review("paragraph", "in.docx", "fail.docx", 1, "--through", 15, "--line", "1.5", fail=True)
        review("paragraph", "in.docx", "fail.docx", 1, "--style", "不存在", fail=True)
        review("format", "in.docx", "in.docx", 2, "研究", "--italic", fail=True)

    def test_local_readback(self):
        flags = ("--paragraph", 2, "--original", "in.docx")
        expected = (*flags, "--expect-text", "研究对象为乙组。")
        review("replace", "in.docx", "edit.docx", 2, "甲组", "乙组", "--plain")
        row, = review("inspect", "edit.docx", *expected)
        self.assertEqual(row["checked_neighbors"], [1, 3])
        self.assertIn("b", row["pieces"][1]["format"])
        self.assertIn("text differs", review("inspect", "edit.docx", *flags, fail=True))
        review("replace", "in.docx", "track.docx", 2, "甲", "乙", "--author", "审阅者")
        review("inspect", "track.docx", *expected)
        review("format", "edit.docx", "leak.docx", 3, "替换", "--italic")
        self.assertIn("neighbor paragraph 3", review("inspect", "leak.docx", *expected, fail=True))
        review("paragraph", "edit.docx", "leak1.docx", 1, "--before", 12)
        self.assertIn("neighbor paragraph 1", review("inspect", "leak1.docx", *expected, fail=True))
        review("format", "in.docx", "start.docx", 1, "研究", "--bold")
        first, = review("inspect", "start.docx", "--original", "in.docx", "--paragraph", 1)
        self.assertEqual(first["checked_neighbors"], [2])
        last, = review("inspect", "start.docx", "--original", "in.docx", "--paragraph", 14)
        self.assertEqual(last["checked_neighbors"], [13])
        review("inspect", "edit.docx", "--expect-text", "", fail=True)
        review("inspect", "edit.docx", "--original", "in.docx", fail=True)
        review("inspect", "edit.docx", "--part", "all", *expected, fail=True)
        review("inspect", "in.docx", *flags, fail=True)

    def test_protected_fields_and_tracking(self):
        def field(root):
            ps = list(root.iter(W+"p"))
            for p, name in [(ps[1], "begin"), (ps[3], "end")]:
                ET.SubElement(ET.SubElement(p, W+"r"), W+"fldChar", {W+"fldCharType": name})
        change("in.docx", "field.docx", field)
        review("paragraph", "field.docx", "fail.docx", 3, "--line", 2, fail=True)
        native("list", "field.docx", "fail.docx", 3, "decimal", fail=True)
        review("insert", "in.docx", "track.docx", 2, "甲组", "与乙组", "--author", "评阅人", "--enable-tracking")
        review("check", "track.docx", "--original", "in.docx", "--author", "评阅人")
        self.assertIsNotNone(tree("track.docx", "word/settings.xml").find(W+"trackRevisions"))
        for operation in ("reject", "accept"):
            path = operation+".docx"
            review(operation, "track.docx", path, "--part", "all", "--stop-tracking")
            self.assertIsNone(tree(path, "word/settings.xml").find(W+"trackRevisions"))
            self.assertEqual("与乙组" in plain(tree(path)), operation == "accept")
            self.valid(path)
        change("in.docx", "locked.docx", lambda r: ET.SubElement(r, W+"documentProtection", {W+"enforcement": "1"}),
               "word/settings.xml")
        review("insert", "locked.docx", "fail.docx", 2, "甲组", "乙组", "--author", "A", "--enable-tracking", fail=True)

    def test_review_thread_integrity(self):
        review("comment", "in.docx", "first.docx", 2, "对象", "请核实\n抽样范围", "--author", "甲")
        review("thread", "first.docx", "old-done.docx", 0, "resolve", "--expect", "请核实\n抽样范围")
        self.assertTrue(next(r for r in review("inspect", "old-done.docx") if r.get("comment") == "0")["resolved"])
        self.valid("old-done.docx")
        review("reply", "first.docx", "thread.docx", 0, "已核实", "--author", "乙")
        modern("thread.docx", "modern.docx")
        review("comment", "modern.docx", "another.docx", 3, "位置", "另一个问题", "--author", "甲")
        review("reply", "another.docx", "again.docx", 1, "收到", "--author", "甲")
        review("check", "again.docx", "--original", "another.docx")
        self.assertEqual(len(tree("again.docx", "word/commentsIds.xml")), 4)
        review("remove-comments", "again.docx", "fail.docx", "--thread", 1, fail=True)
        review("remove-comments", "again.docx", "fail.docx", "--resolved", fail=True)
        review("thread", "again.docx", "fail.docx", 0, "resolve", "--expect", "已改", fail=True)
        review("thread", "again.docx", "fail.docx", 1, "resolve", fail=True)
        review("thread", "again.docx", "done.docx", 0, "resolve")
        with ZipFile("again.docx") as orig, ZipFile("done.docx") as saved:
            self.assertEqual([n for n in orig.namelist() if saved.read(n) != orig.read(n)], ["word/commentsExtended.xml"])
        review("thread", "done.docx", "open.docx", 0, "reopen")
        self.assertEqual(review("inspect", "open.docx"), review("inspect", "again.docx"))
        self.assertTrue(next(r for r in review("inspect", "done.docx") if r.get("comment") == "0")["resolved"])
        for i, flags in enumerate([["--resolved"], ["--thread", 0]]):
            dest = f"some{i}.docx"
            review("remove-comments", "done.docx", dest, *flags)
            review("check", dest)
            self.assertEqual([r["comment"] for r in review("inspect", dest) if "comment" in r], ["2"])
            self.assertEqual(len(tree(dest, "word/commentsExtensible.xml")), 1)
            self.assertEqual(plain(tree(dest)), plain(tree("in.docx")))
            self.valid(dest)
        change("again.docx", "broken.docx", lambda r: r.remove(r[-1]), "word/commentsIds.xml")
        self.assertIn("comment IDs", review("check", "broken.docx", fail=True))
        review("reply", "broken.docx", "fail.docx", 0, "不能写入", "--author", "丙", fail=True)

    def test_links_relabel_and_shared_target(self):
        link = lambda *a, **kw: cli("links", *a, **kw)
        link("add", "in.docx", "web.docx", 2, "对象", "https://example.org/notes")
        link("label", "web.docx", "named.docx", 1, "样本", "--expect", "对象")
        self.assertEqual(link("list", "named.docx")[0]["url"], "https://example.org/notes")
        self.assertEqual(plain(tree("named.docx")), plain(tree("in.docx")).replace("对象", "样本"))
        link("label", "named.docx", "fail.docx", 1, "误改", "--expect", "对象", fail=True)
        for url in ("file:///tmp/path", "javascript:bad", "https://user@example.org", "mailto:name@example.org%0a"):
            link("add", "in.docx", "fail.docx", 2, "对象", url, fail=True)
        def duplicate(root):
            old = next(root.iter(W+"hyperlink"))
            list(root.iter(W+"p"))[2].append(deepcopy(old))
        change("named.docx", "shared.docx", duplicate)
        link("remove", "shared.docx", "one.docx", "--index", 1, "--expect", "样本")
        self.assertEqual(len(link("list", "one.docx")), 1)
        self.valid("one.docx")
        link("remove", "one.docx", "zero.docx", "--all")
        self.assertEqual(plain(tree("shared.docx")), plain(tree("zero.docx")))
        self.assertFalse(any(e.get("Type", "").endswith("/hyperlink") for e in tree("zero.docx", REL)))
        self.valid("zero.docx")

    def test_clear_table_style_preserves_direct_formatting(self):
        def style(root):
            table = next(root.iter(W+"tbl"))
            props = table.find(W+"tblPr")
            props.insert(0, ET.Element(W+"tblStyle", {W+"val": "TableGrid"}))
            cell = next(table.iter(W+"tcPr"))
            ET.SubElement(cell, W+"shd", {W+"fill": "F0F0F0", W+"val": "clear"})
        change("in.docx", "grid.docx", style)
        native("layout", "grid.docx", "clear.docx", 1, "--clear-style")
        verify("grid.docx", "clear.docx", "layout", "clear", [])
        self.valid("clear.docx", "grid.docx")
        native("layout", "grid.docx", "lost.docx", 1, "--clear-style", "--clear-shading")
        with self.assertRaisesRegex(ValueError, "direct formatting"):
            verify("grid.docx", "lost.docx", "layout", "clear", [])

    def test_clear_table_formatting_limits_scope_and_preserves_content(self):
        doc = defaults(Document())
        table = doc.add_table(rows=2, cols=4)
        table.autofit = False
        table.cell(0, 1).merge(table.cell(0, 2))
        table.rows[0].height = Pt(24)
        nested = table.cell(1, 3).add_table(rows=1, cols=1)
        nested.style = "Table Grid"
        nested.cell(0, 0).vertical_alignment = 3
        nested.cell(0, 0).text = "内表"
        text = table.cell(0, 0).paragraphs[0]
        text.alignment = 2
        text.add_run("保留").bold = True
        doc.add_table(rows=1, cols=2, style="Table Grid").cell(0, 0).text = "另一张表"
        doc.save("plain.docx")
        def style(root):
            outer = root.find(W+"body/"+W+"tbl")
            pr = outer.find(W+"tblPr")
            pr.insert(0, ET.Element(W+"tblStyle", {W+"val": "TableGrid"}))
            layout = pr.find(W+"tblLayout")
            layout.addprevious(ET.Element(W+"jc", {W+"val": "center"}))
            layout.addprevious(ET.Element(W+"tblBorders"))
            layout.addnext(ET.Element(W+"tblCellMar"))
            first = outer.find(W+"tr")
            extra = ET.Element(W+"tblPrEx")
            first.insert(0, extra)
            ET.SubElement(extra, W+"shd", {W+"val": "clear", W+"fill": "00BBCC"})
            tr = first.find(W+"trPr")
            tr.insert(0, ET.Element(W+"cantSplit"))
            ET.SubElement(tr, W+"tblHeader")
            for i, cell in enumerate(outer.findall(W+"tr/"+W+"tc/"+W+"tcPr")):
                ET.SubElement(cell, W+"tcBorders")
                ET.SubElement(cell, W+"shd", {W+"val": "clear", W+"fill": "FFFFFF"})
                ET.SubElement(cell, W+"tcMar")
                ET.SubElement(cell, W+"vAlign", {W+"val": ("top", "center", "bottom")[i%3]})
        change("plain.docx", "direct.docx", style)
        native("layout", "direct.docx", "result.docx", 1, "--clear-formatting")
        after = tree("result.docx")
        extra = after.find(W+"body/"+W+"tbl/"+W+"tr/"+W+"tblPrEx")
        self.assertEqual(len(extra), 0)
        extra.getparent().remove(extra)
        self.assertEqual(ET.tostring(after, method="c14n"), ET.tostring(tree("plain.docx"), method="c14n"))
        self.valid("result.docx")
        for flag in ("--clear-style", "--style", "--outside"):
            values = {"--clear-style": [], "--style": ["TableGrid"], "--outside": ["single"]}[flag]
            native("layout", "direct.docx", "fail.docx", 1, "--clear-formatting", flag, *values, fail=True)
        def revised(root):
            ET.SubElement(next(root.iter(W+"tcPr")), W+"tcPrChange")
        change("direct.docx", "revision.docx", revised)
        native("layout", "revision.docx", "fail.docx", 1, "--clear-formatting", fail=True)

    def test_native_lists_and_tables(self):
        original = tree("in.docx", "word/numbering.xml")
        native("list", "in.docx", "list.docx", 2, "outline", "--through", 4, "--levels", "1,2,3")
        counts = tree("list.docx", "word/numbering.xml")
        self.assertEqual(len(counts.findall(W+"num")), len(original.findall(W+"num"))+1)
        for old in original.findall(W+"abstractNum"):
            key = old.get(W+"abstractNumId")
            current, = [n for n in counts.findall(W+"abstractNum") if n.get(W+"abstractNumId") == key]
            self.assertEqual(ET.tostring(old), ET.tostring(current))
        review("paragraph", "list.docx", "level.docx", 3, "--list-level", 1)
        self.valid("level.docx")
        native("list", "in.docx", "fail.docx", 2, "decimal", "--levels", "3", fail=True)
        native("list", "in.docx", "fail.docx", 2, "nested", "--through", 14, fail=True)
        # Move the whole paragraph subtree, preserving a linked passage and an anchored comment.
        cli("links", "add", "in.docx", "web.docx", 6, "数据01", "https://example.org/01")
        review("comment", "web.docx", "comment.docx", 8, "数据10", "请核实", "--author", "甲")
        native("merge", "comment.docx", "merged.docx", 1, 1, 1, 2, "--through-row", 2)
        self.assertEqual(Document("merged.docx").tables[0].cell(0, 0).text, "数据00\n数据01\n数据10\n数据11")
        self.assertEqual(len(cli("links", "list", "merged.docx")), 1)
        self.assertEqual(review("check", "merged.docx")[0]["comments"], 1)
        native("cells", "merged.docx", "fail.docx", 1, 1, 1, 1, 1, "--vertical", "middle", fail=True)
        native("unmerge", "merged.docx", "unmerged.docx", 1, 1, 1)
        self.assertEqual(plain(tree("merged.docx")), plain(tree("unmerged.docx")))
        native("cells", "unmerged.docx", "align.docx", 1, 1, 1, 2, 2, "--align", "center", "--vertical", "middle")
        native("layout", "align.docx", "equal.docx", 1, "--outside", "double", "--distribute", "rows")
        self.assertEqual([r.height.pt for r in Document("equal.docx").tables[0].rows], [30]*3)
        self.valid("equal.docx")
        Path("rows.json").write_text(json.dumps([["甲", "乙"], ["1", "2"]]), encoding="utf-8")
        native("table", "in.docx", "insert.docx", 1, 2, 2, "--data", "rows.json")
        self.assertEqual(Document("insert.docx").tables[0].cell(1, 0).text, "1")
        self.valid("insert.docx")
        native("table", "in.docx", "fail.docx", 1, 3, 2, "--data", "rows.json", fail=True)
        native("table", "in.docx", "fail.docx", 1, 1, 64, fail=True)

    def test_lists_from_direct_indents(self):
        def save_outline(indents):
            doc = defaults(Document())
            for i, left in enumerate(indents):
                p = doc.add_paragraph(f"Topic {i+1}")
                if left:
                    p.paragraph_format.left_indent = Pt(left)
            doc.save("outline.docx")
        save_outline([0, 36, 36, 72, 72, 36, 0, 36])
        native("list", "outline.docx", "article.docx", 1, "article", "--through", 8, "--from-indents")
        root = tree("article.docx")
        self.assertEqual([e.get(W+"val") for e in root.iter(W+"ilvl")], list("01122101"))
        self.assertEqual(plain(root), plain(tree("outline.docx")))
        self.valid("article.docx", "outline.docx")
        if os.environ.get("OFFICE_RENDER") == "1":
            office = shutil.which("libreoffice") or shutil.which("soffice")
            subprocess.run([office, "-env:UserInstallation="+(Path.cwd()/"profile").as_uri(),
                            "--headless", "--convert-to", "pdf", "article.docx"],
                           capture_output=True, check=True, timeout=60)
            data = subprocess.check_output(["pdftotext", "-layout", "article.pdf", "-"], encoding="utf-8", timeout=15)
            labels = ["Article I.", "Section 1.01", "Section 1.02", "(a)", "(b)", "Section 1.03",
                      "Article II.", "Section 2.01"]
            self.assertEqual(" ".join(data.split()), " ".join(f"{s} Topic {i}" for i, s in enumerate(labels, 1)))
        native("list", "article.docx", "fail.docx", 1, "article", "--through", 8, "--from-indents", fail=True)
        native("list", "outline.docx", "fail.docx", 1, "decimal", "--through", 3, "--from-indents", fail=True)
        native("list", "in.docx", "fail.docx", 1, "article", "--through", 3, "--from-indents", fail=True)
        for example in ([10, 30, 20], [0, 10, 20, 30], [20, 0, 20], [0, -10]):
            save_outline(example)
            native("list", "outline.docx", "fail.docx", 1, "article", "--through", len(example),
                   "--from-indents", fail=True)

    def test_stable_table_sort(self):
        doc = defaults(Document())
        table = doc.add_table(rows=5, cols=2)
        for i, (a, b) in enumerate([("项目", "分值"), ("Beta", "2.5"), ("alpha", "12"),
                                     ("gamma", "2.50"), ("Delta", "-1")]):
            table.cell(i, 0).text = a
            table.cell(i, 1).text = b
        table.cell(1, 0).paragraphs[0].runs[0].bold = True
        doc.save("dataset.docx")
        original = Path("dataset.docx").read_bytes()
        def sort(out, column, *flags, fail=False):
            native("sort", "dataset.docx", out, 1, column, "--header-rows", 1, *flags, fail=fail)
        sort("scores.docx", 2, "--numeric", "--descending", "--expect-header", "分值")
        sort("names.docx", 1)
        old = [ET.tostring(r) for r in tree("dataset.docx").iter(W+"tr")]
        for path, order in [("scores.docx", (0,2,1,3,4)), ("names.docx", (0,2,1,4,3))]:
            self.assertEqual([ET.tostring(r) for r in tree(path).iter(W+"tr")], [old[i] for i in order])
            self.valid(path, "dataset.docx")
        sort("fail.docx", 1, "--numeric", fail=True)
        sort("fail.docx", 2, "--expect-header", "项目", fail=True)
        self.assertEqual(Path("dataset.docx").read_bytes(), original)

    def test_drop_cap_preserves_body(self):
        info, = native("drop-cap", "in.docx", "initial.docx", 2, "margin", "--expect", "研究",
                       "--lines", 2, "--size", 27.5, "--distance-pt", 3)
        self.assertEqual(info["body_paragraph"], 3)
        paras = tree("initial.docx").findall(W+"body/"+W+"p")
        frame = paras[1].find(W+"pPr/"+W+"framePr")
        self.assertEqual([frame.get(W+k) for k in ("dropCap", "lines", "hSpace")], ["margin", "2", "60"])
        self.assertEqual([plain(p) for p in paras[1:3]], ["研", "究对象为甲组。"])
        bold, = (r for r in paras[2].iter(W+"r") if r.find(W+"rPr/"+W+"b") is not None)
        self.assertEqual(plain(bold), "对象")
        self.valid("initial.docx")
        native("drop-cap", "initial.docx", "fail.docx", 3, "drop", "--expect", "究", fail=True)
        native("drop-cap", "in.docx", "fail.docx", 2, "drop", "--expect", "对象", fail=True)
        doc = defaults(Document())
        doc.add_paragraph("a\u0301 la carte")
        doc.save("accent.docx")
        native("drop-cap", "accent.docx", "fail.docx", 1, "drop", "--expect", "a", fail=True)

    def test_run_effects_survive_nested_changes(self):
        review("format", "in.docx", "ink.docx", 2, "究对", "--gradient", "ba2312", "001122", 135,
               "--outline-color", "10A050", "--outline-pt", 1.5, "--outline-dash", "round-dot",
               "--reflection", "half", "--reflection-gap", 4, "--ligatures", "standard")
        root = tree("ink.docx")
        self.assertEqual(plain(root), plain(tree("in.docx")))
        effects = [(r.find(W+"t").text, r.find(W+"rPr")) for r in root.iter(W+"r")
                   if r.find(W+"rPr/"+W14+"textFill") is not None]
        self.assertEqual([v for v, _ in effects], ["究", "对"])
        for _, pr in effects:
            self.assertEqual([n.tag for n in pr if n.tag.startswith(W14)],
                             [W14+n for n in ("reflection", "textOutline", "textFill", "ligatures")])
            self.assertEqual(pr.find(W14+"textOutline").get(W14+"w"), "19050")
            self.assertEqual(next(pr.iter(W14+"lin")).get(W14+"ang"), "8100000")
            self.assertEqual(pr.find(W14+"reflection").get(W14+"dist"), "50800")
        self.assertIsNotNone(effects[1][1].find(W+"b"))
        inspected, = review("inspect", "ink.docx", "--paragraph", 2)
        line = inspected["pieces"][1]["format"]["textOutline"]
        self.assertEqual(line["children"][0]["solidFill"]["children"][0]["srgbClr"]["val"], "10A050")
        review("format", "ink.docx", "thicker.docx", 2, "究对", "--outline-pt", 3, "--color", "001122")
        changed = tree("thicker.docx")
        self.assertFalse(list(changed.iter(W14+"textFill")))
        self.assertEqual([n.get(W14+"val") for n in changed.iter(W14+"srgbClr")], ["10A050"]*2)
        review("format", "thicker.docx", "clear.docx", 2, "究对", "--clear")
        self.assertFalse(list(tree("clear.docx").iter(W14+"textOutline", W14+"reflection")))
        self.valid("ink.docx")
        for flags in [("--outline-color", "none", "--outline-pt", 4), ("--outline-pt", -1),
                      ("--gradient", "110000", "11GG00", 0), ("--gradient", "110000", "220000", 360),
                      ("--reflection-gap", 4)]:
            review("format", "in.docx", "fail.docx", 2, "究对", *flags, fail=True)

    def test_ligatures_and_legal_numbering(self):
        doc = defaults(Document())
        for value in ("office efficient shuffle", "正文", "子项"):
            doc.add_paragraph(value)
        doc.save("text.docx")
        review("format", "text.docx", "lig.docx", 1, "efficient", "--ligatures", "standard")
        item, = tree("lig.docx").iter(W14+"ligatures")
        self.assertEqual(item.getparent().getparent().findtext(W+"t"), "efficient")
        self.assertEqual(item.get(W14+"val"), "standard")
        native("list", "lig.docx", "legal.docx", 1, "article", "--through", 3, "--levels", "1,2,3")
        levels = tree("legal.docx", "word/numbering.xml").findall(W+"abstractNum")[-1].findall(W+"lvl")
        self.assertEqual([n.find(W+"isLgl") is not None for n in levels], [False, True, False])
        self.assertEqual(levels[1].find(W+"numFmt").get(W+"val"), "decimalZero")
        self.valid("legal.docx", "text.docx")

    def assert_three_line(self, table, headers=1, outer=12, inner=6):
        props = table.find(W+"tblPr")
        self.assertIsNone(props.find(W+"tblStyle"))
        borders, = props.findall(W+"tblBorders")
        self.assertEqual(len(borders), 6)
        for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
            edge, = borders.findall(W+side)
            if side in ("top", "bottom"):
                self.assertEqual((edge.get(W+"val"), edge.get(W+"sz"), edge.get(W+"color")),
                                 ("single", str(outer), "000000"))
            else:
                self.assertEqual(edge.get(W+"val"), "nil")
        for i, row in enumerate(table.findall(W+"tr"), 1):
            header = row.find(W+"trPr/"+W+"tblHeader")
            self.assertEqual(header is not None and header.get(W+"val", "1") in ("true", "on", "1"), i <= headers)
            self.assertIsNone(row.find(W+"tblPrEx/"+W+"tblBorders"))
            for cell in row.findall(W+"tc"):
                rules = cell.find(W+"tcPr/"+W+"tcBorders")
                if i != headers:
                    self.assertIsNone(rules)
                else:
                    edge, = rules
                    self.assertEqual((edge.tag, edge.get(W+"val"), edge.get(W+"sz"), edge.get(W+"color")),
                                     (W+"bottom", "single", str(inner), "000000"))

    def test_three_line_insertion_and_overrides(self):
        data = [["方法", "样本量"], ["甲", "12"], ["乙", "16"]]
        Path("data.json").write_text(json.dumps(data), encoding="utf-8")
        native("table", "in.docx", "new.docx", 2, 3, 2, "--data", "data.json")
        doc = tree("new.docx")
        added, _ = doc.findall(W+"body/"+W+"tbl")
        self.assert_three_line(added)
        self.assertEqual([[plain(c) for c in r.findall(W+"tc")] for r in added.findall(W+"tr")], data)
        self.assertFalse(list(added.iter(W+"shd")))
        added.getparent().remove(added)
        self.assertEqual(ET.tostring(doc), ET.tostring(tree("in.docx")))
        with ZipFile("in.docx") as src, ZipFile("new.docx") as saved:
            self.assertEqual([k for k in src.namelist() if src.read(k) != saved.read(k)], [DOC])
        self.valid("new.docx")
        native("table", "in.docx", "one.docx", 1, 1, 2)
        self.assert_three_line(next(tree("one.docx").iter(W+"tbl")), 0)
        native("table", "in.docx", "noheader.docx", 1, 3, 2, "--header-rows", 0)
        self.assert_three_line(next(tree("noheader.docx").iter(W+"tbl")), 0)
        for flag, value in (("--style", "TableGrid"), ("--preset", "inherit"), ("--preset", "grid")):
            dest = value+".docx"
            native("table", "in.docx", dest, 1, 2, 2, flag, value)
            table = next(tree(dest).iter(W+"tbl"))
            self.assertFalse(list(table.iter(W+"tblBorders", W+"tcBorders", W+"tblHeader")))
            style = table.find(W+"tblPr/"+W+"tblStyle")
            self.assertEqual(style.get(W+"val") if style is not None else None,
                             None if value == "inherit" else "TableGrid")
        for flags in (("--header-rows", 2), ("--header-rows", -1), ("--outer-pt", "0.3"), ("--inner-pt", 0),
                      ("--inner-pt", "12.5"), ("--accent", 3), ("--style", "TableGrid", "--outer-pt", 2)):
            native("table", "in.docx", "fail.docx", 1, 2, 2, *flags, fail=True)

    def test_three_line_conversion_and_merged_headers(self):
        native("layout", "in.docx", "grid.docx", 1, "--style", "TableGrid", "--outside", "double")
        native("merge", "grid.docx", "wide.docx", 1, 1, 1, 2)
        native("layout", "wide.docx", "multi.docx", 1, "--preset", "three-line", "--header-rows", 2,
               "--outer-pt", "1", "--inner-pt", "0.5")
        table = next(tree("multi.docx").iter(W+"tbl"))
        self.assert_three_line(table, 2, 8, 4)
        self.assertEqual(plain(table), plain(next(tree("wide.docx").iter(W+"tbl"))))
        self.assertEqual(next(table.iter(W+"gridSpan")).get(W+"val"), "2")
        self.valid("multi.docx")
        native("layout", "multi.docx", "again.docx", 1, "--preset", "three-line")
        self.assert_three_line(next(tree("again.docx").iter(W+"tbl")), 2)
        native("layout", "again.docx", "single.docx", 1, "--preset", "three-line", "--header-rows", 1)
        self.assert_three_line(next(tree("single.docx").iter(W+"tbl")))
        native("layout", "again.docx", "restyled.docx", 1, "--style", "TableGrid", "--reset-borders")
        self.assertFalse(list(tree("restyled.docx").iter(W+"tblBorders", W+"tcBorders")))
        self.assertEqual(Document("restyled.docx").tables[0].style.style_id, "TableGrid")
        native("merge", "in.docx", "tall.docx", 1, 1, 1, 1, "--through-row", 2)
        native("layout", "tall.docx", "fail.docx", 1, "--preset", "three-line", fail=True)
        native("layout", "tall.docx", "merged.docx", 1, "--preset", "three-line", "--header-rows", 2)
        self.assert_three_line(next(tree("merged.docx").iter(W+"tbl")), 2)
        self.valid("merged.docx")
        native("layout", "in.docx", "fail.docx", 1, "--preset", "three-line", "--outside", "double", fail=True)

    def test_three_line_survives_followup_edits(self):
        native("table", "in.docx", "insert.docx", 2, 3, 2)
        native("grid", "insert.docx", "larger.docx", 1, "insert-row", "--at", 1, "--after")
        self.assert_three_line(next(tree("larger.docx").iter(W+"tbl")))
        native("grid", "larger.docx", "wide.docx", 1, "insert-column", "--at", 2)
        self.assert_three_line(next(tree("wide.docx").iter(W+"tbl")))
        native("grid", "wide.docx", "headers.docx", 1, "insert-row", "--at", 1)
        self.assert_three_line(next(tree("headers.docx").iter(W+"tbl")), 2)
        native("merge", "insert.docx", "fail.docx", 1, 1, 1, 2, "--through-row", 2, fail=True)
        native("layout", "insert.docx", "outline.docx", 1, "--outside", "double")
        self.assertEqual([ET.tostring(n) for n in tree("outline.docx").iter(W+"tcBorders")],
                         [ET.tostring(n) for n in tree("insert.docx").iter(W+"tcBorders")])
        self.valid("outline.docx")
        self.valid("headers.docx")

    def test_three_line_pagination(self):
        from table_style import three_line
        doc = defaults(Document())
        doc.styles["Normal"].paragraph_format.space_after = Pt(0)
        table = doc.add_table(rows=46, cols=3)
        table.cell(0, 0).merge(table.cell(1, 0)).text = "Run"
        table.cell(0, 1).merge(table.cell(0, 2)).text = "Timing"
        table.cell(1, 1).text, table.cell(1, 2).text = "Mean", "Median"
        for i, row in enumerate(table.rows):
            row.height = Pt(20)
            if i >= 2:
                for j, cell in enumerate(row.cells):
                    cell.text = f"R{i:02d}C{j}"
        three_line(table._tbl, header_rows=2)
        doc.save("long.docx")
        self.assert_three_line(next(tree("long.docx").iter(W+"tbl")), 2)
        self.valid("long.docx")
        if os.environ.get("OFFICE_RENDER") != "1":
            return
        office = shutil.which("libreoffice") or shutil.which("soffice")
        subprocess.run([office, "-env:UserInstallation="+(Path.cwd()/"profile").as_uri(),
                        "--headless", "--convert-to", "pdf", "long.docx"], check=True, capture_output=True, timeout=60)
        data = subprocess.check_output(["pdftotext", "-layout", "long.pdf", "-"], timeout=15, encoding="utf-8")
        pages = [page for page in data.split("\f") if page.strip()]
        self.assertEqual(len(pages), 2)
        for i, page in enumerate(pages, 1):
            for header in ("Run", "Timing", "Mean", "Median"):
                self.assertEqual(page.count(header), 1)
            # A six-inch table at 144 dpi. Broken rules over merged cells fall below this threshold.
            runs = rule_runs("long.pdf", i, 850)
            self.assertEqual(len(runs), 3, runs)
            self.assertGreater(min(len(runs[0]), len(runs[2])), len(runs[1]))
        for i in range(2, 46):
            for j in range(3):
                self.assertEqual(data.count(f"R{i:02d}C{j}"), 1)

    def test_scale_existing_table_and_keep_width_across_edits(self):
        def uneven(root):
            table = next(root.iter(W+"tbl"))
            for j, width in enumerate(("1440", "2880", "4320")):
                list(table.iter(W+"gridCol"))[j].set(W+"w", width)
                for row in table.findall(W+"tr"):
                    list(row.iter(W+"tcW"))[j].set(W+"w", width)
        change("in.docx", "source.docx", uneven)
        native("layout", "source.docx", "a.docx", 1, "--width-mm", "89", "--preset", "three-line")
        native("grid", "a.docx", "b.docx", 1, "insert-column", "--at", 2, "--after")
        native("grid", "b.docx", "c.docx", 1, "delete-column", "--at", 3)
        for file, count in (("a.docx", 3), ("b.docx", 4), ("c.docx", 3)):
            table = next(tree(file).iter(W+"tbl"))
            self.assert_three_line(table)
            self.assertEqual(plain(table), plain(next(tree("source.docx").iter(W+"tbl"))))
            self.assertEqual(next(table.iter(W+"tblLayout")).get(W+"type"), "fixed")
            self.assertEqual(next(table.iter(W+"tblW")).get(W+"w"), "5046")
            grid = [int(n.get(W+"w")) for n in table.iter(W+"gridCol")]
            self.assertEqual((len(grid), sum(grid)), (count, 5046))
            if count == 3:
                self.assertEqual(grid, [841, 1682, 2523])
            for row in table.findall(W+"tr"):
                self.assertEqual([int(n.get(W+"w")) for n in row.iter(W+"tcW")], grid)
            self.valid(file)
        native("layout", "a.docx", "fail.docx", 1, "--width-mm", "180", fail=True)
        native("layout", "a.docx", "fail.docx", 1, "--width-mm", "89", "--fit", "contents", fail=True)

    def test_table_shading_is_opt_in(self):
        def shaded(root):
            props = next(root.iter(W+"tcPr"))
            ET.SubElement(props, W+"shd", {W+"val": "clear", W+"fill": "B3FFFD"})
            run = next(root.iter(W+"r"))
            run.insert(0, ET.Element(W+"rPr"))
            ET.SubElement(run[0], W+"shd", {W+"val": "clear", W+"fill": "FFFF00"})
        change("in.docx", "filled.docx", shaded)
        native("layout", "filled.docx", "lines.docx", 1, "--preset", "three-line")
        self.assertEqual([n.get(W+"fill") for n in tree("lines.docx").iter(W+"shd")], ["FFFF00", "B3FFFD"])
        native("layout", "lines.docx", "clean.docx", 1, "--clear-shading")
        self.assertEqual([n.get(W+"fill") for n in tree("clean.docx").iter(W+"shd")], ["FFFF00"])
        self.assert_three_line(next(tree("clean.docx").iter(W+"tbl")))
        self.valid("clean.docx", "filled.docx")

    def test_column_width_and_note_guards(self):
        cols = lambda root: root.find(W+"body/"+W+"sectPr/"+W+"cols")
        def columns(root):
            cols(root).set(W+"num", "2")
            cols(root).set(W+"space", "720")
        change("in.docx", "two.docx", columns)
        native("table", "two.docx", "narrow.docx", 1, 3, 2)
        table = next(tree("narrow.docx").iter(W+"tbl"))
        self.assertEqual(sum(int(n.get(W+"w")) for n in table.iter(W+"gridCol")), (8640-720)//2)
        self.assertEqual(ET.tostring(cols(tree("two.docx"))), ET.tostring(cols(tree("narrow.docx"))))
        self.valid("narrow.docx", "two.docx")
        for size in ("100", "-1", "1", "NaN", "wide"):
            native("table", "two.docx", "fail.docx", 1, 3, 2, "--width-mm", size, fail=True)
        for opts in (("--mark", "a"), ("--cell", 2, 2), ("--cell", 2, 2, "--mark", "a", "--expect", "错格"),
                     ("--cell", 2, 2, "--mark", "xX", "--expect", "数据11")):
            native("table-note", "in.docx", "fail.docx", 1, "限于本组", *opts, fail=True)
        flags = ["--cell", 2, 2, "--mark", "**", "--expect", "数据11"]
        native("table-note", "in.docx", "stats.docx", 1, "统计说明", *flags)
        self.valid("stats.docx")
        native("table-note", "stats.docx", "fail.docx", 1, "重复", "--cell", 1, 2, "--mark", "**",
               "--expect", "数据01", fail=True)

    def test_caption_roman_and_number_reference(self):
        from native import roman
        from review import text
        self.assertEqual([roman(i) for i in (1, 4, 9, 19, 42, 1994)], ["I", "IV", "IX", "XIX", "XLII", "MCMXCIV"])
        opts = ["--above-table", "--number", "upperRoman", "--label", "TABLE", "--title-below",
                "--align", "center", "--number-only"]
        native("table", "in.docx", "two.docx", 2, 3, 2)
        native("caption", "two.docx", "one.docx", 1, "Measurements", "--bookmark", "tab_a", *opts)
        native("caption", "one.docx", "both.docx", 2, "Outcomes", "--bookmark", "tab_b", *opts)
        native("reference", "both.docx", "ref.docx", 2, "研究对象", "tab_b")
        saved = tree("ref.docx")
        for table, numeral, title in zip(saved.iter(W+"tbl"), ("I", "II"), ("Measurements", "Outcomes"), strict=True):
            p = table.getprevious()
            self.assertEqual(text(p), "TABLE "+numeral+"\n"+title)
            self.assertEqual(p.find(W+"fldSimple").get(W+"instr").strip(), r"SEQ TABLE \* ROMAN")
            self.assertEqual(p.find(W+"pPr/"+W+"jc").get(W+"val"), "center")
            for tag in ("keepLines", "keepNext"):
                self.assertIsNotNone(p.find(W+"pPr/"+W+tag))
        ref = next(saved.iter(W+"fldSimple"))
        self.assertEqual((ref.get(W+"instr").strip(), text(ref)), (r"REF tab_b \h", "II"))
        self.valid("ref.docx")
        native("caption", "in.docx", "default.docx", 1, "结果", "--above-table", "--bookmark", "tab")
        self.assertEqual(text(next(tree("default.docx").iter(W+"tbl")).getprevious()), "表 1  结果")
        native("caption", "in.docx", "fail.docx", 1, "结果", "--bookmark", "tab", "--title-below",
               "--separator", ": ", fail=True)
        native("caption", "both.docx", "fail.docx", 1, "Earlier", "--bookmark", "before", *opts, fail=True)
        native("caption", "both.docx", "fail.docx", 2, "Mixed", "--bookmark", "mixed", *opts,
               "--fixed-number", 5, fail=True)
        native("reference", "both.docx", "fail.docx", 2, "研究对象", "tab_a", "--plain", fail=True)
        native("caption", "in.docx", "fail.docx", 1, "结果", "--bookmark", "tab", "--fixed-number", 0, fail=True)

    def test_table_style_and_cell_direction(self):
        styles = "word/styles.xml"
        names = {r["id"]: r["name"] for r in native("table-styles", "in.docx")}
        self.assertEqual(names["TableGrid"], "Table Grid")
        native("layout", "in.docx", "byid.docx", 1, "--style", "TableGrid")
        with ZipFile("in.docx") as old, ZipFile("byid.docx") as out:
            self.assertEqual([k for k in old.namelist() if old.read(k) != out.read(k)], [DOC])
        native("layout", "in.docx", "themed.docx", 1, "--preset", "dark", "--accent", 3)
        style_id = next(tree("themed.docx").iter(W+"tblStyle")).get(W+"val")
        definition, = [s for s in tree("themed.docx", styles).iter(W+"style") if s.get(W+"styleId") == style_id]
        regions = {s.get(W+"type"): s for s in definition.findall(W+"tblStylePr")}
        self.assertEqual(set(regions), {"firstRow", "firstCol", "band1Horz"})
        self.assertTrue(all(next(x.iter(W+"shd")).get(W+"themeFill") == "accent3" for x in regions.values()))
        self.valid("themed.docx")
        native("layout", "themed.docx", "again.docx", 1, "--preset", "dark", "--accent", 3)
        self.assertEqual(ET.tostring(tree("themed.docx", styles)), ET.tostring(tree("again.docx", styles)))
        native("cells", "themed.docx", "rotate.docx", 1, 1, 2, 3, 2, "--direction", "up")
        after = tree("rotate.docx")
        self.assertEqual([node.get(W+"val") for node in after.iter(W+"textDirection")], ["btLr"]*3)
        self.assertEqual(plain(after), plain(tree("in.docx")))
        self.valid("rotate.docx")
        for flags in (("--style", "Normal"), ("--style", "Missing"), ("--preset", "grid", "--accent", 1),
                      ("--preset", "header", "--accent", 7), ("--style", "TableGrid", "--clear-style")):
            native("layout", "in.docx", "fail.docx", 1, *flags, fail=True)

    def test_vertical_table_visible_with_auto_height(self):
        doc = defaults(Document())
        table = doc.add_table(rows=3, cols=3)
        for i, row in enumerate(table.rows, 1):
            for j, cell in enumerate(row.cells, 1):
                cell.text = f"R{i}C{j}"
        table.rows[-1].height = Pt(72)
        doc.save("auto.docx")
        first, = native("cells", "auto.docx", "partial.docx", 1, 1, 1, 3, 1, "--direction", "up")
        self.assertEqual(first["minimum_heights_added"], 0)
        second, = native("cells", "partial.docx", "vertical.docx", 1, 1, 2, 3, 3, "--direction", "up")
        self.assertEqual(second["minimum_heights_added"], 2)
        heights = list(tree("vertical.docx").iter(W+"trHeight"))
        self.assertEqual([n.get(W+"hRule") for n in heights[:2]], ["atLeast"]*2)
        self.assertEqual(heights[2].get(W+"val"), "1440")
        self.valid("vertical.docx", "auto.docx")
        if os.environ.get("OFFICE_RENDER") == "1":
            office = shutil.which("libreoffice") or shutil.which("soffice")
            profile = (Path.cwd()/"profile").as_uri()
            subprocess.run([office, "-env:UserInstallation="+profile, "--headless", "--convert-to", "pdf",
                            "vertical.docx"], check=True, capture_output=True, timeout=60)
            data = subprocess.check_output(["pdftotext", "-layout", "vertical.pdf", "-"], timeout=15, encoding="utf-8")
            for cell in table._cells:
                self.assertEqual("".join(data.split()).count(cell.text), 1, data)

    def test_table_structure_workflow_and_protection(self):
        def grid(src, dest, op, *flags, **kwargs):
            return native("grid", src, dest, 1, op, *flags, **kwargs)
        grid("in.docx", "row.docx", "insert-row", "--at", 1, "--after", "--expect", "3x3")
        grid("row.docx", "col.docx", "insert-column", "--at", 2)
        table = Document("col.docx").tables[0]
        self.assertEqual([cell.text for cell in table.rows[1].cells], [""]*4)
        self.assertEqual([cell.text for cell in table.rows[2].cells], ["数据10", "", "数据11", "数据12"])
        self.assertEqual(table.rows[1].height, table.rows[0].height)
        grid("col.docx", "split.docx", "split", "--at", 2)
        self.assertEqual([len(t.rows) for t in Document("split.docx").tables], [1, 3])
        self.valid("split.docx")
        grid("col.docx", "thin.docx", "delete-column", "--at", 2)
        grid("thin.docx", "same.docx", "delete-row", "--at", 2)
        self.assertEqual(plain(tree("in.docx")), plain(tree("same.docx")))
        grid("in.docx", "empty.docx", "delete-table", "--expect", "3x3")
        self.assertFalse(Document("empty.docx").tables)
        self.valid("empty.docx")
        grid("in.docx", "fail.docx", "delete-table", "--expect", "4x2", fail=True)
        grid("in.docx", "fail.docx", "split", "--at", 1, fail=True)
        review("comment", "in.docx", "anchor.docx", 5, "数据00", "确认", "--author", "甲")
        grid("anchor.docx", "fail.docx", "delete-row", "--at", 1, fail=True)
        grid("anchor.docx", "fail.docx", "delete-table", fail=True)
        grid("anchor.docx", "copied.docx", "insert-row", "--at", 1)
        self.assertEqual(len(list(tree("copied.docx").iter(W+"commentReference"))), 1)
        self.valid("copied.docx")
        native("merge", "in.docx", "merged.docx", 1, 1, 1, 2)
        grid("merged.docx", "fail.docx", "delete-column", "--at", 1, fail=True)
        native("note", "in.docx", "note.docx", 5, "数据00", "说明")
        grid("note.docx", "fail.docx", "delete-column", "--at", 1, fail=True)

    def test_notes_numbering_and_chart(self):
        native("note", "in.docx", "note.docx", 2, "对象", "第一个注释")
        native("note", "note.docx", "symbol.docx", 2, 1, "补充", "--after-ref", "--mark", "※")
        native("note-format", "symbol.docx", "letters.docx", "--number", "lowerLetter", "--restart", "eachSect")
        settings = tree("letters.docx", "word/settings.xml")
        self.assertEqual(settings.find(W+"footnotePr/"+W+"numRestart").get(W+"val"), "eachSect")
        self.assertEqual(plain(tree("letters.docx", "word/footnotes.xml")).strip(), "第一个注释 补充")
        self.assertEqual(plain(tree("letters.docx")).count("※"), 1)
        self.valid("letters.docx")
        sec("split", "letters.docx", "two.docx", 1)
        native("note-format", "two.docx", "local.docx", "--section", 2, "--number", "decimal")
        sections = list(tree("local.docx").iter(W+"sectPr"))
        self.assertEqual([s.find(W+"footnotePr/"+W+"numFmt").get(W+"val") for s in sections],
                         ["lowerLetter", "decimal"])
        self.assertEqual(ET.tostring(tree("local.docx", "word/settings.xml")), ET.tostring(settings))
        self.valid("local.docx")
        native("note-format", "two.docx", "fail.docx", "--section", 3, "--number", "decimal", fail=True)
        native("note", "note.docx", "fail.docx", 2, 3, "补充", "--after-ref", fail=True)
        path = Path("source.json")
        data = dict(type="pie", title="构成", categories=["甲", "乙"], series={"份数": [2, 3]}, legend="left")
        path.write_text(json.dumps(data), encoding="utf-8")
        native("chart", "in.docx", "pie.docx", 1, path)
        graph = tree("pie.docx", "word/charts/chart1.xml")
        self.assertEqual(graph.find(".//{*}pieChart/{*}varyColors").get("val"), "1")
        self.assertEqual(next(graph.iter("{*}legendPos")).get("val"), "l")
        with ZipFile("pie.docx") as z, ZipFile(BytesIO(z.read("word/embeddings/data1.xlsx"))) as book:
            sheet = xml(book, "xl/worksheets/sheet1.xml")
            self.assertEqual([cell.findtext("{*}v") for cell in sheet.iter("{*}c") if cell.get("t") != "s"], ["2","3"])
        self.valid("pie.docx")
        sec("set", "in.docx", "narrow.docx", 1, "--columns", 2, "--gap-pt", 18)
        native("chart", "narrow.docx", "small.docx", 1, path)
        box, = tree("small.docx").iter("{*}extent")
        self.assertEqual((int(box.get("cx")), int(box.get("cy"))), (4140*635, round(4140*635*0.55)))
        self.valid("small.docx")
        for flags in (["--width-mm", "80"], ["--height-mm", "300"], ["--height-mm", "NaN"], ["--width-mm", 0]):
            native("chart", "narrow.docx", "fail.docx", 1, path, *flags, fail=True)
        path.write_text(json.dumps({**data, "type": "line", "linear_trend": "份数", "minor_horizontal": True}),
                        encoding="utf-8")
        native("chart", "in.docx", "line.docx", 1, path)
        chart = tree("line.docx", "word/charts/chart1.xml")
        self.assertEqual(chart.find(".//{*}lineChart/{*}varyColors").get("val"), "0")
        from word_refresh import chart_layout
        chart.find(".//{*}lineChart/{*}varyColors").set("val", "1")
        edit("line.docx", "varied.docx", **{"word/charts/chart1.xml": chart})
        with ZipFile("line.docx") as before, ZipFile("varied.docx") as after:
            self.assertNotEqual(chart_layout(before), chart_layout(after))
        for key in ("title", "legend"):
            self.assertEqual(chart.find(".//{*}"+key+"/{*}overlay").get("val"), "0")
        for key in ("dispRSqr", "dispEq"):
            self.assertEqual(chart.find(".//{*}trendline/{*}"+key).get("val"), "0")
        for key in ("catAx", "valAx"):
            self.assertEqual(chart.find(".//{*}"+key+"/{*}delete").get("val"), "0")
        self.assertEqual(chart.find(".//{*}ser/{*}smooth").get("val"), "0")
        self.assertEqual(chart.find(".//{*}trendlineType").get("val"), "linear")
        self.assertIsNotNone(chart.find(".//{*}valAx/{*}minorGridlines"))
        self.valid("line.docx")
        for bad in (dict(series={"n": [0, -1]}), dict(series={"n": [0, 0]}), dict(linear_trend="份数"),
                    dict(series={"n": [1,2], "m": [0,1]})):
            path.write_text(json.dumps({**data, **bad}), encoding="utf-8")
            native("chart", "in.docx", "fail.docx", 1, path, fail=True)

    def test_chart_elements_keep_workbook_and_data(self):
        path = Path("series.json")
        path.write_text(json.dumps(dict(type="column", title="初稿", categories=["一","二","三"],
                                        series={"甲": [4, 5, 6], "乙": [7, 0, 8]})), encoding="utf-8")
        native("chart", "in.docx", "chart.docx", 1, path)
        info, = cli("chart_format", "list", "chart.docx")
        self.assertEqual(info["series"], ["甲", "乙"])
        name = info["chart"]
        def apply_chart(src, dst, *flags, fail=False):
            return cli("chart_format", "edit", src, dst, name, *flags, fail=fail)
        apply_chart("chart.docx", "result.docx", "--labels", "center", "--table", "keys", "--legend", "top",
                    "--title", "结果", "--grid", "minor-vertical", "--series", "甲", "--trend", "moving-average",
                    "--period", 2, "--outline", "00B050")
        with ZipFile("chart.docx") as old, ZipFile("result.docx") as new:
            self.assertEqual(set(old.namelist()), set(new.namelist()))
            self.assertEqual([n for n in new.namelist() if old.read(n) != new.read(n)], [name])
        root = tree("result.docx", name)
        self.assertEqual(root.findtext(".//{*}title//{*}t"), "结果")
        self.assertEqual(root.find(".//{*}period").get("val"), "2")
        self.assertEqual(root.find(".//{*}showKeys").get("val"), "1")
        self.assertIsNotNone(root.find(".//{*}catAx/{*}minorGridlines"))
        self.valid("result.docx")
        apply_chart("chart.docx", "hidden.docx", "--hide-axis", "left")
        self.assertEqual(tree("hidden.docx", name).find(".//{*}valAx/{*}delete").get("val"), "1")
        apply_chart("hidden.docx", "visible.docx", "--show-axis", "left")
        self.assertEqual(ET.tostring(tree("visible.docx", name)), ET.tostring(tree("chart.docx", name)))
        apply_chart("chart.docx", "fail.docx", "--hide-axis", "left", "--show-axis", "left", fail=True)
        apply_chart("chart.docx", "fail.docx", "--hide-axis", "right", fail=True)
        for flags in (("--series", "乙", "--trend", "exponential"), ("--series", "不存在", "--outline", "112233"),
                      ("--series", "甲", "--trend", "moving-average", "--period", 3), ("--high-low-lines",)):
            apply_chart("chart.docx", "fail.docx", *flags, fail=True)
        apply_chart("result.docx", "fail.docx", "--series", "甲", "--trend", "linear", fail=True)

    def test_print_lines_theme_colors_and_point_guards(self):
        from chart_format import A, C
        name = "word/charts/chart1.xml"
        path = Path("graph.json")
        path.write_text(json.dumps(dict(type="line", title="Model", categories=["A", "B"],
                                        series={"Signal": [12, 15], "Limit": [14, 14]})))
        native("chart", "in.docx", "chart.docx", 1, path)
        def apply(src, dest, *args, fail=False):
            return cli("chart_format", "edit", src, dest, name, *args, fail=fail)
        apply("chart.docx", "gray.docx", "--monochrome", "dk1", "--series", "Limit", "--dash", "dash",
              "--line-pt", "1.5", "--grid", "major-horizontal", "--grid-color", "B6CBCE")
        doc = tree("gray.docx", name)
        strokes = [s.find(C+"spPr/"+A+"ln") for s in doc.iter(C+"ser")]
        fills = [s.find(A+"solidFill/"+A+"schemeClr") for s in strokes]
        self.assertEqual([s.get("val") for s in fills], ["dk1", "dk1"])
        self.assertLess(int(fills[0].find(A+"lumOff").get("val")), int(fills[1].find(A+"lumOff").get("val")))
        self.assertEqual((strokes[1].find(A+"prstDash").get("val"), strokes[1].get("w")), ("dash", "19050"))
        self.assertIsNone(strokes[0].find(A+"prstDash"))
        self.assertEqual(doc.find(".//"+C+"majorGridlines//"+A+"srgbClr").get("val"), "B6CBCE")
        apply("gray.docx", "tinted.docx", "--series", "Limit", "--outline", "334455", "--dash", "dot")
        with ZipFile("chart.docx") as before, ZipFile("tinted.docx") as after:
            self.assertEqual([k for k in before.namelist() if before.read(k) != after.read(k)], [name])
        self.valid("gray.docx")
        self.valid("tinted.docx")
        for args in [["--line-pt", "1.5"], ["--series", "Limit", "--line-pt", "0"], ["--grid-color", "ABACAD"],
                     ["--reset-series", "--monochrome", "dk1"], ["--monochrome", "accent7"]]:
            apply("chart.docx", "fail.docx", *args, fail=True)
        change("chart.docx", "point.docx", lambda r: ET.SubElement(next(r.iter(C+"ser")), C+"dPt"), name)
        apply("point.docx", "fail.docx", "--monochrome", "accent5", fail=True)

    def test_switch_chart_rows_columns_and_change_value(self):
        path = Path("quarterly.json")
        path.write_text(json.dumps(dict(type="column", title="季度", categories=["甲地", "乙地", "丙地"],
                                         series={"春": [4, -5, 6], "夏": [7, 0, 8.5]})), encoding="utf-8")
        native("chart", "in.docx", "chart.docx", 1, path)
        info, = cli("chart_format", "list", "chart.docx")
        part = info["chart"]
        cli("chart_format", "switch", "chart.docx", "rows.docx", part)
        with ZipFile("chart.docx") as z, ZipFile("rows.docx") as after:
            self.assertEqual(z.namelist(), after.namelist())
            self.assertEqual([p for p in z.namelist() if z.read(p) != after.read(p)], [part])
        rotated, = cli("chart_format", "list", "rows.docx")
        self.assertEqual(rotated["series"], ["甲地", "乙地", "丙地"])
        self.assertEqual(rotated["ranges"][-3:], ["Data!$A$4", "Data!$B$1:$C$1", "Data!$B$4:$C$4"])
        def values(name):
            return [[float(v.text) for v in n.iter("{*}v")] for n in tree(name, part).iter("{*}val")]
        self.assertEqual(values("rows.docx"), [[4, 7], [-5, 0], [6, 8.5]])
        self.valid("rows.docx")
        cli("chart_format", "switch", "rows.docx", "columns.docx", part)
        self.assertEqual(cli("chart_format", "list", "columns.docx"), [info])
        self.assertEqual(values("columns.docx"), values("chart.docx"))
        cli("chart_edit", "set", "rows.docx", "changed.docx", part, "Data!C3", 9)
        self.assertEqual(values("changed.docx"), [[4, 7], [-5, 9], [6, 8.5]])
        cli("chart_format", "switch", "changed.docx", "again.docx", part)
        self.assertEqual(values("again.docx"), [[4, -5, 6], [7, 9, 8.5]])
        self.valid("again.docx")
        def gap(root):
            root.find(".//{*}cat//{*}f").text = "Data!$A$3:$A$4"
        change("chart.docx", "gap.docx", gap, part)
        cli("chart_format", "switch", "gap.docx", "fail.docx", part, fail=True)
        cli("chart_format", "edit", "chart.docx", "trend.docx", part, "--series", "春", "--trend", "linear")
        cli("chart_format", "switch", "trend.docx", "fail.docx", part, fail=True)
        self.assertFalse(Path("fail.docx").exists())

    def test_note_styles_and_links_are_local(self):
        from docx.enum.style import WD_STYLE_TYPE
        from package_io import RID
        doc = Document("in.docx")
        for name, role in (("Footnote Text", WD_STYLE_TYPE.PARAGRAPH), ("Footnote Reference", WD_STYLE_TYPE.CHARACTER)):
            style = doc.styles.add_style(name, role)
            style.element.set(W+"styleId", "Local"+name.split()[-1])
        doc.save("custom.docx")
        options = ["--link-text", "试验记录", "--url", "https://example.org/record"]
        native("note", "custom.docx", "cite.docx", 2, "研究", "参阅《试验记录》第三页。", *options)
        native("note", "cite.docx", "more.docx", 3, "位置", "试验记录，附录。", *options)
        notes = tree("more.docx", "word/footnotes.xml")
        links = tree("more.docx", "word/_rels/footnotes.xml.rels")
        self.assertEqual({n.get(W+"val") for n in notes.iter(W+"pStyle")}, {"LocalText"})
        self.assertEqual({n.get(W+"val") for n in notes.iter(W+"rStyle")}, {"LocalReference"})
        self.assertEqual([plain(n) for n in notes.iter(W+"hyperlink")], ["试验记录"]*2)
        self.assertEqual({n.get(RID+"id") for n in notes.iter(W+"hyperlink")}, {e.get("Id") for e in links})
        self.assertEqual(len(links), 2)
        self.assertTrue(all(n.get("TargetMode") == "External" and n.get("Target") == options[-1] for n in links))
        self.assertTrue(all(n.get("Target") != options[-1] for n in tree("more.docx", REL)))
        self.assertEqual(ET.tostring(tree("more.docx", "word/styles.xml")), ET.tostring(tree("custom.docx", "word/styles.xml")))
        self.valid("more.docx", "custom.docx")
        native("note", "custom.docx", "fail.docx", 2, "研究", "试验记录 试验记录", *options, fail=True)
        native("note", "custom.docx", "fail.docx", 2, "研究", "试验记录", *options[:-1], "file:///etc", fail=True)

    def test_note_insertion_order(self):
        outputs = []
        for kind in ("footnote", "endnote"):
            flags = ["--kind", kind]
            result = kind+".docx"
            native("note", "in.docx", kind+"1.docx", 4, "第三段", "LAST", *flags)
            native("note", kind+"1.docx", kind+"2.docx", 2, "对象", "FIRST", *flags)
            native("note", kind+"2.docx", kind+"3.docx", 3, "位置", "MIDDLE", *flags)
            info, = native("note", kind+"3.docx", result, 2, 1, "CUSTOM", "--after-ref", "--mark", "♣", *flags)
            self.assertEqual(info[kind], 2)
            refs = list(tree(result).iter(W+kind+"Reference"))
            notes = tree(result, "word/"+kind+"s.xml")
            rows = [n for n in notes if n.get(W+"type", "normal") == "normal"]
            self.assertEqual([ref.get(W+"id") for ref in refs], ["1", "2", "3", "4"])
            self.assertEqual([n.get(W+"id") for n in rows], ["1", "2", "3", "4"])
            self.assertEqual([plain(n).strip() for n in rows], ["FIRST", "CUSTOM", "MIDDLE", "LAST"])
            self.assertEqual(len(list(notes.iter(W+kind+"Ref"))), 4)
            self.valid(result)
            outputs.append(result)
        if os.environ.get("OFFICE_RENDER") == "1":
            office = shutil.which("libreoffice") or shutil.which("soffice")
            self.assertTrue(office and shutil.which("pdftotext"))
            profile = (Path.cwd()/"profile").as_uri()
            subprocess.run([office, "-env:UserInstallation="+profile, "--headless", "--convert-to", "pdf", *outputs],
                           check=True, capture_output=True, timeout=60)
            for path in outputs:
                data = subprocess.check_output(["pdftotext", "-layout", Path(path).with_suffix(".pdf"), "-"],
                                               timeout=15, encoding="utf-8")
                self.assertEqual(data.count("♣"), 2, data)
                self.assertRegex(" ".join(data.split()), r"FIRST.*♣ *CUSTOM.*MIDDLE.*LAST")

    def test_equation_prompt(self):
        eq("placeholder", "in.docx", "slot.docx", 2, "对象", "--prompt", "输入公式")
        item, = eq("list", "slot.docx")
        self.assertTrue(item["placeholder"] and item["editable"])
        self.assertEqual(item["text"], "输入公式")
        self.valid("slot.docx")
        eq("placeholder", "slot.docx", "two.docx", 3, "位置")
        self.assertEqual(len({i.get(W+"val") for i in tree("two.docx").iter(W+"id")}), 2)
        eq("convert", "slot.docx", "fail.docx", "--to", "normal", "--all", fail=True)
        eq("placeholder", "in.docx", "fail.docx", 2, "对象", "--prompt", "  ", fail=True)
        def lock(root):
            props = next(root.iter(W+"sdtPr"))
            props.insert(1, ET.Element(W+"lock", {W+"val": "sdtContentLocked"}))
        change("slot.docx", "locked.docx", lock)
        self.assertFalse(eq("list", "locked.docx")[0]["editable"])
        if shutil.which("pandoc"):
            eq("replace", "slot.docx", "done.docx", 1, "--expect", "输入公式", "--tex", "x^2")
            self.assertFalse(list(tree("done.docx").iter(W+"sdt")))
            self.assertEqual(eq("list", "done.docx")[0]["text"], "x2")
            self.valid("done.docx")
            eq("replace", "locked.docx", "fail.docx", 1, "--expect", "输入公式", "--tex", "x", fail=True)

    def test_sections_three_zones_and_placeholder_safety(self):
        native("control", "in.docx", "tagged.docx", 2, "研究对象", "subject")
        flags = ["--blank-three", "待填"]
        sec("story", "tagged.docx", "prompt.docx", 1, "header", *flags)
        sec("story", "prompt.docx", "both.docx", 1, "footer", *flags)
        self.valid("both.docx")
        identifiers = []
        for key in (DOC, "word/header1.xml", "word/footer1.xml"):
            root = tree("both.docx", key)
            identifiers.extend(n.get(W+"val") for n in root.iterfind(".//"+W+"sdtPr/"+W+"id"))
        self.assertEqual((len(identifiers), len(set(identifiers))), (7, 7))
        glossary = tree("both.docx", "word/glossary/document.xml")
        self.assertEqual([plain(n) for n in glossary.iter(W+"docPart")], ["待填"]*2)
        sec("story", "both.docx", "fail.docx", 1, "header", *flags, fail=True)
        sec("story", "both.docx", "filled.docx", 1, "header", "--zones", "左", "", "{PAGE}", "--replace")
        current, = sec("list", "filled.docx")
        self.assertEqual(current["stories"]["header.default"]["text"], "左\t\t1")
        self.assertEqual(current["stories"]["footer.default"]["text"], "待填\t待填\t待填")
        self.valid("filled.docx")
        for options in (["--zones", "", "", ""], ["--zones", "Left", "A\tB", "Right"],
                        ["--blank-three", " "], [*flags, "--align", "center"]):
            sec("story", "in.docx", "fail.docx", 1, "footer", *options, fail=True)

    def test_sections_rule_and_header_across_columns(self):
        sec("set", "in.docx", "narrow.docx", 1, "--columns", 2, "--gap-pt", "18")
        sec("story", "narrow.docx", "top.docx", 1, "header", "--zones", "Left", "Middle", "Right")
        sec("rule", "top.docx", "line.docx", 2, "研究对", "--color", "000000", "--thickness-pt", "1")
        self.valid("line.docx")
        part = tree("line.docx", "word/header1.xml")
        self.assertEqual([(t.get(W+"val"), t.get(W+"pos")) for t in part.iter(W+"tab")],
                         [("center", "4320"), ("right", "8640")])
        self.assertEqual([t.get(W+"alignment") for t in part.iter(W+"ptab")], ["center", "right"])
        root = tree("line.docx")
        a, b, c = root.findall(W+"body/"+W+"p")[1:4]
        self.assertEqual([plain(n) for n in [a, b, c]], ["研究对", "", "象为甲组。"])
        self.assertEqual(plain(root), plain(tree("in.docx")))
        self.assertIsNotNone(c.find(W+"r/"+W+"rPr/"+W+"b"))
        rect, = b.iter("{urn:schemas-microsoft-com:vml}rect")
        self.assertEqual(rect.get("style"), "width:207pt;height:1pt")
        self.assertEqual(rect.get("{urn:schemas-microsoft-com:office:office}hr"), "t")
        for opts in (["--color", "bad"], ["--thickness-pt", 0], ["--thickness-pt", 50]):
            sec("rule", "in.docx", "fail.docx", 2, "研究", *opts, fail=True)
        if os.environ.get("OFFICE_RENDER") == "1":
            office = shutil.which("libreoffice") or shutil.which("soffice")
            subprocess.run([office, "-env:UserInstallation="+(Path.cwd()/"running").as_uri(), "--headless",
                            "--convert-to", "pdf", "line.docx"], check=True, capture_output=True, timeout=60)
            bbox = subprocess.check_output(["pdftotext", "-bbox", "-f", "1", "-l", "1", "line.pdf", "-"], timeout=15)
            labels = {w.text: (float(w.get("xMin")), float(w.get("xMax"))) for w in ET.fromstring(bbox).iter("{*}word")}
            self.assertAlmostEqual(labels["Left"][0], 90, delta=1)
            self.assertAlmostEqual(sum(labels["Middle"])/2, 306, delta=1)
            self.assertAlmostEqual(labels["Right"][1], 522, delta=1)
            self.assertTrue(any(abs(max(run)-414) < 3 for run in rule_runs("line.pdf", 1, 400)))

    def test_sections_linked_text_and_numbering(self):
        sec("story", "in.docx", "common.docx", 1, "header", "--text", "起始章")
        sec("set", "common.docx", "front.docx", 1, "--number", "lowerRoman", "--start", 3)
        sec("split", "front.docx", "two.docx", 1)
        sec("split", "two.docx", "three.docx", 3, "--type", "oddPage")
        items = sec("list", "three.docx")
        self.assertEqual([s["ends_at"] for s in items], [1, 3, None])
        self.assertEqual([s["start"] for s in items], ["3", None, None])
        self.assertEqual(items[-1]["start_type"], "oddPage")
        self.assertEqual([s["stories"]["header.default"]["from_section"] for s in items], [1, 1, 1])
        sec("set", "three.docx", "main.docx", 2, "--number", "decimal", "--start", 1, "--paper", "a4",
            "--orientation", "landscape", "--different-first")
        sec("story", "main.docx", "body.docx", 2, "header", "--text", "中段", "--align", "center", "--replace")
        sec("story", "body.docx", "num.docx", 2, "footer", "--text", "第 {PAGE} 页 / 共 {NUMPAGES} 页")
        sec("story", "num.docx", "first.docx", 2, "header", "--variant", "first", "--text", "中段首页")
        sec("even-odd", "first.docx", "duplex.docx", "on")
        sec("story", "duplex.docx", "done.docx", 2, "header", "--variant", "even", "--text", "偶数页")
        items = sec("list", "done.docx")
        self.assertEqual([i["number"] for i in items], ["lowerRoman", "decimal", "lowerRoman"])
        self.assertEqual([i["orientation"] for i in items], ["portrait", "landscape", "portrait"])
        self.assertTrue(all(s["even_odd"] for s in items))
        self.assertEqual([s["different_first"] for s in items], [False, True, False])
        first, body, last = [s["stories"] for s in items]
        self.assertEqual([s["header.default"]["text"] for s in (first, body, last)], ["起始章", "中段", "起始章"])
        self.assertEqual(first["header.default"]["uses"], 2)
        flags = [1, "起始章", "新章", "--plain", "--part", first["header.default"]["part"]]
        review("replace", "done.docx", "fail.docx", *flags, fail=True)
        review("replace", "done.docx", "all.docx", *flags, "--all-linked")
        self.assertEqual([s["stories"]["header.default"]["text"] for s in sec("list", "all.docx")],
                         ["新章", "中段", "新章"])
        sec("story", "done.docx", "isolated.docx", 1, "header", "--detach")
        first_part = sec("list", "isolated.docx")[0]["stories"]["header.default"]["part"]
        review("replace", "isolated.docx", "single.docx", *flags[:-1], first_part)
        self.assertEqual([s["stories"]["header.default"]["text"] for s in sec("list", "single.docx")],
                         ["新章", "中段", "起始章"])
        self.valid("single.docx")
        self.assertEqual(body["header.first"]["text"], "中段首页")
        self.assertEqual(body["header.even"]["text"], "偶数页")
        self.assertNotIn("footer.default", first)
        self.assertFalse(last["footer.default"]["fields"])
        self.assertEqual(body["footer.default"]["fields"], ["PAGE", "NUMPAGES"])
        self.assertEqual(plain(tree("in.docx")), plain(tree("done.docx")))
        self.valid("done.docx")
        sec("story", "done.docx", "linked.docx", 2, "header", "--link")
        self.assertEqual(sec("list", "linked.docx")[1]["stories"]["header.default"]["from_section"], 1)
        with ZipFile("linked.docx") as z:
            self.assertNotIn(body["header.default"]["part"], z.namelist())
        sec("story", "linked.docx", "own.docx", 2, "header", "--detach")
        own = sec("list", "own.docx")[1]["stories"]["header.default"]
        self.assertEqual(own["text"], "起始章")
        self.assertNotEqual(first["header.default"]["part"], own["part"])
        self.valid("own.docx")

    def test_sections_bounds_and_protection(self):
        sec("story", "in.docx", "header.docx", 1, "header", "--text", "需要保留")
        sec("split", "header.docx", "two.docx", 1)
        sec("story", "two.docx", "fail.docx", 1, "header", "--text", "不能覆盖", fail=True)
        sec("story", "two.docx", "fail.docx", 1, "header", "--link", fail=True)
        sec("story", "two.docx", "fail.docx", 2, "header", "--variant", "even", "--text", "标题", fail=True)
        sec("story", "two.docx", "fail.docx", 2, "footer", "--text", "{INCLUDETEXT}", fail=True)
        sec("split", "two.docx", "fail.docx", 1, fail=True)
        sec("split", "two.docx", "fail.docx", 5, fail=True)
        sec("set", "two.docx", "fail.docx", 0, "--type", "nextPage", fail=True)
        sec("set", "two.docx", "fail.docx", 2, "--start", -1, fail=True)
        sec("set", "in.docx", "in.docx", 1, "--start", 1, fail=True)
        sec("story", "two.docx", "clear.docx", 1, "header", "--clear")
        self.assertEqual([s["stories"]["header.default"]["text"] for s in sec("list", "clear.docx")], ["", "需要保留"])
        sec("story", "two.docx", "clear-all.docx", 1, "header", "--clear", "--follow")
        self.assertEqual([s["stories"]["header.default"]["text"] for s in sec("list", "clear-all.docx")], ["", ""])
        self.valid("clear-all.docx")
        review("insert", "in.docx", "tracked.docx", 2, "对象", "甲", "--author", "审阅者", "--enable-tracking")
        sec("story", "tracked.docx", "fail.docx", 1, "header", "--clear", fail=True)
        sec("break", "in.docx", "blank.docx", 2, "对象", "--blank")
        self.assertEqual([br.get(W+"type") for br in tree("blank.docx").iter(W+"br")], ["page", "page"])
        self.assertEqual(plain(tree("blank.docx")), plain(tree("in.docx")))
        self.valid("blank.docx")

    def test_section_columns_and_line_number_scope(self):
        sec("split", "in.docx", "two.docx", 1)
        opts = ("--columns", 2, "--gap-pt", "18.5", "--line-numbers", "continuous")
        sec("set", "two.docx", "journal.docx", 2, *opts)
        one, two = sec("list", "journal.docx")
        self.assertEqual((one["columns"], one["line_numbers"]), (1, None))
        self.assertEqual((two["columns"], two["line_numbers"]), (2, "continuous"))
        cols = list(tree("journal.docx").iter(W+"cols"))[-1]
        self.assertEqual(cols.get(W+"space"), "370")
        sec("set", "journal.docx", "unlined.docx", 2, "--line-numbers", "off")
        self.assertFalse(list(tree("unlined.docx").iter(W+"lnNumType")))
        self.assertEqual(sec("list", "unlined.docx")[1]["columns"], 2)
        self.valid("journal.docx", "two.docx")
        for flags in (("--columns", 0), ("--columns", 2, "--gap-pt", 490),
                      ("--gap-pt", 12), ("--columns", 1, "--gap-pt", 12)):
            sec("set", "two.docx", "fail.docx", 2, *flags, fail=True)

    def test_manual_contents_and_guarded_removal(self):
        from review import text
        sec("story", "in.docx", "head.docx", 1, "header", "--blank-three", "待填")
        cli("contents", "manual", "head.docx", "manual.docx", 1)
        self.valid("manual.docx")
        info, = cli("contents", "list", "manual.docx")
        self.assertEqual(info, dict(index=1, start=1, end=2, code="MANUAL"))
        block = next(tree("manual.docx").iter(W+"sdtContent"))
        self.assertEqual([text(p) for p in block], ["目录", "第 1 级标题\t…"])
        self.assertEqual(len(list(tree("manual.docx", "word/glossary/document.xml").iter(W+"docPart"))), 3)
        ids = [e.get(W+"val") for name in (DOC, "word/header1.xml")
               for e in tree("manual.docx", name).iterfind(".//"+W+"sdtPr/"+W+"id")]
        self.assertEqual((len(ids), len(set(ids))), (6, 6))
        self.assertFalse(list(block.iter(W+"fldSimple", W+"fldChar", W+"hyperlink")))
        cli("contents", "add", "manual.docx", "fail.docx", 8, fail=True)
        def extra(root):
            p = next(root.iter(W+"sdtContent"))[-1]
            ET.SubElement(ET.SubElement(p, W+"r"), W+"t").text = "Keep"
        change("manual.docx", "extra.docx", extra)
        cli("contents", "remove", "extra.docx", "fail.docx", fail=True)
        cli("contents", "remove", "manual.docx", "removed.docx")
        self.assertEqual(ET.tostring(tree("removed.docx")), ET.tostring(tree("head.docx")))
        data = Path("entries.json")
        data.write_text(json.dumps([[1, "前言", "iv"], [2, "仪器说明", 7]]), encoding="utf-8")
        cli("contents", "manual", "in.docx", "custom.docx", 1, "--entries", data, "--title", "说明")
        rows = next(tree("custom.docx").iter(W+"sdtContent"))
        self.assertEqual([text(p) for p in rows], ["说明", "前言\tiv", "仪器说明\t7"])
        self.assertFalse(list(rows.iter(W+"showingPlcHdr")))
        self.valid("custom.docx")
        for bad in ([], [[0, "Title", 1]], [[1, "Title", ""]], [[2, "First\nSecond", "i"]]):
            data.write_text(json.dumps(bad), encoding="utf-8")
            cli("contents", "manual", "in.docx", "fail.docx", 1, "--entries", data, fail=True)

    def test_contents_bookmarks_and_page_references(self):
        native("bookmark", "in.docx", "book.docx", 2, "研究对象", "design")
        native("bookmark", "book.docx", "fail.docx", 2, "对象", "Design", fail=True)
        native("reference", "book.docx", "fail.docx", 2, "对象", "design", fail=True)
        native("reference", "book.docx", "ref.docx", 3, "位置", "design")
        native("reference", "ref.docx", "page.docx", 4, "正文", "design", "--page")
        refs = list(tree("page.docx").iter(W+"fldSimple"))
        self.assertEqual([f.get(W+"instr").strip().split()[0] for f in refs], ["REF", "PAGEREF"])
        self.assertEqual(plain(refs[0]), "研究对象")
        self.assertFalse(plain(refs[1]))
        self.valid("page.docx")
        original = Path("page.docx").read_bytes()
        info, = cli("contents", "add", "page.docx", "toc.docx", 1)
        self.assertEqual(info["entries"], 2)
        toc, = cli("contents", "list", "toc.docx")
        self.assertEqual((toc["start"], toc["end"]), (2, 3))
        control = next(tree("toc.docx").iter(W+"sdtContent"))
        self.assertEqual([plain(p) for p in control.iter(W+"p")], ["目录", "第一章 研究设计", "参考文献"])
        self.assertEqual(len(list(control.iter(W+"hyperlink"))), 2)
        self.valid("toc.docx")
        cli("contents", "add", "toc.docx", "fail.docx", 1, fail=True)
        cli("contents", "remove", "toc.docx", "fail.docx", "--index", 2, fail=True)
        cli("contents", "remove", "toc.docx", "removed.docx")
        self.assertEqual(plain(tree("removed.docx")), plain(tree("page.docx")))
        self.assertEqual(len(list(tree("removed.docx").iter(W+"fldSimple"))), 2)
        self.assertEqual(Path("page.docx").read_bytes(), original)
        self.valid("removed.docx")
        # A title and a table of contents may immediately precede a section break.
        def extra(root):
            pp = next(root.iter(W+"sdtContent")).find(W+"p/"+W+"pPr")
            ET.SubElement(pp, W+"sectPr")
        change("toc.docx", "boundary.docx", extra)
        cli("contents", "remove", "boundary.docx", "fail.docx", fail=True)
        def non_title(root):
            p = next(root.iter(W+"sdtContent"))[0]
            p.find(W+"pPr/"+W+"pStyle").set(W+"val", "Normal")
        change("toc.docx", "mixed.docx", non_title)
        cli("contents", "remove", "mixed.docx", "fail.docx", fail=True)
        def corrupt(root):
            code = list(root.iter(W+"instrText"))[1]
            code.text = " PAG"
            code.addnext(ET.Element(W+"instrText"))
            code.getnext().text = "EREF Gone "
            end = list(root.iter(W+"fldChar"))[-1]
            end.getparent().remove(end)
        change("toc.docx", "broken.docx", corrupt)
        reasons = {e[1] for e in audit(Path("broken.docx"), self.schemas)[0]}
        self.assertTrue({"unresolved bookmark", "unterminated field"} <= reasons)
        cli("contents", "remove", "broken.docx", "fail.docx", fail=True)

    def test_bibliography_stays_in_document(self):
        from citations import B
        from format_checks import fields
        from word_refresh import preflight
        part = "customXml/item1.xml"
        def source(root):
            item = ET.SubElement(root, B+"Source")
            for key, value in (("Tag", "Sample2026"), ("SourceType", "Book"), ("Title", "合成资料"),
                               ("Year", "2026"), ("Publisher", "测试出版社")):
                ET.SubElement(item, B+key).text = value
        change("in.docx", "book.docx", source, part)
        row, = cli("citations", "list", "book.docx")
        self.assertEqual([row[x] for x in ("tag", "title", "year")], ["Sample2026", "合成资料", "2026"])
        cli("citations", "cite", "book.docx", "fail.docx", "Unknown", "--before", 2, fail=True)
        cli("citations", "add", "book.docx", "insert.docx", "--paragraph", 2, "--match", "究对")
        paragraphs = tree("insert.docx").findall(W+"body/"+W+"p")
        self.assertEqual([plain(p) for p in paragraphs[1:4]], ["研究对", "", "象为甲组。"])
        self.assertIsNotNone(paragraphs[1].findall(W+"r")[-1].find(W+"rPr/"+W+"b"))
        self.assertIsNotNone(paragraphs[3].find(W+"r/"+W+"rPr/"+W+"b"))
        self.assertEqual([f.kind for f in fields(paragraphs[2])], ["BIBLIOGRAPHY"])
        self.valid("insert.docx", "book.docx")
        cli("citations", "add", "book.docx", "end.docx", "--paragraph", 2, "--match", "为甲组。")
        self.assertEqual([plain(p) for p in tree("end.docx").findall(W+"body/"+W+"p")[1:4]],
                         ["研究对象为甲组。", "", "可供替换的位置"])
        native("list", "book.docx", "listed.docx", 2, "decimal")
        cli("citations", "add", "listed.docx", "fail.docx", "--paragraph", 2, "--match", "研究", fail=True)
        cli("citations", "cite", "book.docx", "cited.docx", "Sample2026",
            "--paragraph", 3, "--match", "位置", "--after")
        cli("citations", "add", "cited.docx", "refs.docx", "--title", "相关研究")
        self.assertEqual([f.code for f in fields(tree("refs.docx"))], ["CITATION Sample2026", "BIBLIOGRAPHY"])
        self.assertEqual(plain(tree("refs.docx")), plain(tree("in.docx"))+"相关研究")
        with ZipFile("refs.docx") as z:
            self.assertEqual(preflight(z)["CITATION"], 1)
        cli("citations", "add", "refs.docx", "fail.docx", fail=True)
        cli("citations", "style", "refs.docx", "ieee.docx", "IEEE")
        with ZipFile("refs.docx") as old, ZipFile("ieee.docx") as new:
            self.assertEqual([n for n in new.namelist() if new.read(n) != old.read(n)], [part])
        self.assertEqual(tree("ieee.docx", part).get("StyleName"), "IEEE")
        self.valid("refs.docx", "book.docx")
        self.valid("ieee.docx", "refs.docx")
        def ambiguous(root):
            source(root)
            root[-1][0].text = "sample2026"
        change("book.docx", "dup.docx", ambiguous, part)
        self.assertIn("ambiguous", cli("citations", "list", "dup.docx", fail=True))
        for i, value in enumerate(("https://example.org/bib.xsl", "../local.xsl", r"\\share\malformed.xsl")):
            path = f"bad{i}.docx"
            change("refs.docx", path, lambda root: root.set("SelectedStyle", value), part)
            with ZipFile(path) as z, self.assertRaisesRegex(ValueError, "local bibliography"):
                preflight(z)
        def missing(root):
            root[0][0].text = "Old"
        change("refs.docx", "missing.docx", missing, part)
        with ZipFile("missing.docx") as z, self.assertRaisesRegex(ValueError, "missing"):
            preflight(z)

    def test_word_refresh_counts_tables_outside_bibliography(self):
        from sections import field_runs
        from word_refresh import signature

        def specimen(name, where, code="BIBLIOGRAPHY"):
            root = tree("in.docx")
            section = root.find(W+"body/"+W+"sectPr")
            start, end = ET.Element(W+"p"), ET.Element(W+"p")
            runs = field_runs(code)
            start.extend(runs[:3])
            end.extend(runs[3:])
            section.addprevious(start)
            section.addprevious(end)
            if where:
                table = ET.Element(W+"tbl")
                row = ET.SubElement(table, W+"tr")
                for value in ("[1]", "" if where == "empty" else "合成资料"):
                    p = ET.SubElement(ET.SubElement(row, W+"tc"), W+"p")
                    ET.SubElement(ET.SubElement(p, W+"r"), W+"t").text = value
                (section if where == "body" else end).addprevious(table)
            edit("in.docx", name, **{DOC: root})
            with ZipFile(name) as z:
                return signature(z)

        original = specimen("original.docx", None)
        self.assertEqual(specimen("numbered.docx", "inside"), original)
        self.assertEqual(specimen("body.docx", "body")[1][W+"tbl"], original[1][W+"tbl"]+1)
        self.assertEqual(specimen("other.docx", "inside", "TOC")[1][W+"tbl"], original[1][W+"tbl"]+1)
        with self.assertRaisesRegex(ValueError, "bibliography table"):
            specimen("empty.docx", "empty")

    def test_word_refresh_only_closes_its_private_copy(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from word_refresh import opened

        work, updated, other = map(Path, ("working.docx", "updated.docx", "other.docx"))
        for p in (work, updated, other):
            p.write_bytes(b"sample")
        doc = SimpleNamespace(FullName=str(work), ReadOnly=False, Close=Mock())
        documents = SimpleNamespace(Count=0, Open=Mock())
        def launch(*args, **kwargs):
            documents.Count = 1
            return doc
        documents.Open.side_effect = launch
        word = SimpleNamespace(Visible=True, Documents=documents)
        for visible, count in [(True, 0), (False, 1)]:
            word.Visible, documents.Count = visible, count
            with self.assertRaisesRegex(ValueError, "became busy"), opened(word, work, False):
                self.fail("entered a busy instance")
        documents.Open.assert_not_called()
        for before, after, count, visible in [(other, work, 1, False), (work, other, 1, False),
                                              (work, work, 2, False), (work, work, 1, True)]:
            doc.FullName, documents.Count, word.Visible = str(before), 0, False
            with self.assertRaisesRegex(ValueError, "unexpected"), opened(word, work, False, saved_as=updated):
                self.assertEqual(before, work)
                doc.FullName, documents.Count, word.Visible = str(after), count, visible
        doc.Close.assert_not_called()
        doc.FullName, documents.Count, word.Visible = str(work), 0, False
        with opened(word, work, False, saved_as=updated):
            doc.FullName = str(updated)
        doc.Close.assert_called_once_with(SaveChanges=0)
        self.assertFalse(documents.Open.call_args.kwargs["AddToRecentFiles"])
        self.assertFalse(documents.Open.call_args.kwargs["Visible"])
        self.assertEqual(other.read_bytes(), b"sample")

    def test_word_refresh_never_writes_input_or_existing_output(self):
        from word_refresh import preflight
        cli("word_refresh", "in.docx", "in.docx", "--toc", fail=True)
        Path("existing.pdf").write_bytes(b"old")
        cli("word_refresh", "in.docx", "fail.docx", "--pdf", "existing.pdf", fail=True)
        self.assertEqual(Path("existing.pdf").read_bytes(), b"old")
        cli("contents", "add", "in.docx", "toc.docx", 1)
        with ZipFile("toc.docx") as z:
            self.assertEqual(preflight(z)["PAGEREF"], 2)
        def lock(root):
            next(root.iter(W+"fldChar")).set(W+"fldLock", "true")
        change("toc.docx", "locked.docx", lock)
        self.assertIn("locked field", cli("word_refresh", "locked.docx", "fail.docx", "--toc", fail=True))
        def foreign(root):
            next(root.iter(W+"instrText")).text = " INCLUDETEXT other.docx "
        change("toc.docx", "foreign.docx", foreign)
        self.assertIn("unsupported field", cli("word_refresh", "foreign.docx", "fail.docx", "--toc", fail=True))
        edit("in.docx", "active.docx", **{"word/vbaProject.bin": b"invalid"})
        self.assertIn("binary parts", cli("word_refresh", "active.docx", "fail.docx", fail=True))
        edit("in.docx", "signed.docx", **{"_xmlsignatures/sig1.xml": b"<Signature/>"})
        self.assertIn("signed", cli("word_refresh", "signed.docx", "fail.docx", fail=True))
        if sys.platform != "win32":
            self.assertIn("Windows", cli("word_refresh", "toc.docx", "fail.docx", "--toc", fail=True))

    def test_insert_edit_and_locate_text_box(self):
        from drawing_layout import WP
        from drawings import V, WPS
        dims = ["--x-pt", 100, "--y-pt", 120, "--width-pt", 180, "--height-pt", 130]
        cli("drawings", "insert", "in.docx", "box.docx", 3, "textbox", "--name", "旁注",
            "--text", "测试 123\n第二行", "--text-direction", "east-asian", *dims)
        box, = cli("drawings", "list", "box.docx")
        self.assertEqual((box["points"], box["text_direction"], box["paragraph"]), ([180, 130], "eaVert", 3))
        self.assertTrue(box["editable"] and box["fallback"])
        self.valid("box.docx")
        info = review("inspect", "box.docx", "--part", DOC)
        primary, fallback = [row for row in info if row.get("branch") and row["pieces"][0]["text"] == "测试 123"]
        self.assertEqual([primary["branch"], fallback["branch"]], ["Choice", "Fallback"])
        index = primary["paragraph"]
        review("replace", "box.docx", "both.docx", index, "123", "456", "--plain")
        for pos in (index, fallback["paragraph"]):
            row, = review("inspect", "both.docx", "--paragraph", pos, "--original", "box.docx",
                          "--expect-text", "测试 456")
            self.assertEqual(row["checked_neighbors"], [pos+1])
        self.assertEqual([plain(p) for p in tree("both.docx").iter(W+"txbxContent")], ["测试 456第二行"]*2)
        review("format", "both.docx", "ink.docx", index, "456", "--bold")
        self.assertEqual([plain(k.getparent().getparent()) for k in tree("ink.docx").iter(W+"b")
                          if next(k.iterancestors(W+"txbxContent"), None) is not None], ["456"]*2)
        self.valid("ink.docx")
        review("replace", "box.docx", "fail.docx", fallback["paragraph"], "123", "456", "--plain", fail=True)
        review("replace", "box.docx", "fail.docx", index, "123", "456", "--author", "审阅者", fail=True)
        def stale(root):
            next(next(root.iter(V+"textbox")).iter(W+"t")).text = "内容不同"
        change("box.docx", "stale.docx", stale)
        review("replace", "stale.docx", "fail.docx", index, "123", "456", "--plain", fail=True)
        cli("drawings", "style", "box.docx", "up.docx", 1, "--expect", "旁注", "--text-position", "middle",
            "--text-direction", "up", "--outline", "0070C0", "--outline-pt", 2)
        root = tree("up.docx")
        body = next(root.iter(WPS+"bodyPr"))
        self.assertEqual((body.get("vert"), body.get("anchor"), body.get("rot")), ("vert270", "ctr", "0"))
        self.assertEqual([plain(p) for p in root.iter(W+"txbxContent")], ["测试 123第二行"]*2)
        self.assertEqual(next(root.iter(V+"rect")).get("strokecolor"), "#0070C0")
        self.valid("up.docx")
        idx = next(i for i, p in enumerate(tree("up.docx").iter(W+"p"), 1) if plain(p) == "第三段正文")
        cli("drawings", "insert", "up.docx", "two.docx", idx, "star8", "--name", "标注", *dims)
        cli("drawings", "style", "two.docx", "arrow.docx", 2, "--expect", "标注", "--geometry", "arrow",
            "--fill", "EE0000", "--outline", "none")
        first, second = cli("drawings", "list", "arrow.docx")
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(second["geometry"], "rightArrow")
        self.assertEqual(second["outline"], "none")
        self.assertEqual(len(list(tree("arrow.docx").iter(WP+"anchor"))), 2)
        self.valid("arrow.docx")
        cli("drawings", "style", "box.docx", "fail.docx", 1, "--geometry", "oval", fail=True)
        cli("drawings", "insert", "box.docx", "fail.docx", 2, "textbox", "--name", "旁注", *dims, fail=True)
        cli("drawings", "insert", "in.docx", "fail.docx", 2, "oval", "--name", "图", *dims[:-1], 800, fail=True)

    def test_recolor_respects_picture_brightness_and_contrast(self):
        from drawing_layout import A
        doc = Document("in.docx")
        doc.add_picture(image_fixture(), width=Pt(130))
        doc.save("photo.docx")
        attrs = {"bright": "12000", "contrast": "-15000"}
        def adjusted(root):
            next(root.iter(A+"blip")).insert(0, ET.Element(A+"lum", attrs))
        change("photo.docx", "adjusted.docx", adjusted)
        cli("drawings", "style", "adjusted.docx", "gray.docx", 1, "--recolor", "gray")
        self.assertEqual([dict(v.attrib) for v in tree("gray.docx").iter(A+"lum")], [attrs])
        cli("drawings", "style", "gray.docx", "color.docx", 1, "--recolor", "none")
        self.assertEqual([dict(v.attrib) for v in tree("color.docx").iter(A+"lum")], [attrs])
        self.assertFalse(list(tree("color.docx").iter(A+"grayscl")))
        (item,), = cli("drawings", "style", "gray.docx", "light.docx", 1, "--brightness", 30)
        self.assertEqual(item["picture_color"], [{"lum": {"bright": "30000", "contrast": "-15000"}},
                                                 {"grayscl": {}}])
        (item,), = cli("drawings", "style", "light.docx", "normal.docx", 1, "--brightness", 0, "--contrast", 0)
        self.assertEqual(item["picture_color"], [{"grayscl": {}}])
        cli("drawings", "style", "normal.docx", "washed.docx", 1, "--recolor", "washout")
        (item,), = cli("drawings", "style", "washed.docx", "back.docx", 1, "--recolor", "none")
        self.assertNotIn("picture_color", item)
        for flags in (("--contrast", -101), ("--brightness", 101), ("--recolor", "washout", "--contrast", 10)):
            cli("drawings", "style", "photo.docx", "fail.docx", 1, *flags, fail=True)
        self.valid("light.docx", "photo.docx")
        self.valid("normal.docx", "photo.docx")
        self.valid("gray.docx", "photo.docx")
        self.valid("color.docx", "photo.docx")

    def test_drawing_effects_combine_and_reset(self):
        doc = Document("in.docx")
        doc.add_picture(image_fixture(), width=Pt(180))
        doc.save("photo.docx")
        cli("drawings", "crop", "photo.docx", "square.docx", 1, "--ratio", "1:1")
        (item,), = cli("drawings", "style", "square.docx", "first.docx", 1, "--shadow", "outer-center",
                    "--glow", "accent4", "--glow-pt", 11, "--reflection", "tight",
                    "--outline", "0070C0", "--recolor", "gray")
        self.assertEqual(item["effects"]["glow"]["rad"], "139700")
        self.assertEqual(item["points"], [120, 120])
        (item,), = cli("drawings", "style", "first.docx", "second.docx", 1, "--view", "above",
                    "--bevel", "convex", "--glow-pt", 0, "--soft-edge-pt", 4, "--reflection", "none")
        self.assertEqual(item["camera"], "perspectiveAbove")
        self.assertEqual(list(item["effects"]), ["outerShdw", "softEdge"])
        self.assertEqual(item["outline"], "0070C0")
        self.valid("first.docx", "photo.docx")
        self.valid("second.docx", "photo.docx")
        (cleared,), = cli("drawings", "reset", "second.docx", "cleared.docx", 1)
        self.assertFalse({"outline", "effects", "camera", "bevel"}.intersection(cleared))
        self.assertFalse(cleared["crop"])
        self.assertFalse(list(tree("cleared.docx").iter("{*}grayscl")))
        for path in ("first.docx", "second.docx", "cleared.docx"):
            with ZipFile("photo.docx") as src, ZipFile(path) as dst:
                self.assertEqual([p for p in src.namelist() if src.read(p) != dst.read(p)], [DOC])
        for flags in [("--glow", "accent7", "--glow-pt", 1), ("--glow-pt", 10),
                      ("--soft-edge-pt", -2), ("--text-position", "top"), ("--fill", "EEEEEE")]:
            cli("drawings", "style", "photo.docx", "fail.docx", 1, *flags, fail=True)

    def test_crop_wrap_and_media_preservation(self):
        def draw(*args, **kw):
            return cli("drawings", *args, **kw)
        doc = Document("in.docx")
        doc.add_picture(image_fixture(), width=Pt(180))
        doc.save("photo.docx")
        source = Path("photo.docx").read_bytes()
        item, = draw("list", "photo.docx")
        self.assertEqual(item["points"], [180, 120])
        draw("crop", "photo.docx", "crop.docx", 1, "--ratio", "1:1", "--expect", item["name"])
        result, = draw("list", "crop.docx")
        self.assertEqual(result["points"], [120, 120])
        self.assertEqual(result["crop"], dict(l="16667", r="16667", t="0", b="0"))
        draw("crop", "crop.docx", "fit.docx", 1, "--mode", "fit")
        self.assertEqual(draw("list", "fit.docx")[0]["crop"], dict(l="0", r="0", t="-25000", b="-25000"))
        draw("reset", "fit.docx", "original.docx", 1, "--original-size", "--dpi", 120)
        self.assertEqual(draw("list", "original.docx")[0]["points"], [72, 48])
        draw("alt", "original.docx", "alt.docx", 1, "校园路线图")
        draw("position", "alt.docx", "float.docx", 1, "right", "top")
        draw("wrap", "float.docx", "wrap.docx", 1, "tight", "--outline", "0,0 21600,0 0,21600")
        draw("transform", "wrap.docx", "rotate.docx", 1, "right")
        draw("wrap", "rotate.docx", "inline.docx", 1, "inline")
        result, = draw("list", "inline.docx")
        self.assertEqual((result["alt"], result["rotation"], result["wrap"]), ("校园路线图", 90, "inline"))
        for name in ("crop", "fit", "original", "float", "wrap", "inline"):
            self.valid(name+".docx")
        with ZipFile("photo.docx") as src, ZipFile("inline.docx") as dest:
            self.assertEqual([p for p in src.namelist() if src.read(p) != dest.read(p)], [DOC])
        for flags in (["--ratio", "0:1"], ["--width-pt", 0], ["--height-pt", "nan", "--width-pt", 25],
                      ["--expect", "other"], ["--mode", "uncrop", "--ratio", "4:3"]):
            draw("crop", "photo.docx", "fail.docx", 1, *flags, fail=True)
        draw("wrap", "photo.docx", "fail.docx", 1, "through", "--outline", "1,2 3,4", fail=True)
        draw("reset", "photo.docx", "photo.docx", 1, fail=True)
        draw("arrange", "float.docx", "fail.docx", 1, 1, "--mode", "left", fail=True)
        self.assertEqual(Path("photo.docx").read_bytes(), source)

    def test_sections_misdirected_relationship(self):
        sec("story", "in.docx", "header.docx", 1, "header", "--text", "标题")
        def wrong(root):
            story = next(root.iter(W+"headerReference"))
            story.tag = W+"footerReference"
        change("header.docx", "mismatch.docx", wrong)
        self.assertIn("wrong footer relationship", [e[1] for e in audit(Path("mismatch.docx"), self.schemas)[0]])
        sec("story", "mismatch.docx", "fail.docx", 1, "footer", "--clear", fail=True)

    def test_equation_guard_and_simple_conversion(self):
        def add_math(root):
            obj = ET.SubElement(list(root.iter(W+"p"))[1], M+"oMath")
            ET.SubElement(ET.SubElement(obj, M+"r"), M+"t").text = "a^2+b=c"
        change("in.docx", "linear.docx", add_math)
        eq("convert", "linear.docx", "built.docx", "--to", "professional", "--all")
        self.assertEqual(next(tree("built.docx").iter(M+"sup")).findtext(".//"+M+"t"), "2")
        eq("convert", "built.docx", "flat.docx", "--to", "linear", "--index", 1, "--expect", "a2+b=c")
        self.assertEqual(eq("list", "flat.docx")[0]["text"], "a^2+b=c")
        eq("convert", "flat.docx", "again.docx", "--to", "professional", "--all")
        self.assertEqual(eq("list", "again.docx")[0]["text"], "a2+b=c")
        eq("convert", "built.docx", "fail.docx", "--to", "linear", "--index", 1, "--expect", "stale", fail=True)
        change("linear.docx", "complex.docx", lambda r: setattr(next(r.iter(M+"t")), "text", "x^12"))
        eq("convert", "complex.docx", "fail.docx", "--to", "professional", "--all", fail=True)
        self.valid("again.docx")

    @unittest.skipUnless(shutil.which("pandoc"), "optional Pandoc not available")
    def test_editable_equations(self):
        eq("inline", "in.docx", "inline.docx", 3, "位置", "--tex", r"\frac{a}{b}")
        eq("insert", "inline.docx", "display.docx", 3, "--tex", r"\begin{bmatrix}1&0\\0&1\end{bmatrix}")
        self.assertEqual([(r["paragraph"], r["display"]) for r in eq("list", "display.docx")], [(3,False), (4,True)])
        self.assertEqual(len(list(tree("display.docx").iter(M+"mr"))), 2)
        eq("append", "display.docx", "more.docx", 1, "--expect", "ab", "--tex", r"+\sqrt{x}")
        self.assertEqual(len(list(tree("more.docx").iter(M+"rad"))), 1)
        eq("replace", "display.docx", "replaced.docx", 1, "--expect", "ab", "--tex", r"\bigcup_0^1 x")
        self.assertEqual(len(list(tree("replaced.docx").iter(M+"nary"))), 1)
        self.valid("more.docx")
        self.valid("replaced.docx")
        for n, expr in enumerate((r"\log_3 t", r"\cos^{-1}t", r"\lim_{x\to0} t")):
            path = f"func-{n}.docx"
            eq("insert", "in.docx", path, 3, "--tex", expr)
            func, = tree(path).iter(M+"func")
            self.assertEqual(func.findtext(M+"e/"+M+"r/"+M+"t"), "t")
            self.valid(path)
        eq("insert", "in.docx", "integral.docx", 3, "--tex", r"\int_{}^{} t")
        self.assertFalse(len(next(tree("integral.docx").iter(M+"sub"))))
        eq("insert", "in.docx", "small.docx", 3, "--tex", r"\frac{p}{q}", "--fraction", "small")
        self.assertEqual(next(tree("small.docx").iter(M+"argSz")).get(M+"val"), "-1")
        self.valid("small.docx")
        eq("replace", "display.docx", "fail.docx", 1, "--expect", "xyz", "--tex", "x", fail=True)
        eq("insert", "in.docx", "fail.docx", 3, "--tex", r"\input{other}", fail=True)
        def protect(root):
            obj = next(root.iter(M+"oMath"))
            rev = ET.Element(W+"ins")
            obj.addprevious(rev)
            rev.append(obj)
        change("display.docx", "protected.docx", protect)
        eq("replace", "protected.docx", "fail.docx", 1, "--expect", "ab", "--tex", "x", fail=True)

    def test_only_verified_predictions_are_published(self):
        from hashlib import sha256
        from types import SimpleNamespace
        from probes import run
        src = Path("wordeval/atomic/in.docx")
        src.parent.mkdir(parents=True)
        src.write_bytes(self.baseline)
        args = SimpleNamespace(root=Path("."), out=Path("out"), schemas=None, skill=SKILL)
        args.out.mkdir()
        rows = [dict(track="atomic", line=i, case_id="test"+str(i), input_document="in.docx")
                for i in (10, 11, 109)]
        good = ("review format", [1, "研究", "--bold"], "run", ("研究", {"b": True}))
        wrong = (*good[:3], ("研究", {"i": True}))
        result = run(args, rows, {("atomic", 10): good, ("atomic", 11): wrong,
                                  ("atomic", 109): ("index", [], "desktop", None)})
        self.assertEqual(list(result.values()), ["本地通过", "本地失败", "待桌面刷新"])
        pred = args.out/"atomic/test10/pred.docx"
        self.assertEqual(list(args.out.rglob("*.docx")), [pred])
        log = [json.loads(row) for row in (args.out/"checks.jsonl").read_text(encoding="utf8").splitlines()]
        self.assertEqual(log[0]["sha256"], sha256(pred.read_bytes()).hexdigest())
        self.assertNotIn("sha256", log[1])
        self.assertEqual(src.read_bytes(), self.baseline)

    def test_bounded_word_batch_skips_scored_and_unverified_work(self):
        from hashlib import sha256
        from native_results import batch
        run, out = Path("ready"), Path("batch")
        ids, digests, states = {}, {}, {}
        for i, state in enumerate(("passed", "failed", "error", "missing", "missing", "missing")):
            code = f"case-atomic-{i:012x}"
            ids[code] = ("atomic", i+1)
            states[code] = state
            folder = run/"atomic"/code
            folder.mkdir(parents=True)
            if i == 3:
                (folder/"pending.docx").write_bytes(self.baseline)
                continue
            (folder/"pred.docx").write_bytes(self.baseline)
            digests[code] = sha256(self.baseline).hexdigest()
        with self.assertRaisesRegex(ValueError, "positive"):
            batch(run, out, ids, digests, states, 0)
        with self.assertRaisesRegex(ValueError, "changed"):
            batch(run, out, ids, {**digests, code: "0"*64}, states, 2)
        self.assertFalse(out.exists())
        self.assertEqual(batch(run, out, ids, digests, states, 1), (1, 1))
        first, = out.rglob("*.docx")
        self.assertEqual(first.parent.name, "case-atomic-000000000004")
        with self.assertRaises(FileExistsError):
            batch(run, out, ids, digests, states, 1)
        self.assertEqual(first.read_bytes(), self.baseline)

    def test_history_guides_only_unscored_identical_predictions(self):
        from native_results import history_matches, queue
        ids = {key: ("atomic", i) for i, key in enumerate("abcdef", 1)}
        hashed = {k: "0"*64 for k in "abcde"}
        states = {k: "missing" for k in ids}
        states["e"] = "failed"
        old = [dict(id=k, key="a"+str(i), official=i == 2, s=s, sha256=("1" if i == 2 else "0")*64)
               for i, (k, s) in enumerate(zip("abcd", ("passed", "passed", "failed", "error")), 1)]
        path = Path("prior.jsonl")
        path.write_text("".join(json.dumps(r)+"\n" for r in old), encoding="utf-8")
        history = history_matches(path, ids, hashed)
        self.assertEqual(history, {"c": "failed", "d": "error"})
        self.assertEqual(queue(ids, hashed, states, history, ["A001"]), ["a", "c", "d", "b"])
        history = history_matches(path, ids, hashed, incremental=True)
        self.assertEqual(history, {"a": "passed", "c": "failed", "d": "error"})
        self.assertEqual(queue(ids, hashed, states, history, []), ["c", "d", "b"])
        self.assertEqual(queue(ids, hashed, states, history, ["A001", "A002", "A005"]), ["b", "c", "d"])
        self.assertEqual(states["a"], "missing")
        with self.assertRaises(ValueError):
            queue(ids, hashed, states, history, ["A007"])
        for data in ([*old, old[0]], [{**old[0], "key": "a2"}], [{**old[0], "s": "skipped"}]):
            path.write_text("".join(json.dumps(r)+"\n" for r in data), encoding="utf-8")
            with self.assertRaises(ValueError):
                history_matches(path, ids, hashed)

    def test_refresh_reuse_rejects_changed_or_unverified_files(self):
        from field_probes import previous_refreshes, refresh_or_reuse
        from hashlib import sha256
        from types import SimpleNamespace
        key, case = ("atomic", 109), "test"
        path = Path("history")
        dest = path/"atomic"/case
        dest.mkdir(parents=True)
        args = SimpleNamespace(reuse_refresh=path)
        digest = sha256(self.baseline).hexdigest()
        receipt = dict(id=case, word="16.0.1000", action="--index", input_sha256=digest, result_sha256=digest)
        rows = [dict(case_id=case, track="atomic", line=109)]
        log = path/"refreshed.jsonl"
        log.write_text(json.dumps(receipt), encoding="utf-8")
        prior = previous_refreshes(path, rows)[case]
        query = (args, key, case, Path("in.docx"), Path("."))
        self.assertEqual(refresh_or_reuse(*query, {**prior, "input_sha256": "1"*64}), (None, None))
        (dest/"pred.docx").write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError, "changed desktop"):
            refresh_or_reuse(*query, prior)
        (dest/"pred.docx").write_bytes(self.baseline)
        with self.assertRaisesRegex(KeyError, "INDEX"):
            refresh_or_reuse(*query, prior)
        for bad in ([prior, prior], [{**prior, "action": "--toc"}], [{**prior, "word": ""}]):
            log.write_text("".join(json.dumps(r)+"\n" for r in bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                previous_refreshes(path, rows)

    def test_native_score_preserves_denominator_and_drops_paths(self):
        from native_results import METHOD, TRACKS, combine, compact, summary
        fingerprints = {k: "a"*64 for k in ("wordeval", "evaluation", "evaluate_wordeval.py")}
        release = dict(verified=True, release_id="1.0.0", checked_artifacts=fingerprints)
        version = {"office": {"WINWORD.EXE": {"file_version": "16.0.1.2"}}}
        raw = dict(tracks={}, provenance=dict(release_integrity=release, environment=version))
        states = {}
        checked = {}
        for track, n in TRACKS.items():
            group = {}
            for i in range(n):
                code = f"case-{track}-{i:012x}"
                state = ["passed", "failed", "error"][i] if i < 3 else "missing"
                states[code] = state
                item = dict(state="missing", path="EXCLUDED")
                if state != "missing":
                    checked[code] = f"{i:064x}"
                    item.update(state="present", sha256=checked[code])
                group[code] = dict(methods={METHOD: dict(status=state, details="EXCLUDED")},
                                   artifacts=dict(prediction=item))
            counts = summary(states[k] for k in group)
            raw["tracks"][track] = dict(results=group, methods={METHOD: counts})
        raw["methods"] = {METHOD: summary(states.values())}
        report = compact(raw)
        self.assertNotIn("EXCLUDED", json.dumps(report))
        results = combine(states, checked, [report], fingerprints)
        self.assertEqual(results, states)
        self.assertEqual(summary(results.values()), dict(expected=642, evaluated=6, passed=2, failed=2,
                                                          error=2, missing=636))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            combine(states, checked, [report, report], fingerprints)
        with self.assertRaisesRegex(ValueError, "stale"):
            combine(states, {**checked, next(iter(checked)): "b"*64}, [report], fingerprints)
        raw["methods"][METHOD]["passed"] = 3
        with self.assertRaisesRegex(ValueError, "count mismatch"):
            compact(raw)
        release["verified"] = False
        with self.assertRaisesRegex(ValueError, "unverified"):
            compact(raw)

    def test_no_credit_for_unrun_or_failed_composition(self):
        examples = {k: v for k, v in plans().items() if k in {("atomic", n) for n in (10, 20, 109)}}
        rows = [dict(case_id="one", track="atomic", line=10, keys=["bold"], steps=[10]),
                dict(case_id="combo", track="compositional", line=999, keys=["a", "b"], steps=[10,20]),
                dict(case_id="other", track="atomic", line=248, keys=["picture"], steps=[248])]
        result = list(inventory(rows, examples, {}))
        self.assertEqual([r["编排"] for r in result], ["已编排", "仅有单项编排", "未编排"])
        self.assertEqual([r["实测"] for r in result], ["未运行"]*3)
        self.assertEqual(result[1]["待补"], "缺组合验证")
        index = dict(case_id="index", track="atomic", line=109, keys=["update"], steps=[109])
        pending = next(inventory([index], examples, {("atomic", 109): "待桌面刷新"}))
        self.assertEqual(pending["实测"], "待桌面刷新")
        for status in ("本地通过", "本地失败", "缺少命令"):
            item = next(inventory(rows, examples, {("atomic", 10): status}))
            self.assertEqual((item["编排"], item["实测"]), ("已编排", status))
        doc = defaults(Document())
        doc.add_paragraph("Alpha Target Omega.")
        doc.save("target.docx")
        review("format", "target.docx", "bold.docx", 1, "Target", "--bold")
        verify("target.docx", "bold.docx", "run", ("Target", {"b": True}), [])
        review("format", "bold.docx", "leak.docx", 1, "Omega", "--bold")
        with self.assertRaisesRegex(ValueError, "neighboring"):
            verify("target.docx", "leak.docx", "run", ("Target", {"b": True}), [])


if __name__ == "__main__":
    unittest.main()
