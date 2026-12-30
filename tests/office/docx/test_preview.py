"""Check selected-page export without making an office installation mandatory."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from docx import Document

from test_docx import W, cli, defaults, tree
import preview


class PreviewPages(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        self.src = self.folder/"draft.docx"
        doc = Document()
        for n in range(1, 8):
            p = doc.add_paragraph(f"Sample page {n}")
            p.paragraph_format.page_break_before = n > 1
        doc.save(self.src)

    def test_parse_pages_without_expanding_unchecked_ranges(self):
        self.assertEqual(preview.page_ranges("3"), [(3, 3)])
        self.assertEqual(preview.page_ranges("8,2, 1-3,7,7-8,5"), [(1, 3), (5, 5), (7, 8)])
        self.assertEqual(preview.page_ranges("2-1000000000"), [(2, 1000000000)])
        for value in ["", "1,", "2,,3", "0", "1,0", "1-0", "4-3", "-1", "1-2-4", "1:2", "2-999999999999"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                preview.page_ranges(value)

    def test_missing_dependencies_and_failed_conversion(self):
        dest = self.folder/"missing"
        for tools, message in [([], "Writer"), (["soffice"], "pdftoppm"), (["soffice", "pdftoppm"], "Writer")]:
            with self.subTest(tools=tools), patch("sys.argv", ["preview.py", str(self.src), str(dest)]), \
                    patch("preview.shutil.which", side_effect=lambda name: name if name in tools else None), \
                    patch("preview.subprocess.run") as convert:
                convert.return_value.returncode = 0
                convert.return_value.stderr = b"Error: source file could not be loaded"
                with self.assertRaisesRegex(ValueError, message):
                    preview.main()
                self.assertFalse(dest.exists())

    def test_writer_scratch_cleanup_on_failure(self):
        caller = self.folder/"临时 文件"
        caller.mkdir()
        existing = caller/"dep-existing.d"
        existing.write_bytes(b"untouched")
        folders = []

        def fail(command, *, env, **kwargs):
            work = Path(command[command.index("--outdir")+1])
            self.assertEqual({Path(env[k]).resolve() for k in ("TMPDIR", "TEMP", "TMP")}, {work})
            self.assertEqual(os.environ["TEMP"], str(caller))
            folders.append(work)
            (work/"dep-123.d").write_bytes(b"test")
            raise OSError("conversion failed")

        with patch.dict(os.environ, TEMP=str(caller)), \
                patch("sys.argv", ["preview.py", str(self.src), str(self.folder/"output")]), \
                patch("preview.shutil.which", side_effect=lambda name: name), \
                patch("preview.subprocess.run", side_effect=fail):
            with self.assertRaisesRegex(OSError, "conversion failed"):
                preview.main()
        self.assertFalse(folders[0].exists())
        self.assertEqual(existing.read_bytes(), b"untouched")

    def test_append_after_next_page_section(self):
        cover = defaults(Document())
        cover.add_section()
        cover.paragraphs[-1].add_run("Title")
        base = self.folder/"cover.docx"
        cover.save(base)
        for blank in (False, True):
            with self.subTest(intentional_blank=blank):
                body = defaults(Document())
                if blank:
                    body.add_page_break()
                body.add_paragraph("First paragraph")
                source, out = (self.folder/f"{n}-{blank}.docx" for n in ("body", "joined"))
                body.save(source)
                cli("compose", "append", base, source, out)
                self.assertEqual(len(Document(out).sections), 2)
                breaks = [n for n in tree(out).iter(W+"br") if n.get(W+"type") == "page"]
                self.assertEqual(len(breaks), int(blank))
                if os.environ.get("OFFICE_RENDER") == "1":
                    pages, = cli("preview", out, self.folder/f"joined-{blank}")
                    self.assertEqual(pages["pages"], 3 if blank else 2)

    def test_original_page_numbers(self):
        if os.environ.get("OFFICE_RENDER") != "1":
            return
        temp, baseline, selection, missing = [self.folder/name for name in ("临时 文件", "all", "选定 页面", "missing")]
        temp.mkdir()
        src = self.src.rename(self.folder/"预览 样稿.docx")
        with patch.dict(os.environ, TMPDIR=str(temp), TEMP=str(temp), TMP=str(temp)):
            cli("preview", src, baseline)
            result, = cli("preview", src, selection, "--pages", "7,2,4-5,4")
            cli("preview", src, missing, "--pages", "2,8", fail=True)
        self.assertFalse(any(temp.iterdir()))
        self.assertEqual(result, dict(first=2, pages=4, numbers=[2, 4, 5, 7]))
        self.assertEqual({f.name for f in selection.iterdir()}, {f"page-{i}.png" for i in (2, 4, 5, 7)})
        for image in selection.iterdir():
            self.assertEqual(image.read_bytes(), (baseline/image.name).read_bytes())
        self.assertFalse(missing.exists())
