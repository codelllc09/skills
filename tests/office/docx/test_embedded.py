"""Exercise the real chart path and inject broken data into otherwise valid Word files."""
from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from docx import Document
import xlsxwriter

from test_docx import cli, defaults, edit, native, review, tree, xml
from validate_docx import Schemas, audit, require_valid, workbook

TABLE = "xl/tables/table1.xml"


def data_book():
    stream = BytesIO()
    with xlsxwriter.Workbook(stream, {"in_memory": True}) as book:
        sheet = book.add_worksheet("Data")
        sheet.add_table("A1:B3", {"data": [["A", 1], ["B", 2]],
                                 "columns": [{"header": "Batch"}, {"header": "Value"}]})
        sheet.write_string(8, 4, "This note is outside the table.")
    return stream.getvalue()


def change_part(data, name, transform):
    updated = BytesIO()
    with ZipFile(BytesIO(data)) as src, ZipFile(updated, "w") as dest:
        for entry in src.namelist():
            raw = src.read(entry)
            dest.writestr(entry, transform(raw) if name == entry else raw)
    return updated.getvalue()


class Embedded(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        folder = Path(work.name)
        cls.folder = folder
        doc = defaults(Document())
        doc.add_paragraph("Measurements")
        src = folder/"source.docx"
        cls.src = src
        doc.save(src)
        data = folder/"data.json"
        data.write_text('{"title":"Values","categories":["A","B"],"series":{"Value":[1,2]}}', encoding="utf-8")
        cls.chart = folder/"chart.docx"
        row, = native("chart", src, cls.chart, 1, data)
        cls.book = row["workbook"]
        cls.data = data_book()
        cls.good = folder/"valid.docx"
        cls.bad = folder/"invalid.docx"
        edit(cls.chart, cls.good, **{cls.book: cls.data})
        broken = change_part(cls.data, TABLE, lambda s: s.replace(b'A1:B3"', b'A1:B3\'"', 1))
        edit(cls.chart, cls.bad, **{cls.book: broken})

    def test_created_and_imported_workbooks(self):
        for doc in (self.chart, self.good):
            self.assertEqual(audit(doc)[0], [])
            review("check", doc, "--clean")
        self.assertEqual(require_valid(self.book, self.data), self.data)
        result, = cli("validate_docx", self.good, "--workbook", self.book)
        self.assertEqual(result["issues"], [])
        result, = cli("validate_docx", self.good, "--workbook", self.book, "--original", self.src)
        self.assertEqual((result["issues"], result["inherited"]), ([], []))
        cli("validate_docx", self.good, "--workbook", "word/document.xml", fail=True)
        cli("validate_docx", self.good, "--workbook", self.book, "--final", fail=True)
        if os.environ.get("OFFICE_SCHEMAS"):
            schemas = Schemas(Path(os.environ["OFFICE_SCHEMAS"]))
            for doc in (self.chart, self.good):
                issues, checked, _ = audit(doc, schemas)
                self.assertEqual(issues, [])
                self.assertIn(self.book+"!xl/workbook.xml", checked)
                self.assertIn("word/document.xml", checked)
            self.assertIn(self.book+"!"+TABLE, checked)

    def test_inherited_finding_and_light_edit(self):
        issues, _, _ = audit(self.bad)
        self.assertEqual(issues, [(self.book+"!"+TABLE, "invalid table range", "A1:B3'")])
        review("check", self.bad, "--clean", fail=True)
        cli("validate_docx", self.bad, "--original", self.good, fail=True)
        cli("validate_docx", self.bad, "--workbook", self.book, fail=True)
        out = self.folder/"text.docx"
        review("replace", self.bad, out, 1, "Measurements", "Results", "--plain")
        with ZipFile(self.bad) as source, ZipFile(out) as edited:
            self.assertEqual(source.read(self.book), edited.read(self.book))
        result, = cli("validate_docx", out, "--original", self.bad)
        self.assertEqual((result["issues"], result["preexisting"]), ([], 1))
        cli("validate_docx", out, "--original", self.bad, "--final", fail=True)
        cli("chart_format", "switch", self.bad, self.folder/"rejected.docx", "word/charts/chart1.xml", fail=True)
        self.assertFalse((self.folder/"rejected.docx").exists())

    def test_set_checks_attached_data_and_updates_cache(self):
        chart = "word/charts/chart1.xml"
        out = self.folder/"set.docx"
        cli("chart_format", "set", self.bad, out, chart, "Data!B2", "48", fail=True)
        self.assertFalse(out.exists())
        result, = cli("chart_format", "set", self.good, out, chart, "Data!B2", "48")
        self.assertEqual(result["cache_points"], 1)
        self.assertEqual(audit(out)[0], [])
        with ZipFile(out) as doc, ZipFile(BytesIO(doc.read(self.book))) as book:
            sheet = xml(book, "xl/worksheets/sheet1.xml")
            self.assertEqual(sheet.findtext(".//{*}c[@r='B2']/{*}v"), "48")
            self.assertEqual(xml(book, TABLE).get("ref"), "A1:B3")
        values = tree(out, chart).findall(".//{*}val/{*}numRef/{*}numCache/{*}pt/{*}v")
        self.assertEqual([v.text for v in values], ["48", "2"])

    def test_wrong_root_or_link_to_an_existing_unrelated_part(self):
        for part, transform, message in [
            ("xl/workbook.xml", lambda s: b"<unknown/>", "workbook root"),
            ("xl/workbook.xml", lambda s: s.replace(b"sheets>", b"empty>"), "missing workbook sheets"),
            ("xl/worksheets/sheet1.xml", lambda s: b"<unknown/>", "worksheet root"),
            ("xl/worksheets/_rels/sheet1.xml.rels",
             lambda s: s.replace(b"../tables/table1.xml", b"../styles.xml"), "table target"),
            ("xl/_rels/workbook.xml.rels",
             lambda s: s.replace(b"worksheets/sheet1.xml", b"styles.xml"), "worksheet target"),
            ("xl/_rels/workbook.xml.rels", lambda s: s.replace(b"worksheets/sheet1.xml", b"styles.xml")
             .replace(b"/worksheet\"", b"/chartsheet\""), "chartsheet target"),
            ("[Content_Types].xml", lambda s: s.replace(b'PartName="/xl/workbook.xml" ContentType=',
                                                       b'PartName="/xl/workbook.xml" Missing='), "unreadable"),
        ]:
            with self.subTest(part=part), self.assertRaisesRegex(ValueError, message):
                require_valid(self.book, change_part(self.data, part, transform))
        changed = change_part(self.data, TABLE, lambda s: s.replace(b'count="2"', b'count="02"'))
        self.assertNotEqual(self.data, changed)
        self.assertEqual(workbook(self.book, changed)[0], [])

    def test_bad_table_or_xml_and_review_limits(self):
        for part, transform, message in [
            (TABLE, lambda s: s[:-6], "XML syntax"),
            ("xl/worksheets/sheet1.xml", lambda s: s[:-7], "XML syntax"),
            (TABLE, lambda s: s.replace(b"A1:B3", b"A1:C3"), "table columns"),
            (TABLE, lambda s: s.replace(b"A1:B3", b"B3:A1"), "invalid table range"),
            (TABLE, lambda s: s.replace(b"A1:B3", b"A1:XFE3"), "invalid table range"),
            (TABLE, lambda s: s.replace(b"A1:B3", b"A1:B1048577"), "invalid table range"),
            (TABLE, lambda s: s.replace(b'autoFilter ref="A1:B3"', b'autoFilter ref="A1:B9"'), "filter range"),
        ]:
            with self.subTest(part=part, message=message):
                changed = change_part(self.data, part, transform)
                problems, _, _ = workbook(self.book, changed)
                self.assertTrue(any(issue[0] == self.book+"!"+part and message in issue[1] for issue in problems))
                with self.assertRaisesRegex(ValueError, message):
                    require_valid(self.book, changed)
        with self.assertRaisesRegex(ValueError, "unreadable"):
            require_valid(self.book, b"broken")
        for limit in ("MAX_BOOK", "MAX_UNPACKED"):
            with patch("validate_docx."+limit, 64):
                self.assertIn("review limit", audit(self.good)[0][0][1])
