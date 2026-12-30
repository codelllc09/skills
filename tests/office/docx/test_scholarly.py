"""Regression checks for editable math, document-local references and submission copies."""
from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from docx import Document
from lxml import etree as ET

from test_docx import M, W, change, cli, defaults, edit, eq, native, plain, review, sec, tree
from format_checks import fields
from package_io import CT, REL, RID, TYPES, relpath, save, xml
from review import MAIN, describe, text
from sections import field_runs
from source_list import B, to_csl
from validate_docx import Schemas, audit
from word_refresh import preflight, signature


ARTICLE = dict(id="sample", type="article-journal", title="Example measurements",
               author=[dict(family="Lin", given="Qin"), dict(family="Chen", given="Yi")],
               issued={"date-parts": [[2025, 2, 28]]}, volume="5", issue="1", page="10-20",
               DOI="10.5555/example", **{"container-title": "Example Journal"})
BOOK = dict(id="lab", type="book", title="Example methods", author=[dict(literal="Test Laboratory")],
            issued={"date-parts": [[2024]]}, publisher="Example Press")


def bib(*args, **kwargs):
    return cli("citations", *args, **kwargs)


def blind(*args, **kwargs):
    return cli("blind", *args, **kwargs)


class ScholarlyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schemas = Schemas(Path(os.environ["OFFICE_SCHEMAS"])) if os.environ.get("OFFICE_SCHEMAS") else None

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(folder.name)
        doc = defaults(Document())
        doc.add_paragraph("See FIRST and SECOND.")
        doc.add_paragraph("Results follow.")
        doc.add_paragraph("The rest stays intact.")
        doc.save("in.docx")
        self.original = Path("in.docx").read_bytes()
        self.data = Path("sources.json")
        self.data.write_text(json.dumps([ARTICLE, BOOK]), encoding="utf-8")

    def tearDown(self):
        self.assertEqual(self.original, Path("in.docx").read_bytes())
        self.assertFalse(Path("fail.docx").exists())

    def valid(self, name):
        self.assertEqual(audit(Path(name), self.schemas)[0], [])

    def test_blind_mask_needs_explicit_terms_and_clean_filename(self):
        self.data.write_text('["first", "second"]', encoding="utf-8")
        original = blind("audit", "in.docx", "--terms", self.data)[0]
        self.assertEqual(original["hits"], [["document", 1], ["document", 2]])
        self.assertNotIn("first", json.dumps(original).lower())
        opts = ["--terms", self.data]
        blind("prepare", "in.docx", "fail.docx", *opts, fail=True)
        blind("prepare", "in.docx", "fail.docx", "--mask", fail=True)
        blind("prepare", "in.docx", "FIRST.docx", *opts, "--mask", fail=True)
        self.assertFalse(Path("FIRST.docx").exists())
        blind("prepare", "in.docx", "in.docx", *opts, "--mask", fail=True)
        result, = blind("prepare", "in.docx", "out.docx", *opts, "--mask")
        self.assertEqual(result["changes"]["document.masked"], 2)
        self.assertIn("See █████ and ██████.", text(tree("out.docx")))
        self.assertFalse(blind("audit", "out.docx", *opts, "--strict")[0]["hits"])
        self.valid("out.docx")
        for value in ([], [" "], ["X", "ｘ"], "invalid", [9], ["one\ntwo"]):
            self.data.write_text(json.dumps(value), encoding="utf-8")
            blind("prepare", "in.docx", "fail.docx", *opts, "--mask", fail=True)

    def test_blind_preserves_review_and_linked_text(self):
        review("comment", "in.docx", "notes.docx", 1, "FIRST", "Check numbers", "--author", "Reviewer")
        review("replace", "in.docx", "track.docx", 1, "FIRST", "result", "--author", "Reviewer")
        self.data.write_text('["Reviewer"]', encoding="utf-8")
        for name in ("notes.docx", "track.docx"):
            src = Path(name).read_bytes()
            record, = blind("audit", name, "--terms", self.data)
            self.assertIn("comments_or_revisions", record["blocked"])
            self.assertNotIn("Reviewer", json.dumps(record))
            blind("prepare", name, "fail.docx", "--mask", "--terms", self.data, fail=True)
            self.assertEqual(Path(name).read_bytes(), src)

        def add_field(root):
            next(root.iter(W+"p")).extend(field_runs("AUTHOR", "Reviewer"))

        change("in.docx", "field.docx", add_field)
        self.assertIn("identity_field", blind("audit", "field.docx")[0]["blocked"])
        blind("prepare", "field.docx", "fail.docx", "--terms", self.data, "--mask", fail=True)

    def test_blind_company_and_short_name(self):
        from blind import APP, Scan
        app = "docProps/app.xml"

        def add_owner(root):
            for key in ("Company", "Manager"):
                n = root.find(APP+key)
                if n is None:
                    n = ET.SubElement(root, APP+key)
                n.text = "Example "+key

        change("in.docx", "owner.docx", add_owner, app)
        blind("prepare", "owner.docx", "out.docx")
        clean = tree("out.docx", app)
        self.assertIsNone(clean.find(APP+"Company"))
        self.assertIsNone(clean.find(APP+"Manager"))
        self.valid("out.docx")
        doc = tree("out.docx")
        next(doc.iter(W+"t")).text = "Li measured linear velocity."
        scan = Scan(["Li"], prepare=True, mask=True)
        self.assertTrue(scan.check_xml(doc, "document"))
        self.assertIn("██ measured linear velocity.", text(doc))
        self.assertIn(("document", 1), scan.hits)

    def test_blind_optional_properties_and_editing_sessions(self):
        from blind import CUSTOM, CUSTOM_LINK, RSIDS
        props = "{http://schemas.openxmlformats.org/officeDocument/2006/custom-properties}"
        types = "{http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes}"
        custom = ET.Element(props+"Properties")
        value = ET.SubElement(custom, props+"property", pid="2", name="StudyOwner",
                              fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}")
        ET.SubElement(value, types+"lpwstr").text = "Sample Institute"
        rels = tree("in.docx", "_rels/.rels")
        ET.SubElement(rels, REL+"Relationship", Id="rIdOwner", Type=CUSTOM_LINK, Target=CUSTOM)
        manifest = tree("in.docx", TYPES)
        ET.SubElement(manifest, CT+"Override", PartName="/"+CUSTOM,
                      ContentType="application/vnd.openxmlformats-officedocument.custom-properties+xml")
        doc = tree("in.docx")
        next(doc.iter(W+"p")).set(W+"rsidR", "00000031")
        edit("in.docx", "details.docx", **{MAIN: doc, CUSTOM: custom, TYPES: manifest, "_rels/.rels": rels})
        original = Path("details.docx").read_bytes()
        self.valid("details.docx")
        blind("prepare", "details.docx", "standard.docx")
        with ZipFile("standard.docx") as z, ZipFile("details.docx") as src:
            for part in (CUSTOM, MAIN, TYPES, "_rels/.rels", "word/settings.xml"):
                self.assertEqual(z.read(part), src.read(part))
        self.data.write_text('["Sample Institute"]', encoding="utf-8")
        blind("prepare", "details.docx", "fail.docx", "--terms", self.data, fail=True)
        flags = ["--drop-custom", "--remove-rsids", "--terms", self.data]
        blind("prepare", "details.docx", "review.docx", *flags)
        record, = blind("audit", "review.docx", "--strict", "--terms", self.data)
        self.assertNotIn("session_ids", record["manual_review"])
        self.assertNotIn("custom_properties", record["manual_review"])
        with ZipFile("review.docx") as z, ZipFile("details.docx") as src:
            self.assertNotIn(CUSTOM, z.namelist())
            for part in (TYPES, "_rels/.rels"):
                self.assertNotIn(CUSTOM.encode(), z.read(part))
            self.assertEqual(z.read("customXml/item1.xml"), src.read("customXml/item1.xml"))
            self.assertFalse(any(RSIDS.intersection(n.attrib) for n in xml(z, MAIN).iter()))
            self.assertFalse(list(xml(z, "word/settings.xml").iter(W+"rsids")))
            self.assertEqual(text(xml(z, MAIN)), text(xml(src, MAIN)))
        self.valid("review.docx")

        def bound(root):
            next(root.iter(W+"p")).extend(field_runs("DOCPROPERTY StudyOwner", "Sample Institute"))

        change("details.docx", "used.docx", bound)
        blind("prepare", "used.docx", "fail.docx", "--drop-custom", fail=True)
        ET.SubElement(rels, REL+"Relationship", Id="rIdShared", Type="urn:extension", Target=CUSTOM)
        edit("details.docx", "shared.docx", **{"_rels/.rels": rels})
        blind("prepare", "shared.docx", "fail.docx", "--drop-custom", fail=True)
        self.assertEqual(Path("details.docx").read_bytes(), original)

    def test_blind_detects_hidden_email_and_bibliography(self):
        def contact(root):
            ET.SubElement(root, REL+"Relationship", Id="rIdExample", Type=RID[1:-1]+"/hyperlink",
                          TargetMode="External", Target="mailto:sample%40example.org")

        change("in.docx", "linked.docx", contact, relpath(MAIN))
        self.data.write_text('["sample@example.org"]', encoding="utf-8")
        record, = blind("audit", "linked.docx", "--terms", self.data)
        self.assertIn(["relationships", 1], record["hits"])
        self.assertIn("contact_or_local_link", record["blocked"])
        blind("prepare", "linked.docx", "fail.docx", fail=True)
        self.data.write_text(json.dumps([BOOK]), encoding="utf-8")
        bib("import", "in.docx", "library.docx", self.data)
        self.data.write_text('["Test Laboratory"]', encoding="utf-8")
        record, = blind("audit", "library.docx", "--terms", self.data)
        self.assertIn(["custom_xml", 1], record["hits"])
        blind("prepare", "library.docx", "fail.docx", "--terms", self.data, "--mask", fail=True)

    def test_blind_does_not_mask_fields_or_miss_unicode(self):
        def hide(root):
            p = next(root.iter(W+"p"))
            p.extend(field_runs("REF sample", "Ａva\u200b VaLE"))

        self.data.write_text('["Ava Vale"]', encoding="utf-8")
        change("in.docx", "cache.docx", hide)
        record, = blind("audit", "cache.docx", "--terms", self.data)
        self.assertIn(["document", 1], record["hits"])
        blind("prepare", "cache.docx", "fail.docx", "--mask", "--terms", self.data, fail=True)

    def test_blind_embedded_workbook_keeps_native_data(self):
        chart = dict(title="Study", categories=["A", "B"], series={"Time": [4, 8]}, type="line")
        self.data.write_text(json.dumps(chart), encoding="utf-8")
        native("chart", "in.docx", "chart.docx", 1, self.data)
        part = "word/embeddings/data1.xlsx"
        with ZipFile("chart.docx") as pkg:
            Path("chart.xlsx").write_bytes(pkg.read(part))

        def credit(root):
            root.find("{*}creator").text = "Ava Vale"

        change("chart.xlsx", "credited.xlsx", credit, "docProps/core.xml")
        edit("chart.docx", "identified.docx", **{part: Path("credited.xlsx").read_bytes()})
        self.data.write_text('["Ava Vale"]', encoding="utf-8")
        record, = blind("audit", "identified.docx", "--terms", self.data)
        self.assertEqual(record["hits"], [["workbook", 1]])
        self.assertEqual(record["blocked"]["workbook.identity"], 1)
        blind("prepare", "identified.docx", "out.docx", "--terms", self.data)
        blind("audit", "out.docx", "--terms", self.data, "--strict")
        with ZipFile("out.docx") as out, ZipFile(BytesIO(out.read(part))) as clean, ZipFile("credited.xlsx") as old:
            self.assertEqual([k for k in old.namelist() if old.read(k) != clean.read(k)], ["docProps/core.xml"])
            self.assertFalse(xml(clean, "docProps/core.xml").findtext("{*}creator"))
            with ZipFile("identified.docx") as src:
                self.assertEqual(out.read("word/charts/chart1.xml"), src.read("word/charts/chart1.xml"))
        self.valid("out.docx")

    def equations(self):
        def displays(root):
            for value in ("x", "y"):
                p = ET.Element(W+"p")
                formula = ET.SubElement(ET.SubElement(p, M+"oMathPara"), M+"oMath")
                ET.SubElement(ET.SubElement(formula, M+"r"), M+"t").text = value
                root.find(W+"body/"+W+"sectPr").addprevious(p)
        change("in.docx", "math.docx", displays)

    def test_number_existing_and_realign_after_deletion(self):
        self.equations()
        for i, src, dest, letter in [(1, "math", "one", "x"), (2, "one", "two", "y")]:
            eq("number", src+".docx", dest+".docx", i, "--expect", letter, "--bookmark", "eq"+letter)
        native("reference", "two.docx", "cited.docx", 1, "FIRST", "eqy")
        self.assertIn("See (2) and SECOND.", text(tree("cited.docx")))

        def roundtrip(root):
            for node in list(root.iter(W+"fldSimple")):
                p = node.getparent()
                code = node.get(W+"instr").strip()+r" \* MERGEFORMAT"
                i = p.index(node)
                p[i:i+1] = field_runs(code, text(node), bold=True)
            root.find(W+"body").remove(root.findall(W+"body/"+W+"p")[3])

        change("cited.docx", "short.docx", roundtrip)
        sec("set", "short.docx", "columns.docx", 1, "--columns", 2, "--gap-pt", 18)
        eq("renumber", "columns.docx", "updated.docx", "--realign")
        root = tree("updated.docx")
        ps = root.findall(W+"body/"+W+"p")
        self.assertEqual(text(ps[0]), "See (1) and SECOND.")
        self.assertEqual(text(ps[-1]), "\t\t(1)")
        self.assertEqual("".join(r["text"] for r in describe(ps[-1], False)), "\t\t(1)")
        self.assertEqual([t.get(W+"pos") for t in root.iter(W+"tab") if t.get(W+"pos")], ["2070", "4140"])
        self.assertEqual([f.kind for f in fields(root)], ["REF", "SEQ"])
        self.assertEqual(len(list(root.iter(W+"b"))), 10)
        item, = eq("list", "updated.docx")
        self.assertEqual((item["display"], item["text"], item["editable"]), (True, "y", True))
        self.valid("updated.docx")
        eq("renumber", "updated.docx", "again.docx", "--realign")
        self.assertEqual(ET.tostring(root), ET.tostring(tree("again.docx")))
        eq("renumber", "updated.docx", "static.docx", "--freeze")
        final = tree("static.docx")
        self.assertFalse(list(fields(final)))
        self.assertEqual(text(final), text(root))
        self.assertEqual([text(r) for r in final.iter(W+"r") if r.find(W+"rPr/"+W+"b") is not None], ["(1)", "1"])
        self.valid("static.docx")

    def test_protect_custom_series_and_references(self):
        self.equations()
        eq("number", "math.docx", "fail.docx", 1, "--expect", "y", "--bookmark", "eqx", fail=True)
        eq("number", "math.docx", "x.docx", 1, "--expect", "x", "--bookmark", "eqx")
        eq("number", "x.docx", "fail.docx", 1, "--expect", "x", "--bookmark", "extra", fail=True)
        eq("number", "x.docx", "fail.docx", 2, "--expect", "y", "--bookmark", "EqX", fail=True)
        eq("number", "x.docx", "fail.docx", 2, "--expect", "y", "--bookmark", "eqy", "--fixed-number", 2,
           fail=True)
        eq("number", "x.docx", "xy.docx", 2, "--expect", "y", "--bookmark", "eqy")
        native("reference", "xy.docx", "cross.docx", 1, "FIRST", "eqx")
        change("cross.docx", "gone.docx", lambda r: r.find(W+"body").remove(r.findall(W+"body/"+W+"p")[3]))
        change("cross.docx", "tracked.docx", lambda r: ET.SubElement(r, W+"trackRevisions"), "word/settings.xml")
        change("cross.docx", "locked.docx", lambda r: next(fields(r)).start.set(W+"fldLock", "true"))
        change("cross.docx", "reset.docx", lambda r: list(fields(r))[1].start.set(W+"instr", r"SEQ Equation \r 7"))
        for name in ("gone", "tracked", "locked", "reset"):
            eq("renumber", name+".docx", "fail.docx", fail=True)

    def test_plain_equation_reference(self):
        self.equations()
        for n in (0, -1):
            eq("number", "math.docx", "fail.docx", 1, "--expect", "x", "--bookmark", "eqx",
               "--fixed-number", n, fail=True)
        eq("number", "math.docx", "static.docx", 1, "--expect", "x", "--bookmark", "eqx", "--fixed-number", 7)
        native("reference", "static.docx", "final.docx", 1, "FIRST", "eqx", "--plain")
        root = tree("final.docx")
        self.assertEqual(text(next(root.iter(W+"p"))), "See (7) and SECOND.")
        self.assertFalse(list(fields(root)))
        self.assertEqual([e.text for e in root.iter(M+"t")], ["x", "y"])
        self.valid("final.docx")
        eq("renumber", "final.docx", "fail.docx", fail=True)
        for args in ([], ["--fixed-number", 7]):
            eq("number", "static.docx", "fail.docx", 2, "--expect", "y", "--bookmark", "eqy", *args, fail=True)

    def test_first_reference_order_and_selective_freeze(self):
        self.equations()
        eq("number", "math.docx", "math1.docx", 1, "--expect", "x", "--bookmark", "eqx")
        native("caption", "math1.docx", "second.docx", 3, "Repeat", "--bookmark", "last", "--label", "Fig.")
        native("caption", "second.docx", "fig.docx", 2, "Original", "--bookmark", "first",
               "--label", "Fig.", "--renumber")
        flags = ["--label", "Fig", "--require-order"]
        native("renumber", "fig.docx", "fail.docx", *flags, fail=True)
        native("reference", "fig.docx", "wrong.docx", 1, "FIRST", "last")
        native("reference", "wrong.docx", "reversed.docx", 1, "SECOND", "first")
        self.assertIn("first references", native("renumber", "reversed.docx", "fail.docx", *flags,
                                                 "--freeze", fail=True))
        native("reference", "fig.docx", "one.docx", 1, "FIRST", "first")
        native("reference", "one.docx", "both.docx", 1, "SECOND", "last")
        bib("import", "both.docx", "lib.docx", self.data)
        bib("cite", "lib.docx", "more.docx", "sample", "--paragraph", 2, "--match", "follow", "--after")
        result, = native("renumber", "more.docx", "plain.docx", *flags, "--freeze")
        self.assertEqual(result, {"Fig": {"numbers": 2, "references": 2, "static": True}})
        self.assertEqual([f.kind for f in fields(tree("plain.docx"))], ["CITATION", "SEQ"])
        self.assertEqual(text(tree("plain.docx")), text(tree("more.docx")))
        self.assertIn("See Fig. 1 and Fig. 2.", text(tree("plain.docx")))
        self.valid("plain.docx")
        native("caption", "plain.docx", "fail.docx", 1, "Mixed", "--bookmark", "extra", "--label", "Fig", fail=True)
        native("renumber", "both.docx", "fail.docx", "--label", "Fig.", "--label", "fig", fail=True)

    def test_update_number_only_roman_in_complex_fields(self):
        opts = ["--label", "TABLE", "--number", "upperRoman", "--number-only"]
        native("caption", "in.docx", "later.docx", 3, "Later", "--bookmark", "later", *opts)
        native("reference", "later.docx", "cross.docx", 1, "SECOND", "later")
        def complex_fields(root):
            for node in list(root.iter(W+"fldSimple")):
                p = node.getparent()
                i = p.index(node)
                p[i:i+1] = field_runs(node.get(W+"instr").strip(), text(node))
        change("cross.docx", "word.docx", complex_fields)
        native("caption", "word.docx", "both.docx", 2, "Earlier", "--bookmark", "earlier", *opts, "--renumber")
        native("reference", "both.docx", "linked.docx", 1, "FIRST", "earlier")
        native("renumber", "linked.docx", "final.docx", "--label", "TABLE", "--require-order", "--freeze")
        self.assertEqual([text(p) for p in tree("final.docx").iter(W+"p")],
                         ["See I and II.", "Results follow.", "TABLE I  Earlier", "The rest stays intact.",
                          "TABLE II  Later"])
        self.valid("final.docx")
        def shared_boundary(root):
            ET.SubElement(next(fields(root)).start.getparent(), W+"t").text = "do not drop"
        change("word.docx", "shared.docx", shared_boundary)
        native("renumber", "shared.docx", "fail.docx", "--label", "TABLE", "--freeze", fail=True)

    def setup_citations(self, *flags):
        bib("import", "in.docx", "library.docx", self.data)
        bib("cite", "library.docx", "cited.docx", "sample", "--paragraph", 1, "--match", "FIRST", *flags)
        bib("add", "cited.docx", "refs.docx", "--title", "References")

    def test_create_source_list_and_preserve_other_parts(self):
        self.assertEqual(bib("list", "in.docx"), [])
        with ZipFile("in.docx") as src:
            types = xml(src, TYPES)
            links = xml(src, relpath(MAIN))
            link, = [r for r in links if r.get("Type") == RID[1:-1]+"/customXml"]
            links.remove(link)
            for node in list(types):
                if node.get("PartName", "").startswith("/customXml/"):
                    types.remove(node)
            save(src, "empty.docx", {TYPES: types, relpath(MAIN): links},
                 keep={p for p in src.namelist() if not p.startswith("customXml/")})
        self.valid("empty.docx")
        result, = bib("import", "empty.docx", "added.docx", self.data)
        self.assertEqual(result, dict(imported=2, total=2, unmapped=[]))
        self.valid("added.docx")
        with ZipFile("empty.docx") as before, ZipFile("added.docx") as after:
            self.assertEqual({n for n in before.namelist() if before.read(n) != after.read(n)}, {TYPES, relpath(MAIN)})
            self.assertEqual(xml(after, "customXml/itemProps1.xml")[0][0].get(
                "{http://schemas.openxmlformats.org/officeDocument/2006/customXml}uri"), B[1:-1])
            link, = xml(after, "customXml/_rels/item1.xml.rels").findall(REL+"Relationship")
            self.assertEqual(link.get("Target"), "itemProps1.xml")
        library = tree("added.docx", "customXml/item1.xml")
        for node, expected in zip(library, (ARTICLE, BOOK)):
            converted = to_csl(expected["id"], node)
            self.assertEqual({k: converted[k] for k in expected}, expected)
        bib("style", "added.docx", "apa.docx", "APA")
        self.valid("apa.docx")
        self.assertEqual(bib("list", "apa.docx")[0]["style"], "APA")

    def test_guard_imports(self):
        bib("import", "in.docx", "library.docx", self.data)
        with ZipFile("in.docx") as before, ZipFile("library.docx") as after:
            self.assertEqual([n for n in after.namelist() if before.read(n) != after.read(n)], ["customXml/item1.xml"])
        for invalid in ({"id": "SAMPLE"}, {"id": "unsafe tag"}, {"type": "unknown"},
                        {"author": [{"literal": "Team"}, {"family": "Name"}]}, {"issued": {"date-parts": [[2025, 2, 29]]}},
                        {"DOI": "https://doi.org/10.5555/EXAMPLE"}, {"DOI": "wrong"}, {"title": ""}):
            self.data.write_text(json.dumps([{**BOOK, "id": "new", **invalid}]))
            bib("import", "library.docx", "fail.docx", self.data, fail=True)
        self.data.write_text(json.dumps([ARTICLE, {**ARTICLE, "id": "copy"}]))
        bib("import", "in.docx", "fail.docx", self.data, fail=True)
        bib("import", "in.docx", "in.docx", self.data, fail=True)

    @unittest.skipUnless(shutil.which("pandoc"), "optional Pandoc not available")
    def test_bibtex_page_range_and_bibliography_only(self):
        Path("data.bib").write_text("@article{test,author={Lin, Qin},title={Test data},journal={Demo},"
                                    "year={2025},volume={5},pages={10--20}}")
        bib("import", "in.docx", "lib.docx", "data.bib")
        bib("add", "lib.docx", "refs.docx", "--title", "References")
        bib("freeze", "refs.docx", "fail.docx", "--numeric", fail=True)
        bib("freeze", "refs.docx", "all.docx", "--numeric", "--all-sources")
        self.assertIn("Lin Q. Test data.", text(tree("all.docx")))
        bib("cite", "refs.docx", "cited.docx", "test", "--paragraph", 1, "--match", "FIRST", "--page", "12-14")
        bib("freeze", "cited.docx", "final.docx", "--numeric")
        self.assertEqual(text(next(tree("final.docx").iter(W+"p"))), "See [1, pp. 12–14] and SECOND.")
        self.valid("final.docx")

    def test_grouped_citation_audit(self):
        self.setup_citations("--also", "lab")
        info, = bib("check", "refs.docx")
        self.assertEqual(info["order"], ["sample", "lab"])
        with ZipFile("refs.docx") as z:
            self.assertEqual(preflight(z)["CITATION"], 1)
        change("refs.docx", "missing.docx", lambda r: r.remove(r[1]), "customXml/item1.xml")
        self.assertIn("unresolved", bib("check", "missing.docx", fail=True))
        with ZipFile("missing.docx") as z, self.assertRaisesRegex(ValueError, "missing"):
            preflight(z)
        for args in (("--also", "lab", "--page", "2"), ("--also", "sample"), ("--also", "unknown"),
                     ("--page", "a\\m lab")):
            bib("cite", "library.docx", "fail.docx", "sample", "--before", 2, *args, fail=True)

    @unittest.skipUnless(shutil.which("pandoc"), "optional Pandoc not available")
    def test_rerender_then_freeze(self):
        self.setup_citations("--also", "lab")
        bib("render", "refs.docx", "live.docx", "--numeric")
        bib("render", "live.docx", "dates.docx", "--author-date")
        self.assertIn("Lin", text(next(tree("dates.docx").iter(W+"p"))))
        self.assertIn("Test Laboratory", text(next(tree("dates.docx").iter(W+"p"))))
        self.assertTrue(list(tree("dates.docx").iter(W+"i")))
        for path in ("live.docx", "dates.docx"):
            with ZipFile("refs.docx") as before, ZipFile(path) as out:
                self.assertEqual(signature(before), signature(out))
                self.assertEqual(preflight(before), preflight(out))
                self.assertEqual({k for k in out.namelist() if out.read(k) != before.read(k)}, {MAIN})
            self.valid(path)
        bib("freeze", "dates.docx", "final.docx", "--numeric")
        root = tree("final.docx")
        self.assertFalse(list(fields(root)))
        self.assertFalse(list(root.iter(W+"sdt")))
        self.assertEqual(text(root), text(tree("live.docx")))
        self.assertEqual(text(root.find(W+"body/"+W+"p")), "See [1, 2] and SECOND.")
        self.assertEqual(text(root.findall(W+"body/"+W+"p")[-1]).count("\t"), 1)
        self.valid("final.docx")

    @unittest.skipUnless(shutil.which("pandoc"), "optional Pandoc not available")
    def test_changing_style_removes_stale_superscripts(self):
        from test_docx import review
        review("format", "in.docx", "colored.docx", 1, "FIRST", "--color", "204060")
        bib("import", "colored.docx", "library.docx", self.data)
        bib("cite", "library.docx", "cited.docx", "sample", "--paragraph", 1, "--match", "FIRST")
        bib("add", "cited.docx", "refs.docx", "--title", "References")
        style = Path("sup.csl")
        style.write_text("""<style xmlns="http://purl.org/net/xbiblio/csl" class="in-text" version="1.0">
        <info><title>Test</title><id>urn:example:sup</id><updated>2026-12-01T00:00:00Z</updated></info>
        <citation><layout vertical-align="sup"><text variable="citation-number"/></layout></citation>
        <bibliography><layout><text variable="title"/></layout></bibliography></style>""")
        bib("render", "refs.docx", "sup.docx", "--csl", style)
        self.assertEqual(next(tree("sup.docx").iter(W+"vertAlign")).get(W+"val"), "superscript")
        bib("freeze", "sup.docx", "brackets.docx", "--numeric")
        p = next(tree("brackets.docx").iter(W+"p"))
        self.assertFalse(list(p.iter(W+"vertAlign")))
        result, = [r for r in p.iter(W+"r") if text(r) == "[1]"]
        self.assertEqual(result.find(W+"rPr/"+W+"color").get(W+"val"), "204060")
        self.valid("brackets.docx")

    @unittest.skipUnless(shutil.which("pandoc"), "optional Pandoc not available")
    def test_reject_lost_locators_and_protected_fields(self):
        from source_list import citation
        self.assertEqual(citation(r'CITATION "sample" \l 1033 \m "lab"'), (["sample", "lab"], None))
        self.setup_citations("--page", 14)
        style = Path("no-page.csl")
        style.write_text("""<style xmlns="http://purl.org/net/xbiblio/csl" class="in-text" version="1.0">
        <info><title>Test</title><id>urn:example:no-page</id><updated>2026-12-01T00:00:00Z</updated></info>
        <citation><layout><text variable="citation-number"/></layout></citation>
        <bibliography><layout><text variable="title"/></layout></bibliography></style>""")
        self.assertIn("locator", bib("freeze", "refs.docx", "fail.docx", "--csl", style, fail=True))
        # A label of 1 is not evidence that a page locator of 1 survived.
        change("refs.docx", "page1.docx", lambda r: setattr(next(r.iter(W+"instrText")), "text",
                                                         r" CITATION sample \p 1 "))
        self.assertIn("locator", bib("render", "page1.docx", "fail.docx", "--csl", style, fail=True))
        bib("render", "page1.docx", "correct.docx", "--numeric")
        self.assertIn("[1, p. 1]", text(tree("correct.docx")))
        style.write_text('<style xmlns="http://purl.org/net/xbiblio/csl"><info/></style>')
        self.assertIn("independent", bib("freeze", "refs.docx", "fail.docx", "--csl", style, fail=True))
        change("refs.docx", "lock.docx", lambda r: next(r.iter(W+"fldChar")).set(W+"fldLock", "1"))
        change("refs.docx", "protected.docx", lambda r: ET.SubElement(next(r.iter(W+"sdtPr")), W+"lock"))
        def extra(root):
            last = list(fields(root))[-1].end.getparent()
            last.addnext(deepcopy(root.find(W+"body/"+W+"p/"+W+"r")))
        change("refs.docx", "more.docx", extra)
        for path in ("lock.docx", "protected.docx", "more.docx"):
            bib("freeze", path, "fail.docx", "--numeric", fail=True)
