"""Package schemas are opt-in. Never fetch files while validating a document."""
from collections import Counter
from io import BytesIO
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from docx import Document
from lxml import etree as ET

from test_docx import DOC, TYPES, cli, defaults, edit, save, tree
from test_embedded import change_part, data_book
from opc_schemas import FILES, prepare
from probes import inspect_output
from validate_docx import Schemas, audit, workbook

CORE = "docProps/core.xml"
RELS = "_rels/.rels"


class PackageChecks(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.src = self.root/"source.docx"
        doc = defaults(Document())
        doc.add_paragraph("Sample")
        doc.save(self.src)
        self.original = self.src.read_bytes()

    def tearDown(self):
        self.assertEqual(self.src.read_bytes(), self.original)

    def bundle(self):
        value = os.getenv("OFFICE_SCHEMAS")
        if not value or not Path(value).is_dir():
            self.skipTest("set OFFICE_SCHEMAS to a prepared OPC directory")
        return Path(value)

    def test_offline_default_and_failed_preparation(self):
        report, = cli("validate_docx", self.src)
        self.assertEqual((report["schema_set"], report["schema_checked"]), ("none", 0))
        dest = self.root/"schemas"
        with patch("urllib.request.urlopen", return_value=BytesIO(b"unexpected response")) as fetch:
            with self.assertRaisesRegex(ValueError, "part4.zip"):
                prepare(dest)
            self.assertFalse(dest.exists())
            with self.assertRaisesRegex(ValueError, "new schema directory"):
                prepare(self.root)
            fetch.assert_called_once()
        self.assertEqual(list(self.root.iterdir()), [self.src])

    def test_main_part_identity_and_core_media_type_without_xsd(self):
        links, types = tree(self.src, RELS), tree(self.src, TYPES)
        name = "word/content.xml"
        next(n for n in links if n.get("Target") == DOC).set("Target", name)
        for entry in types:
            if entry.get("PartName") == "/"+DOC:
                entry.set("PartName", "/"+name)
            if entry.get("PartName") == "/"+CORE:
                entry.set("ContentType", "application/xml")
        dest = self.root/"wrong.docx"
        with ZipFile(self.src) as z:
            keep = set(z.namelist())-{DOC, "word/_rels/document.xml.rels"}|{name}
            save(z, dest, {TYPES: types, RELS: links, name: tree(self.src, "word/styles.xml")}, keep=keep)
        problems, _, _ = audit(dest)
        self.assertIn((name, "invalid Word document root"), problems)
        self.assertIn((CORE, "wrong core-properties content type", "application/xml"), problems)

    def test_core_and_package_parts(self):
        bundle = self.bundle()
        with patch("urllib.request.urlopen", side_effect=AssertionError("network access")):
            schemas = Schemas(bundle)
            issues, checked, skipped = audit(self.src, schemas)
        self.assertFalse(issues)
        self.assertNotIn(CORE, skipped)
        for name in (CORE, TYPES, RELS, "word/_rels/document.xml.rels"):
            self.assertEqual(checked.count(name), 1)
        bad = self.root/"bad.docx"
        parts = {n: tree(self.src, n) for n in (CORE, TYPES, RELS)}
        for node in parts.values():
            node.set("unexpected", "true")
        edit(self.src, bad, **parts)
        partial, = cli("validate_docx", bad, "--schemas", bundle/"part4.zip", "--final")
        self.assertEqual(partial["schema_set"], "part4")
        self.assertIn(CORE, partial["schema_skipped"])
        failures, checked, _ = audit(bad, schemas)
        self.assertCountEqual([e[0] for e in failures if e[1] == "schema"], list(parts))
        inherited, = cli("validate_docx", bad, "--schemas", bundle, "--original", bad)
        self.assertEqual((inherited["schema_set"], inherited["preexisting"]), ("part4+opc", 3))
        cli("validate_docx", bad, "--schemas", bundle, "--original", bad, "--final", fail=True)

    def test_declared_core_cannot_hide_by_changing_namespace_or_filename(self):
        schemas = Schemas(self.bundle())
        dest = self.root/"renamed.docx"
        name = "meta/data.xml"
        types, links = tree(self.src, TYPES), tree(self.src, RELS)
        next(n for n in types if n.get("PartName") == "/"+CORE).set("PartName", "/"+name)
        next(n for n in links if n.get("Target") == CORE).set("Target", name)
        with ZipFile(self.src) as z:
            save(z, dest, {TYPES: types, RELS: links, name: ET.Element("{urn:other}coreProperties")},
                 keep=set(z.namelist())-{CORE}|{name})
        issues, checked, skipped = audit(dest, schemas)
        self.assertEqual([i[:2] for i in issues], [(name, "schema")])
        self.assertEqual(checked.count(name), 1)
        self.assertNotIn(name, skipped)

    def test_imported_roots_and_ignored_content_are_not_core_properties(self):
        schemas = Schemas(self.bundle())
        cp = tree(self.src, CORE)
        cp.set("{http://schemas.openxmlformats.org/markup-compatibility/2006}Ignorable", "cp")
        ET.SubElement(cp, cp.tag.replace("coreProperties", "bad"))
        data = data_book()
        for i, root in enumerate((ET.Element("{http://purl.org/dc/elements/1.1/}title"),
                                  ET.Element("{http://purl.org/dc/terms/}created"), cp)):
            with self.subTest(tag=root.tag):
                doc = self.root/f"bad-{i}.docx"
                edit(self.src, doc, **{CORE: root})
                bad = change_part(data, CORE, lambda _: ET.tostring(root))
                for prefix, result in (("", audit(doc, schemas)), ("data.xlsx!", workbook("data.xlsx", bad, schemas))):
                    issues, checked, skipped = result
                    self.assertTrue(issues)
                    self.assertEqual({i[:2] for i in issues}, {(prefix+CORE, "schema")})
                    self.assertEqual(checked.count(prefix+CORE), 1)
                    self.assertNotIn(prefix+CORE, skipped)

    def test_only_metadata_checked_cannot_pass_as_document_validation(self):
        bundle = self.bundle()
        keep = {TYPES, RELS, DOC, CORE}
        manifest, links = tree(self.src, TYPES), tree(self.src, RELS)
        for root, key in ((manifest, "PartName"), (links, "Target")):
            for item in list(root):
                if item.get(key) and item.get(key).lstrip("/") not in keep:
                    root.remove(item)
        for name, body in (("good", tree(self.src)), ("unsupported", ET.Element("{urn:other}document")),
                           ("styles", tree(self.src, "word/styles.xml"))):
            doc = self.root/(name+".docx")
            with ZipFile(self.src) as source:
                save(source, doc, {TYPES: manifest, RELS: links, DOC: body}, keep=keep)
            for schemas in (bundle, bundle/"part4.zip"):
                cli("validate_docx", doc, "--schemas", schemas, "--final", fail=name != "good")
                if name == "unsupported":
                    cli("validate_docx", doc, "--original", doc, "--schemas", schemas, fail=True)

    def test_checked_styles_cannot_mask_an_unchecked_body(self):
        bundle = self.bundle()
        ns = "{http://purl.oclc.org/ooxml/wordprocessingml/main}"
        body = ET.Element(ns+"document")
        ET.SubElement(body, ns+"body")
        mixed = self.root/"mixed.docx"
        edit(self.src, mixed, **{DOC: body})
        self.assertFalse(audit(mixed)[0])
        broken = self.root/"broken.docx"
        edit(self.src, broken, **{DOC: b"<broken>"})
        missing = self.root/"missing.docx"
        with ZipFile(self.src) as source:
            save(source, missing, {}, keep=set(source.namelist())-{DOC})
        for path in (bundle/"part4.zip", bundle):
            schemas = Schemas(path)
            for doc in (mixed, broken, missing):
                with self.subTest(doc=doc.name, schemas=path.name):
                    issues, checked, _ = audit(doc, schemas)
                    self.assertIn("word/styles.xml", checked)
                    self.assertNotIn(DOC, checked)
                    cli("validate_docx", doc, "--schemas", path, "--original", doc, fail=True)
                    with self.assertRaisesRegex(ValueError, "main part not checked"):
                        inspect_output(doc, schemas, Counter(issues))

    def test_embedded_core_and_local_workbook_scope(self):
        bundle = self.bundle()
        schemas = Schemas(bundle)
        book = "word/embeddings/budget.xlsx"
        def broken(raw):
            root = ET.fromstring(raw)
            ET.SubElement(root, root.tag.replace("coreProperties", "unlisted"))
            return ET.tostring(root)
        data = change_part(data_book(), CORE, broken)
        issues, checked, skipped = workbook(book, data, schemas)
        self.assertEqual([i[:2] for i in issues], [(book+"!"+CORE, "schema")])
        self.assertIn(book+"!"+CORE, checked)
        self.assertNotIn(book+"!"+CORE, skipped)
        doc = self.root/"embedded.docx"
        edit(self.src, doc, **{book: data})
        cli("validate_docx", doc, "--workbook", book, "--schemas", bundle, fail=True)
        self.assertEqual(audit(doc, schemas, only=book)[0], issues)

    def test_corrupt_local_dependency_fails_closed(self):
        bundle = self.bundle()
        copy = self.root/"bundle"
        copy.mkdir()
        for name in FILES:
            shutil.copyfile(bundle/name, copy/name)
        (copy/"dc.xsd").write_bytes(b"<schema/>")
        with patch("urllib.request.urlopen", side_effect=AssertionError("network access")):
            with self.assertRaisesRegex(ValueError, "dc.xsd"):
                Schemas(copy)
