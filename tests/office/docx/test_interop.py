"""Cross-editor regressions expressed as package invariants on local synthetic copies."""
from copy import deepcopy
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from docx import Document
from lxml import etree as ET

from test_docx import DOC, REL, TYPES, W, change, cli, defaults, edit, native, review, save, tree
from review import SPACE
from validate_docx import Schemas, audit


class Interop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schemas = Schemas(Path(os.environ["OFFICE_SCHEMAS"])) if os.environ.get("OFFICE_SCHEMAS") else None

    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.p = Path(work.name)
        doc = defaults(Document())
        for n in range(6):
            doc.add_paragraph(f"数据组 {n+1}")
        self.src = self.p/"in.docx"
        doc.save(self.src)
        self.raw = self.src.read_bytes()

    def tearDown(self):
        self.assertEqual(self.src.read_bytes(), self.raw)

    def test_independent_list_and_explicit_continuation(self):
        first, fresh, more = (self.p/name for name in ("first.docx", "fresh.docx", "more.docx"))
        part = "word/numbering.xml"
        native("list", self.src, first, 1, "decimal", "--through", 2, "--start", 81)
        native("list", first, fresh, 4, "--like", 1, "--through", 5, "--start", 1)
        native("list", fresh, more, 6, "--continue-from", 4)
        ids = [node.get(W+"val") for node in tree(more).iter(W+"numId")]
        self.assertEqual(ids, [ids[0]]*2+[ids[2]]*3)
        self.assertNotEqual(ids[0], ids[2])
        nums = tree(more, part)
        self.assertEqual(ET.tostring(nums), ET.tostring(tree(fresh, part)))
        refs = [next(n for n in nums.findall(W+"num") if n.get(W+"numId") == k) for k in (ids[0], ids[2])]
        abstract = [n.find(W+"abstractNumId").get(W+"val") for n in refs]
        self.assertEqual(len(set(abstract)), 2)
        self.assertEqual([n.find(".//"+W+"startOverride").get(W+"val") for n in refs], ["81", "1"])
        for key in abstract:
            node = next(n for n in nums.findall(W+"abstractNum") if n.get(W+"abstractNumId") == key)
            self.assertEqual(node.find(".//"+W+"numFmt").get(W+"val"), "decimal")
        self.assertEqual(audit(more, self.schemas)[0], [])

    def test_custom_comment_path_point_reply_and_orphan(self):
        name, old = "word/thread/notes.xml", "word/comments.xml"
        marked, source, result = [self.p/name for name in ("marked.docx", "custom.docx", "replied.docx")]
        review("comment", self.src, marked, 1, "数据组", "复核", "--author", "甲")
        links, types = tree(marked, REL), tree(marked, TYPES)
        next(r for r in links if r.get("Type").endswith("/comments")).set("Target", "thread/notes.xml")
        next(n for n in types if n.get("PartName") == "/"+old).set("PartName", "/"+name)
        root = tree(marked)
        for n in list(root.iter(W+"commentRangeStart", W+"commentRangeEnd")):
            n.getparent().remove(n)
        with ZipFile(marked) as z:
            save(z, source, {DOC: root, TYPES: types, REL: links, name: z.read(old)},
                 keep=set(z.namelist())-{old}|{name})
        review("reply", source, result, "0", "已核", "--author", "乙")
        self.assertEqual(review("check", result)[0]["comments"], 2)
        self.assertEqual(audit(result, self.schemas)[0], [])
        self.assertEqual(len([r for r in tree(result, REL) if r.get("Type").endswith("/comments")]), 1)
        self.assertEqual(len(tree(result, name).findall(W+"comment")), 2)
        refs = list(tree(result).iter(W+"commentReference"))
        self.assertEqual([r.get(W+"id") for r in refs], ["0", "1"])
        self.assertIsNone(next(tree(result).iter(W+"commentRangeStart"), None))
        root = tree(result)
        glossary = deepcopy(root)
        last = list(root.iter(W+"commentReference"))[-1]
        last.getparent().remove(last)
        bad = self.p/"orphan.docx"
        edit(result, bad, **{DOC: root, "word/glossary/document.xml": glossary})
        self.assertIn((name, "unanchored comment", "1"), audit(bad)[0])
        review("check", bad, fail=True)
        def wrong_type(root):
            n = next(n for n in root if n.get("PartName") == "/word/commentsExtended.xml")
            n.set("ContentType", "application/vnd.ms-word.commentsExtended+xml")
        wrong = self.p/"wrong.docx"
        change(result, wrong, wrong_type, TYPES)
        self.assertTrue(any("commentsExtended content type" in row[1] for row in audit(wrong)[0]))

    def test_insert_comment_when_document_has_no_relationship_part(self):
        src, out = self.p/"bare.docx", self.p/"review.docx"
        rels, types = tree(self.src, "_rels/.rels"), tree(self.src, TYPES)
        for link in list(rels):
            if not link.get("Type").endswith("/officeDocument"):
                rels.remove(link)
        for entry in list(types):
            if entry.get("PartName") not in (None, "/"+DOC):
                types.remove(entry)
        with ZipFile(self.src) as z:
            save(z, src, {TYPES: types, "_rels/.rels": rels}, keep={TYPES, "_rels/.rels", DOC})
        self.assertEqual(audit(src)[0], [])
        review("comment", src, out, 1, "数据组", "核实", "--author", "甲")
        self.assertEqual(len(tree(out, REL)), 1)
        self.assertEqual(review("check", out)[0]["comments"], 1)

    def test_clean_copy_must_not_contain_detached_comments(self):
        marked, lost = self.p/"marked.docx", self.p/"lost.docx"
        review("comment", self.src, marked, 2, "数据组", "私密意见", "--author", "审稿人")
        types = tree(marked, TYPES)
        path = "word/thread/old-comments.xml"
        next(n for n in types if n.get("PartName") == "/word/comments.xml").set("PartName", "/"+path)
        edit(self.src, lost, **{TYPES: types, path: tree(marked, "word/comments.xml")})
        self.assertIn((path, "unlinked comments part"), audit(lost)[0])
        review("check", lost, "--clean", fail=True)
        # A glossary can have a separate, linked comments part.
        from package_io import CT, REL as R, relpath
        glossary = "word/glossary/document.xml"
        item = ET.Element(W+"glossaryDocument", nsmap={"w": W[1:-1]})
        parts = ET.SubElement(item, W+"docParts")
        body = ET.SubElement(ET.SubElement(parts, W+"docPart"), W+"docPartBody")
        anchor = next(tree(marked).iter(W+"commentReference"))
        body.append(deepcopy(next(anchor.iterancestors(W+"p"))))
        ET.SubElement(types, CT+"Override", PartName="/"+glossary,
                      ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.glossary+xml")
        main = tree(self.src, REL)
        prefix = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
        ET.SubElement(main, R+"Relationship", Id="glossary", Type=prefix+"glossaryDocument", Target="glossary/document.xml")
        links = ET.Element(R+"Relationships", nsmap={None: R[1:-1]})
        ET.SubElement(links, R+"Relationship", Id="notes", Type=prefix+"comments", Target="../thread/old-comments.xml")
        linked = self.p/"linked.docx"
        edit(lost, linked, **{TYPES: types, REL: main, glossary: item, relpath(glossary): links})
        self.assertEqual(audit(linked)[0], [])
        review("check", linked, "--clean", fail=True)

    def test_preservation_in_header_footer_and_inheritance(self):
        src = self.p/"stories.docx"
        doc = Document(self.src)
        doc.sections[0].header.paragraphs[0].text = " 期刊 "
        doc.sections[0].footer.paragraphs[0].text = " 参考 "
        doc.save(src)
        for part in ("word/header1.xml", "word/footer1.xml"):
            root = tree(src, part)
            t = next(root.iter(W+"t"))
            t.attrib.pop(SPACE)
            bad = self.p/(part.split("/")[-1]+".docx")
            edit(src, bad, **{part: root})
            self.assertIn((part, "unpreserved leading or trailing whitespace", 1), audit(bad)[0])
            t.getparent().set(SPACE, "preserve")
            good = self.p/("ok-"+bad.name)
            edit(src, good, **{part: root})
            self.assertEqual(audit(good)[0], [])

    def test_untracked_breaks_and_tabs(self):
        for kind in ("br", "cr", "tab"):
            bad = self.p/(kind+".docx")
            change(self.src, bad, lambda root: ET.SubElement(next(root.iter(W+"r")), W+kind))
            review("check", bad, "--original", self.src, fail=True)

    def test_an_earlier_run_split_does_not_create_a_new_whitespace_finding(self):
        def spaces(root):
            list(root.iter(W+"t"))[2].text = " 旧问题 "
        original, revised = self.p/"old.docx", self.p/"new.docx"
        change(self.src, original, spaces)
        review("replace", original, revised, 1, "数据", "观测", "--plain")
        report, = cli("validate_docx", revised, "--original", original)
        self.assertEqual((report["issues"], report["preexisting"]), ([], 1))
        cli("validate_docx", revised, "--original", original, "--final", fail=True)

    def test_template_copy_into_tracked_review(self):
        def template(types):
            main = next(n for n in types if n.get("PartName") == "/"+DOC)
            main.set("ContentType", main.get("ContentType").replace(".document.main+", ".template.main+"))
        dotx, draft, redline = [self.p/name for name in ("base.dotx", "clone.docx", "redline.docx")]
        change(self.src, dotx, template, TYPES)
        original = dotx.read_bytes()
        cli("package_io", dotx, draft)
        review("replace", draft, redline, 1, "数据", "试验", "--author", "甲")
        review("check", redline, "--original", draft, "--author", "甲")
        for action, expected in (("accept", "试验组 1"), ("reject", "数据组 1")):
            out = self.p/(action+".docx")
            review(action, redline, out)
            self.assertEqual(Document(out).paragraphs[0].text, expected)
            self.assertEqual(audit(out, self.schemas)[0], [])
        self.assertEqual(dotx.read_bytes(), original)

    def test_local_readback_inherits_space_and_honors_reset(self):
        root = tree(self.src)
        t = next(root.iter(W+"t"))
        t.text = " 数据组 1 "
        root.set(SPACE, "preserve")
        p = next(root.iter(W+"p"))
        ET.SubElement(ET.SubElement(p, W+"r"), W+"t").text = " 不动 "
        src, out = self.p/"space.docx", self.p/"saved.docx"
        edit(self.src, src, **{DOC: root})
        review("replace", src, out, 1, "数据", "观测", "--plain")
        self.assertEqual(Document(out).paragraphs[0].text, " 观测组 1  不动 ")
        review("batch", src, self.p/"tracked.docx", "--replace", 1, "数据", "试验", "--author", "乙")
        t.set(SPACE, "default")
        bad = self.p/"reset.docx"
        edit(self.src, bad, **{DOC: root})
        self.assertIn((DOC, "unpreserved leading or trailing whitespace", 1), audit(bad)[0])

    def test_special_note_separators_and_user_notes(self):
        dest = self.p/"noted.docx"
        native("note", self.src, dest, 2, "数据组", "详情")
        root = tree(dest, "word/footnotes.xml")
        for kind in ("separator", "continuationSeparator"):
            note, = [n for n in root if n.get(W+"type") == kind]
            self.assertEqual(len(list(note.iter(W+kind))), 1)
            self.assertIsNone(next(note.iter(W+"footnoteRef"), None))
        review("check", dest, "--require-footnotes")
