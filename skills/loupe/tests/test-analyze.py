#!/usr/bin/env python3
"""loupe analyzer tests. Run with an interpreter that has Pillow + rapidocr:
    ~/.virtualenvs/main/bin/python tests/test-analyze.py
"""
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SKILL = Path(__file__).resolve().parent.parent
SCRIPTS = SKILL / "scripts"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "judge3.png"
PY = sys.executable
sys.path.insert(0, str(SCRIPTS))
from analyze import _blob_stats, format_analysis, lane0, main, should_retry  # noqa: E402


def find_cjk_font() -> str | None:
    """Resolve a Noto CJK font via fontconfig at runtime — no hardcoded paths.
    PIL's default bitmap font cannot draw CJK, so without a font we skip those
    assertions instead of fabricating tofu."""
    try:
        out = subprocess.run(["fc-match", "-f", "%{file}", "Noto Sans Mono CJK SC"], capture_output=True, text=True, timeout=10)
        p = out.stdout.strip()
        if out.returncode == 0 and p and Path(p).exists():
            return p
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


CJK = find_cjk_font()


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([PY, str(SCRIPTS / "analyze.py"), *args], capture_output=True, text=True, timeout=120)


def analyze(path: str, *flags: str, retry: bool = False) -> dict:
    """JSON result via the CLI. Retry stays off unless a test asks for it —
    the v6-medium model is not bundled and would download."""
    args = ["--json", *flags, str(path)]
    if not retry:
        args.append("--no-retry")
    out = run(*args)
    assert out.returncode == 0, out.stderr
    assert "usage:" not in out.stderr, "usage error leaked"
    return json.loads(out.stdout)


def make_text_image(path: str, lines: list[str]) -> None:
    assert CJK, "no CJK font (fc-match Noto Sans Mono CJK SC) — caller must skip"
    img = Image.new("RGB", (800, 60 + 70 * len(lines)), (18, 18, 22))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(CJK, 22)
    for i, t in enumerate(lines):
        d.text((24, 24 + i * 70), t, font=f, fill=(230, 230, 230))
    img.save(path)


def make_layout_image(path: str, cells: list[tuple[int, int, str]], size: tuple[int, int] = (800, 220), bg=(18, 18, 22), fg=(230, 230, 230), fontsize=20) -> None:
    """Place text cells at explicit (x, y) — for column/table layout tests."""
    assert CJK, "no CJK font — caller must skip"
    img = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(CJK, fontsize)
    for x, y, t in cells:
        d.text((x, y), t, font=f, fill=fg)
    img.save(path)


def fake_ocr(lines_by_tier: dict[str, int]):
    """Stand-in for lane1: returns a given number of lines per tier."""
    calls: list[str] = []

    def lane(img, tier="v6-small"):
        calls.append(tier)
        n = lines_by_tier.get(tier, 0)
        return {
            "available": True, "tier": tier, "avgConf": 0.9 if n else None, "text": "", "tofuCount": 0,
            "columns": 1, "cjkShare": 0, "tables": [],
            "lines": [{"conf": 0.9, "text": f"line{i}", "box": [0, i * 10, 40, i * 10 + 8], "cjk": 0} for i in range(n)],
        }

    return calls, lane


class AnalyzerTests(unittest.TestCase):
    def test_ocr_failure_keeps_local_stats(self):
        stdout = io.StringIO()
        with patch.object(sys, "argv", ["analyze.py", "--json", str(FIXTURE)]), patch(
            "rapidocr.RapidOCR", side_effect=RuntimeError("OCR runtime unavailable")
        ), redirect_stdout(stdout):
            self.assertEqual(main(), 0)
        result = json.loads(stdout.getvalue())
        self.assertEqual(result["stats"]["width"], 760)
        self.assertFalse(result["ocr"]["available"])
        self.assertIn("OCR runtime unavailable", result["ocr"]["error"])
        self.assertIn("[ocr] unavailable: rapidocr unavailable: OCR runtime unavailable", format_analysis(result))

    def test_text_report_is_the_default_output(self):
        out = run("--no-retry", str(FIXTURE))  # no retry: v6-medium is not bundled
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(out.stdout.startswith("[stats] 760x"), out.stdout[:80])
        self.assertIn("[ocr]", out.stdout)

    def test_exif_coordinates_match_ocr(self):
        display = Image.new("RGB", (240, 400), "white")
        ImageDraw.Draw(display).text((20, 300), "TEST 12345", fill="black", font=ImageFont.load_default(size=26))
        raw = display.transpose(Image.Transpose.ROTATE_90)
        exif = raw.getexif()
        exif[274] = 6
        with tempfile.TemporaryDirectory() as td:
            p = f"{td}/rotated.jpg"
            raw.save(p, exif=exif)
            result = analyze(p)
            self.assertEqual((result["stats"]["width"], result["stats"]["height"]), display.size)
            line = next(line for line in result["ocr"]["lines"] if "12345" in line["text"])
            self.assertTrue(240 < line["box"][1] < line["box"][3] <= display.height, line)

    def test_transparent_rgb_does_not_change_stats(self):
        with tempfile.TemporaryDirectory() as td:
            outputs = []
            for i, hidden in enumerate(((0, 0, 0, 0), (255, 0, 0, 0))):
                img = Image.new("RGBA", (480, 240), hidden)
                ImageDraw.Draw(img).rectangle((160, 80, 319, 159), fill=(0, 140, 255, 200))
                p = f"{td}/{i}.png"
                img.save(p)
                result = analyze(p, "--stats-only")
                self.assertNotIn("ocr", result)
                outputs.append(result["stats"])
            self.assertEqual(outputs[0], outputs[1])
            self.assertEqual(outputs[0]["bg"], "#ffffff")

    def test_blob_limit_stops_scanning(self):
        class Checkerboard:
            shape = (480, 480)

            def __getitem__(self, row):
                # 240 runs per row. Row 83 crosses the 20,000-run limit.
                if row > 83:
                    raise AssertionError("CCL kept scanning past the run limit")
                return (np.arange(self.shape[1]) + row) % 2 == 0

        self.assertIsNone(_blob_stats(Checkerboard()))

    def test_lined_text_separates_solid_bands_from_ocr_rows(self):
        if not CJK:
            self.skipTest("no CJK font found")
        img = Image.new("L", (520, 300), 245)
        draw = ImageDraw.Draw(img)
        font = ImageFont.truetype(CJK, 17)
        expected = []
        for i in range(6):
            y = 16 + i * 34
            text = f"第{i+1:02d}行 金额{1206 + i * 17} 项目AB{i+41}"
            expected.append(text.replace(" ", ""))
            draw.text((32, y), text, font=font, fill=25)
            draw.line((10, y+29, 509, y+29), fill=25)
        with tempfile.TemporaryDirectory() as td:
            p = f"{td}/lined.png"
            img.save(p)
            result = analyze(p)
        self.assertEqual(result["stats"]["estimatedTextRows"], 12)
        self.assertEqual(result["stats"]["solidRowBands"], 6)
        self.assertEqual(["".join(line["text"].split()) for line in result["ocr"]["lines"]], expected)

    def test_row_gap_uses_the_same_merged_bands_as_the_count(self):
        img = Image.new("L", (480, 240), 255)
        draw = ImageDraw.Draw(img)
        for y in (60, 80, 100):
            draw.line((60, y, 140, y), fill=0)
            draw.line((60, y+3, 140, y+3), fill=0)
        stats = lane0(img)
        self.assertEqual(stats["estimatedTextRows"], 3)
        self.assertEqual(stats["rowGap"], 20)
        self.assertTrue(stats["rowGapRegular"])

    def test_grid_hue_is_independent_of_the_ink_mask(self):
        img = Image.new("RGB", (480, 240), (255, 0, 0))
        self.assertEqual(lane0(img)["grid"]["cells"], ["········"] * 6)
        ImageDraw.Draw(img).rectangle((240, 0, 479, 239), fill=(0, 130, 0))
        stats = lane0(img)
        self.assertEqual(stats["estimatedTextRows"], 0)  # both halves have gray value 76
        self.assertEqual(stats["grid"]["cells"], ["RRRRGGGG"] * 6)

        img = Image.new("RGB", (480, 240), "black")
        draw = ImageDraw.Draw(img)
        draw.rectangle((120, 40, 179, 79), fill=(255, 248, 0))
        draw.rectangle((300, 40, 359, 79), fill=(0, 204, 255))
        self.assertEqual(lane0(img)["grid"]["cells"][1], "··Y··C··")

        with Image.open(FIXTURE) as img:
            self.assertIn("Y", "".join(lane0(img)["grid"]["cells"]))  # thin yellow ring

    def test_text_image(self):
        if not CJK:
            self.skipTest("no CJK font found; install noto-sans-cjk-vf-fonts (or any fontconfig CJK font)")
        with tempfile.TemporaryDirectory() as td:
            p = f"{td}/t.png"
            make_text_image(p, ["pi-loupe unit 42", "中文行识别测试"])
            r = analyze(p)
            self.assertEqual(r["stats"]["width"], 800)
            self.assertEqual(r["stats"]["theme"], "dark")
            self.assertLessEqual(abs(r["stats"]["estimatedTextRows"] - 2), 1)
            self.assertTrue(r["ocr"]["available"])
            self.assertGreaterEqual(len(r["ocr"]["lines"]), 2)
            self.assertEqual(r["ocr"]["tier"], "v6-small")  # provenance: which tier ran
            self.assertGreater(r["ocr"]["avgConf"], 0.5)
            self.assertIn("pi-loupe", r["ocr"]["text"])
            for line in r["ocr"]["lines"]:
                self.assertIn("box", line, "every OCR line must carry a box")
                x1, y1, x2, y2 = line["box"]
                self.assertTrue(0 <= x1 < x2 <= r["stats"]["width"], f"box x invalid: {line['box']}")
                self.assertTrue(0 <= y1 < y2 <= r["stats"]["height"], f"box y invalid: {line['box']}")

    def test_blank_image(self):
        with tempfile.TemporaryDirectory() as td:
            p = f"{td}/blank.png"
            Image.new("RGB", (300, 200), (10, 120, 240)).save(p)
            r = analyze(p)
            self.assertEqual(r["stats"]["estimatedTextRows"], 0)
            self.assertEqual(len(r["ocr"]["lines"]), 0)
            self.assertEqual(r["ocr"]["tofuCount"], 0)

    def test_missing_image(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "missing.png"
            out = run(str(missing))
            self.assertEqual(out.returncode, 3)
            self.assertIn("error", out.stdout)

    def test_unknown_tier_is_a_usage_error(self):
        with tempfile.TemporaryDirectory() as td:
            out = run("--tier", "bogus-tier", f"{td}/none.png")
            self.assertEqual(out.returncode, 2)
            self.assertIn("invalid choice", out.stderr)

    def test_usage_error(self):
        out = run()
        self.assertEqual(out.returncode, 2)


class RetryTests(unittest.TestCase):
    """Gate: only the default tier, rows>=4 after excluding wide solid bands,
    and lines <= rows/2. The retry wins only on strictly more lines."""

    @staticmethod
    def case(rows, lines, solid_row_bands=0, available=True):
        stats = {"estimatedTextRows": rows, "solidRowBands": solid_row_bands}
        ocr = {"available": available, "lines": [{}] * lines}
        return stats, ocr

    def test_gate(self):
        f = lambda rows, lines, solid=0: should_retry(*self.case(rows, lines, solid), "v6-small")
        self.assertTrue(f(20, 5))   # dense table missed by det
        self.assertTrue(f(4, 0))    # text-like bands, nothing found
        self.assertTrue(f(10, 5))   # half is the boundary (<= semantics)
        self.assertFalse(f(10, 6))
        self.assertFalse(f(5, 3))   # graphics inflate the projection without adding text rows
        self.assertFalse(f(3, 0))   # too few bands
        self.assertFalse(f(6, 0, 6))  # wide rules and cards are excluded from the count
        self.assertFalse(f(12, 6, 6))
        self.assertTrue(f(16, 5, 6))

    def test_only_the_default_tier_retries(self):
        stats, ocr = self.case(20, 5)
        self.assertFalse(should_retry(stats, ocr, "v6-medium"))
        self.assertFalse(should_retry(stats, ocr, "v4-mobile"))
        self.assertFalse(should_retry(stats, {**ocr, "available": False}, "v6-small"))

    def run_main(self, lines_by_tier, *flags):
        calls, lane = fake_ocr(lines_by_tier)
        with tempfile.TemporaryDirectory() as td:
            p = f"{td}/rows.png"
            img = Image.new("RGB", (400, 60 + 40 * 6), (255, 255, 255))
            d = ImageDraw.Draw(img)
            font = ImageFont.load_default(size=24)
            for i in range(6):
                d.text((20, 20 + i * 40), f"ROW {i} 1234", font=font, fill=(0, 0, 0))
            img.save(p)
            argv = ["analyze.py", *flags, p]
            stdout = io.StringIO()
            with patch.object(sys, "argv", argv), patch("analyze.lane1", side_effect=lane), redirect_stdout(stdout):
                self.assertEqual(main(), 0)
        return calls, stdout.getvalue()

    def test_retry_runs_once_and_the_better_tier_wins(self):
        calls, out = self.run_main({"v6-medium": 6})
        self.assertEqual(calls, ["v6-small", "v6-medium"])
        self.assertIn("tier=v6-medium", out)
        self.assertIn("[ocr] 6 lines", out)

    def test_retry_keeps_the_first_pass_when_not_better(self):
        calls, out = self.run_main({})
        self.assertEqual(calls, ["v6-small", "v6-medium"])
        self.assertNotIn("tier=", out)
        self.assertIn("[ocr] 0 lines", out)

    def test_no_retry_flag(self):
        calls, out = self.run_main({"v6-medium": 6}, "--no-retry")
        self.assertEqual(calls, ["v6-small"])
        self.assertIn("[ocr] 0 lines", out)


class FormatTests(unittest.TestCase):
    """Rendering contract of the text report (ported from the former router tests)."""

    AX = {
        "stats": {"width": 800, "height": 300, "theme": "dark", "dominantColors": [{"hex": "#101014", "share": 0.8}], "estimatedTextRows": 5},
        "ocr": {
            "available": True, "tier": "v6-small", "columns": 2, "cjkShare": 0.61,
            "tables": [{"rows": [[0, 1], [2, 3]]}], "avgConf": 0.9, "tofuCount": 0, "text": "",
            "lines": [
                {"conf": 0.99, "text": "名称", "box": [10, 20, 60, 40], "cjk": 1},
                {"conf": 0.98, "text": "数值", "box": [200, 20, 250, 40], "cjk": 1},
                {"conf": 0.99, "text": "资金", "box": [10, 60, 60, 80], "cjk": 1},
                {"conf": 0.97, "text": "430", "box": [200, 60, 240, 80], "cjk": 0},
                {"conf": 0.42, "text": "低置信行", "box": [10, 120, 90, 140], "cjk": 1},
            ],
        },
    }

    def test_header_and_stats(self):
        out = format_analysis(self.AX)
        self.assertEqual(out.splitlines()[0], "[stats] 800x300 dark-theme rows≈5 colors=#101014(80%)")
        self.assertIn("[ocr] 5 lines, avgConf=0.9, cjk=61%, cols=2", out)

    def test_table_and_markers(self):
        out = format_analysis(self.AX)
        self.assertIn("| 名称 | 数值 |\n| --- | --- |\n| 资金 | 430 |", out)
        self.assertNotIn("[@10,20→60,40]", out)  # table lines are not repeated inline
        self.assertIn("[@10,120→90,140] 低置信行 ⟨0.42⟩", out)
        self.assertNotIn("名称 ⟨", out)

    def test_pipe_in_cell_is_escaped(self):
        out = format_analysis({"ocr": {"available": True, "lines": [{"conf": 0.99, "text": "a|b"}], "tables": [{"rows": [[0, 0]]}]}})
        self.assertIn("| a\\|b | a\\|b |", out)

    def test_tier_tag_only_for_non_default_tier(self):
        base = {"available": True, "lines": [{"conf": 0.99, "text": "x"}], "tables": [], "avgConf": 0.99, "tofuCount": 0, "text": ""}
        self.assertIn("tier=v6-medium", format_analysis({"ocr": {**base, "tier": "v6-medium"}}))
        self.assertNotIn("tier=", format_analysis({"ocr": {**base, "tier": "v6-small"}}))

    def test_structure_and_grid(self):
        stats = {
            "width": 800, "height": 600, "theme": "dark", "dominantColors": [{"hex": "#101014", "share": 0.8}], "estimatedTextRows": 5,
            "bg": "#101014", "ink": "#e8e8e8", "colorfulness": "low", "columns": 2, "rowGap": 26, "rowGapRegular": True,
            "accent": [{"hex": "#ff5c5c", "share": 0.03}], "grid": {"cols": 4, "rows": 2, "cells": ["·▒▓R", "▓▓░·"]},
        }
        out = format_analysis({"stats": stats})
        self.assertEqual(out.splitlines()[1], "[structure] bg=#101014 ink=#e8e8e8 colorfulness=low accent=#ff5c5c(3%) cols=2 rowGap≈26px(regular)")
        self.assertIn("[grid 4x2]\n·▒▓R\n▓▓░·", out)
        self.assertNotIn("[ocr]", out)  # stats-only: no OCR section

    def test_blobs_token(self):
        ocr = {"available": True, "lines": [], "tables": [], "avgConf": None, "tofuCount": 0, "text": ""}
        small = {"width": 800, "height": 600, "theme": "dark", "dominantColors": [], "estimatedTextRows": 3}
        out = format_analysis({"stats": {**small, "blobs": {"count": 24, "size": "small", "uniform": True, "skew": "left"}}, "ocr": ocr})
        self.assertIn("blobs=24 small-uniform left", out)
        out = format_analysis({"stats": {**small, "blobs": {"count": 1, "size": "large", "uniform": None, "skew": None}}, "ocr": ocr})
        self.assertIn("blobs=1 large", out)

    def test_trivial_structure_stays_silent(self):
        out = format_analysis({"stats": {"width": 800, "height": 600, "theme": "dark", "dominantColors": [], "estimatedTextRows": 0}})
        self.assertNotIn("[structure]", out)
        self.assertNotIn("[grid", out)

    def test_line_without_box(self):
        out = format_analysis({"ocr": {"available": True, "lines": [{"conf": 1.0, "text": "hello"}], "avgConf": 1, "tofuCount": 0, "text": "", "tables": []}})
        self.assertIn(" hello", out)


if __name__ == "__main__":
    unittest.main()
