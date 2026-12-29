"""End-to-end checks against the standalone PDF CLI."""
from contextlib import chdir
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image, ImageChops
import pypdfium2 as pdfium
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject, BooleanObject, ContentStream, DecodedStreamObject, DictionaryObject, NameObject as Key,
    NullObject, NumberObject, RectangleObject, TextStringObject,
)

import samples

SCRIPT = Path(__file__).resolve().parents[3] / "skills/pdf/scripts/pages.py"
FONT = Path(os.environ["OFFICE_CJK_FONT"]).resolve() if os.getenv("OFFICE_CJK_FONT") else None
PRINT = os.getenv("OFFICE_PDF_PRINT") == "1"
NOTE = ("Bring a copy of the form and label the draft with a project number. "
        + "Inspect all pages in order. "*5 + "Leave the file at the desk. FINAL ")


def pages(*args, error=None, small=None):
    result = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, encoding="utf-8", timeout=45)
    if error:
        assert result.returncode == 1 and error in result.stderr and "Traceback" not in result.stderr, result
        assert not Path(args[-1]).exists()
        return
    assert result.returncode == 0, result
    if small is not None:
        assert ("below 7 pt" in result.stderr) == small, result.stderr
    return [json.loads(line) for line in result.stdout.splitlines()]


def loaded_modules(*args):
    result = subprocess.run([sys.executable, "-X", "importtime", SCRIPT, *args],
                            capture_output=True, text=True, timeout=45)
    assert result.returncode == 0, result.stderr[-400:]
    return {line.split("|")[-1].strip().split(".")[0] for line in result.stderr.splitlines()}


def render(path, index=0, *, mode=None):
    with pdfium.PdfDocument(path) as doc:
        doc.init_forms()
        return doc[index].render(scale=2, optimize_mode=mode).to_pil().convert("RGB")


def check_proof(folder, path, *numbers):
    expected = {f"page-{n:04}.png" for n in numbers}
    assert {p.name for p in Path(folder).iterdir()} == expected
    for n in numbers:
        with Image.open(Path(folder)/f"page-{n:04}.png") as image:
            actual = image.convert("RGB")
            reference = render(path, n-1)
            assert actual.size == reference.size and not ImageChops.difference(actual, reference).getbbox()


def print_view(path, index=0):
    """Rasterize one page via PostScript without accessing a print queue."""
    with TemporaryDirectory() as folder:
        ps, png = Path(folder)/"page.ps", Path(folder)/"page.png"
        page = str(index+1)
        subprocess.run(["pdftops", "-f", page, "-l", page, "-origpagesizes", "-level3", path, ps],
                       check=True, timeout=20)
        subprocess.run(["gs", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-q", "-sDEVICE=png16m",
                        "-r144", f"-sOutputFile={png}", ps], check=True, timeout=20)
        with Image.open(png) as image:
            return image.convert("RGB")


def write(name, value):
    Path(name).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return name


def blank_venue(writer):
    venue = writer.pages[1]["/Annots"][0].get_object()
    empty = DecodedStreamObject()
    empty[Key("/BBox")] = venue["/AP"]["/N"]["/BBox"]
    empty.set_data(b"")
    venue["/AP"][Key("/N")] = writer._add_object(empty)


def check_mark(path, original, rect):
    with Image.open(path) as marked:
        diff = ImageChops.difference(marked.convert("RGB"), original)
    l, t, r, b = (round(p*2) for p in rect)
    for x, y in [(l, t), (r, t), (l, b), (r, b)]:
        assert diff.crop((x-2, y-2, x+3, y+3)).getbbox(), (x, y)


class Applications(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        samples.application()
        samples.instructions()
        samples.registration()
        samples.subscription()
        samples.badges()
        samples.orientations()
        samples.ticket()
        samples.handout()
        samples.ballot()
        cls.originals = {p: p.read_bytes() for p in Path(".").glob("*.pdf")}
        cls.values = write("values.json", {"slot": "/PM", "site": "E"})

    @classmethod
    def tearDownClass(cls):
        for path, data in cls.originals.items():
            assert path.read_bytes() == data, path

    def test_rulers_on_static_page(self):
        info, = pages("preview", "application.pdf", "ruler", "--grid", "--pages", "2", "--dpi", "144")
        self.assertEqual((info["page"], info["size"], info["boxes"]), (2, [380, 300], []))
        self.assertEqual(info["page_px"], [760, 600])
        dx, dy = info["origin_px"]
        with Image.open("ruler/page-0002.png") as grid:
            self.assertEqual(grid.size, (760+2*dx, 600+2*dy))
            # Interior of an empty field. Major rules carry more ink than minor rules.
            red = [grid.getpixel((dx+x, dy+147))[0] for x in (200, 220, 222)]
            self.assertLess(red[0], red[1])
            self.assertLess(red[1], red[2])
        self.assertFalse(Path("ruler/page-0001.png").exists())
        plan = write("ruler.json", [dict(page=2, box=[70, 56, 216, 86])])
        info, = pages("preview", "application.pdf", "grid-box", "--grid", "--boxes", plan, "--pages", "2")
        self.assertEqual(info["boxes"], [{"id": 1, "box": [70, 56, 216, 86]}])

    @unittest.skipUnless(FONT, "set OFFICE_CJK_FONT for mixed-script placement")
    def test_overlay_font_fallback(self):
        import reportlab
        latin = Path(reportlab.__file__).parent/"fonts/Vera.ttf"
        text = "München 李明 A36"
        plan = write("mixed.json", [dict(page=2, box=[70, 56, 216, 86], text=text, align=1)])
        pages("overlay", "application.pdf", plan, "--font", latin, "no-glyph.pdf", error="--font")
        pages("overlay", "application.pdf", plan, "mixed.pdf", "--font", latin, "--font", FONT)
        self.assertIn(text, PdfReader("mixed.pdf").pages[1].extract_text())
        self.assertIsNone(ImageChops.difference(render("mixed.pdf"), render("application.pdf")).getbbox())
        ink = ImageChops.difference(render("mixed.pdf", 1), render("application.pdf", 1))
        l, t, r, b = ink.getbbox()
        self.assertTrue(140 <= l < r <= 432 and 112 <= t < b <= 172)

    def test_tight_static_entries(self):
        import reportlab
        latin = Path(reportlab.__file__).parent/"fonts/Vera.ttf"
        entries = [dict(page=2, box=[73, 58, 147, 66], text="Été 014", align=1),
                   dict(page=2, box=[134, 58, 210, 66], text="ID-23", align=1),
                   dict(page=2, box=[76, 67, 211, 84], text="Ref 120-A\nReceipt 245", align=1)]
        plan = write("compact.json", entries)
        pages("overlay", "application.pdf", plan, "--font", latin, "strict.pdf", error="overlapping")
        pages("overlay", "application.pdf", plan, "tight.pdf", "--font", latin, "--fit", "--proof", "tight")
        check_proof("tight", "tight.pdf", 2)
        text = PdfReader("tight.pdf").pages[1].extract_text()
        for word in ("Été 014", "ID-23", "Ref 120-A", "Receipt 245"):
            self.assertIn(word, text)
        for view in [render] + ([print_view] if PRINT else []):
            before, after = view("application.pdf", 1), view("tight.pdf", 1)
            ink = ImageChops.difference(before, after)
            l, t, r, b = ink.getbbox()
            self.assertTrue(145 <= l < r <= 423 and 115 <= t < b <= 169, (l, t, r, b))
            for region in ((150, 116, 266, 132), (296, 116, 420, 132),
                           (152, 134, 422, 151), (152, 151, 422, 168)):
                self.assertIsNotNone(ink.crop(region).getbbox())
        self.assertIsNone(ImageChops.difference(render("application.pdf"), render("tight.pdf")).getbbox())

    def test_fit_default_font_in_adjacent_rows(self):
        doc = PdfWriter()
        for _ in range(3):
            doc.add_blank_page(120, 60)
        doc.write("rows.pdf")
        # Render touching rows separately so pixels painted by both remain detectable.
        plan = write("rows.json", [
            dict(page=1, box=[20, 20, 70, 30], text="g12"),
            dict(page=2, box=[20, 30, 70, 40], text="$25.00"),
            dict(page=3, box=[10, 10, 17, 31], text="AB", size=10),
            dict(page=3, box=[30, 10, 41, 20], text="AB", size=10),
        ])
        pages("overlay", "rows.pdf", plan, "rows-filled.pdf", "--fit")
        with pdfium.PdfDocument("rows-filled.pdf") as pdf:
            top, bottom, fit = [page.render(scale=8).to_pil().convert("L").point([255]*100+[0]*156)
                                for page in pdf]
        self.assertLessEqual(top.getbbox()[3], 30*8)
        self.assertGreaterEqual(bottom.getbbox()[1], 30*8)
        self.assertIsNone(ImageChops.darker(top, bottom).getbbox())
        # The first pair wraps, the second fits on one line by horizontal scaling.
        for region in ((80, 80, 136, 160), (80, 168, 136, 248), (240, 80, 328, 160)):
            self.assertIsNotNone(fit.crop(region).getbbox())
        self.assertLessEqual(fit.getbbox()[2], 41*8)
        self.assertEqual("".join(PdfReader("rows-filled.pdf").pages[2].extract_text().split()), "ABAB")

    def test_small_static_text_is_advisory(self):
        for mode, args in (("plain", []), ("fit", ["--fit"])):
            entries = [dict(page=1, box=[40, 80, 100, 97], text="C-015", size=6),
                       dict(page=1, box=[40, 110, 74, 119], text="WWWWWWWW")]
            plan = write("small.json", entries)
            dest = mode+"-small.pdf"
            pages("overlay", "application.pdf", plan, dest, *args, small=True)
            sizes = {}
            PdfReader(dest).pages[0].extract_text(
                visitor_text=lambda s, cm, tm, font, pt: sizes.update({s.strip(): pt}) if s.strip() else None)
            self.assertEqual(sizes["C-015"], 6)
            self.assertTrue(0 < sizes["WWWWWWWW"] < 7)
            for view in [render] + ([print_view] if PRINT else []):
                ink = ImageChops.difference(view("application.pdf"), view(dest))
                for entry in entries:
                    self.assertIsNotNone(ink.crop(tuple(n*2 for n in entry["box"])).getbbox())
            plan = write("guide.json", [dict(entries[0], size=7)])
            pages("overlay", "application.pdf", plan, mode+"-guide.pdf", *args, small=False)

    def test_tight_static_failures(self):
        item = dict(page=1, box=[30, 30, 130, 44], text="Code", align=1)
        for items, message in (([item, item], "overlapping"), ([dict(item, size=0)], "positive"),
                               ([dict(item, size=1e-9)], "zero"),
                               ([dict(item, text="W"*90, size=6)], "overflow"),
                               ([dict(item, text="名字")], "--font"),
                               ([dict(item, box=[-1, 30, 130, 44])], "outside"),
                               ([dict(page=1, box=item["box"])], "missing text")):
            with self.subTest(error=message):
                plan = write("invalid-tight.json", items)
                pages("overlay", "application.pdf", plan, "--fit", "--proof", "reject-proof",
                      "reject.pdf", error=message)
                self.assertFalse(Path("reject-proof").exists())

    def test_application(self):
        layout, = pages("layout", "application.pdf", "--pages", "2")
        box, = layout["rectangles"]
        self.assertEqual(box, [70, 56, 216, 86])
        self.assertEqual(layout["lines"], [[22, 108, 345, 108]])
        self.assertEqual(next(w["box"][0] for w in layout["words"] if w["text"] == "Name"), 22)
        name = "林小舟" if FONT else "Lin"
        plan = write("entries.json", [dict(page=2, box=box, text=name, align=1, size=12)])
        original = render("application.pdf", 1)
        info, = pages("preview", "application.pdf", "plan", "--boxes", plan, "--pages", "2", "--dpi", "144")
        self.assertNotIn(name, str(info))
        self.assertEqual(info["boxes"][0]["box"], box)
        self.assertEqual(list(Path("plan").iterdir()), [Path("plan/page-0002.png")])
        check_mark("plan/page-0002.png", original, box)
        pages("overlay", "application.pdf", plan, "named.pdf", "--proof", "named", *(["--font", FONT] if FONT else []))
        check_proof("named", "named.pdf", 2)
        pdf = PdfReader("named.pdf")
        self.assertEqual(len(pdf.pages), 2)
        self.assertIn(name, pdf.pages[1].extract_text())
        self.assertEqual(pdf.pages[1].rotation, 90)
        self.assertEqual(list(pdf.pages[1].cropbox), [24, 70, 324, 450])
        self.assertIsNone(ImageChops.difference(render("application.pdf"), render("named.pdf")).getbbox())
        ink = ImageChops.difference(original, render("named.pdf", 1))
        l, t, r, b = ink.getbbox()
        self.assertTrue(140 < l < r < 432 and 112 < t < b < 172, (l, t, r, b))
        if FONT:
            for x in (250, 274, 298):
                self.assertIsNotNone(ink.crop((x+1, 116, x+23, 168)).getbbox())

    def test_orientations(self):
        layout = pages("layout", "orientations.pdf")
        self.assertEqual([p["rectangles"] for p in layout], [[[70, 56, 216, 86]]] * 4)
        entries = [dict(page=p["page"], box=p["rectangles"][0], text="Z") for p in layout]
        pages("overlay", "orientations.pdf", write("turns.json", entries), "turns.pdf")
        for i, page in enumerate(PdfReader("turns.pdf").pages):
            self.assertEqual(page.rotation, i*90)
            self.assertEqual(list(page["/Annots"][0].get_object()["/Rect"]), [50, 80, 60, 90])
            ink = ImageChops.difference(render("orientations.pdf", i), render("turns.pdf", i))
            l, t, r, b = ink.getbbox()
            self.assertTrue(140 < l < r < 432 and 112 < t < b < 172, (i, l, t, r, b))

    def test_widget_locations(self):
        writer = PdfWriter(clone_from="registration.pdf")
        page = writer.pages[0]
        page.cropbox = RectangleObject([15, 20, 405, 265])
        page.rotate(90)
        writer.write("rotated.pdf")
        original = render("rotated.pdf")
        preview, = pages("preview", "rotated.pdf", "marks", "--pages", "1", "--dpi", "144")
        self.assertNotIn("KEEP-007", str(preview))
        self.assertEqual([b["field"] for b in preview["boxes"]], ["slot", "slot", "site", "serial"])
        self.assertEqual([b["options"] for b in preview["boxes"][:2]], [["/AM"], ["/PM"]])
        for mark, box in zip(preview["boxes"], [[174, 100, 192, 118], [174, 190, 192, 208],
                                                 [122, 100, 148, 250], [71, 100, 97, 250]], strict=True):
            self.assertEqual(mark["box"], box)
            check_mark("marks/page-0001.png", original, box)

    def test_form_versions(self):
        samples.workshops("v13-list.pdf", multiple=True)
        plan = write("versions.json", {"course": ["TS10", "TS11"]})
        pages("fill", "v13-list.pdf", plan, "v14.pdf")
        self.assertEqual(PdfReader("v14.pdf").pdf_header, "%PDF-1.4")
        pages("fill", "badges.pdf", write("comb.json", {"pin90": "09876"}), "v15.pdf")
        self.assertEqual(PdfReader("v15.pdf").pdf_header, "%PDF-1.5")
        pages("fill", "v13-list.pdf", plan, "--flatten", "v13-static.pdf")
        self.assertEqual(PdfReader("v13-static.pdf").pdf_header, "%PDF-1.3")
        newer = PdfWriter(clone_from="v13-list.pdf")
        newer.pdf_header = "%PDF-1.7"
        newer.write("v17-list.pdf")
        pages("fill", "v17-list.pdf", plan, "--final", "v17-after.pdf")
        self.assertEqual(PdfReader("v17-after.pdf").pdf_header, "%PDF-1.7")

    def test_preserve_version(self):
        writer = PdfWriter(clone_from="application.pdf")
        writer.pdf_header = "%PDF-2.0"
        writer.write("v20.pdf")
        pages("rotate", "v20.pdf", "--pages", "2", "--degrees", "90", "-o", "v20-rotated.pdf")
        entries = write("v20.json", [dict(page=2, box=[70, 56, 216, 86], text="A")])
        pages("overlay", "v20.pdf", entries, "v20-overlay.pdf")
        for path in ("v20-rotated.pdf", "v20-overlay.pdf"):
            self.assertEqual(PdfReader(path).pdf_header, "%PDF-2.0")
        writer.pdf_header = "%PDF-1.4"
        writer.root_object[Key("/Version")] = Key("/2.0")
        writer.write("override.pdf")
        pages("assemble", "override.pdf", "application.pdf", "--pages", "2", "-o", "combined.pdf")
        self.assertEqual(PdfReader("combined.pdf").pdf_header, "%PDF-2.0")

    def test_retired_appearances(self):
        for flag, path in (("--final", "finalized.pdf"), ("--flatten", "archived.pdf")):
            with self.subTest(mode=flag):
                pages("fill", "registration.pdf", self.values, flag, path)
                doc = PdfReader(path)
                # Check the serialized objects, including content unreachable from the catalog.
                objects = [doc.get_object(n) for n in doc.xref[0] if n]
                forms = [obj.get_data() for obj in objects
                         if isinstance(obj, dict) and obj.get("/Subtype") == "/Form"]
                self.assertTrue(any(b"East Wing" in stream for stream in forms))
                self.assertFalse(any(b"West Hall" in stream for stream in forms))
                if flag == "--flatten":
                    self.assertFalse(any(isinstance(obj, dict) and "/FT" in obj for obj in objects))
                else:
                    site = doc.pages[0]["/Annots"][2].get_object()
                    self.assertEqual((site["/V"], site["/DV"]), ("E", "W"))
                    self.assertEqual(site["/Opt"][0], ["W", "West Hall"])

    def test_registration(self):
        pages("fill", "registration.pdf", self.values, "edit.pdf")
        pages("fill", "registration.pdf", self.values, "print.pdf", "--flatten")
        edit, flat = PdfReader("edit.pdf"), PdfReader("print.pdf")
        fields = edit.get_fields()
        self.assertEqual({n: f["/V"] for n, f in fields.items()},
                         {"slot": "/PM", "site": "E", "serial": "KEEP-007"})
        am, pm, site, serial, link = [a.get_object() for a in edit.pages[0]["/Annots"]]
        self.assertEqual([am["/AS"], pm["/AS"]], ["/Off", "/PM"])
        self.assertEqual(list(site["/I"]), [1])
        self.assertIn(b"East Wing", site["/AP"]["/N"].get_data())
        old_serial = PdfReader("registration.pdf").pages[0]["/Annots"][3].get_object()
        self.assertEqual(serial["/AP"]["/N"].get_data(), old_serial["/AP"]["/N"].get_data())
        self.assertNotIn("/AcroForm", flat.root_object)
        remaining, = flat.pages[0]["/Annots"]
        self.assertEqual(remaining.get_object()["/A"]["/URI"], link["/A"]["/URI"])
        for text in ("East Wing", "KEEP-007"):
            self.assertIn(text, flat.pages[0].extract_text())
        for path in ("edit.pdf", "print.pdf"):
            marked = render(path).convert("L")
            self.assertGreater(marked.getpixel((248, 154)), 150, path)
            self.assertLess(marked.getpixel((428, 154)), 80, path)
            for top in (224, 326):
                self.assertLess(marked.crop((238, top+6, 350, top+46)).getextrema()[0], 80, path)
        if PRINT:
            proof = print_view("edit.pdf")
            self.assertEqual(proof.size, (840, 560))
            gray = proof.convert("L")
            self.assertGreater(gray.getpixel((248, 154)), 150)
            self.assertLess(gray.getpixel((428, 154)), 80)
            self.assertIsNone(ImageChops.difference(proof, print_view("print.pdf")).getbbox())

    def test_screen_only_widget(self):
        writer = PdfWriter(clone_from="registration.pdf")
        serial = writer.pages[0]["/Annots"][3].get_object()
        serial[Key("/F")] = NumberObject(16)  # NoRotate, without Print.
        writer.write("screen.pdf")
        source = Path("screen.pdf").read_bytes()
        plan = write("screen.json", {"serial": "REF-318"})
        pages("fill", "screen.pdf", plan, "screen-edit.pdf")
        doc = PdfReader("screen-edit.pdf")
        self.assertEqual(doc.get_fields()["serial"]["/V"], "REF-318")
        self.assertEqual(doc.pages[0]["/Annots"][3].get_object()["/F"], 16)
        self.assertLess(render("screen-edit.pdf").convert("L").crop((238, 332, 350, 372)).getextrema()[0], 80)
        if PRINT:
            region = print_view("screen-edit.pdf").convert("L").crop((238, 332, 350, 372))
            self.assertEqual(region.getextrema(), (255, 255))
        pages("fill", "screen.pdf", plan, "--flatten", "screen-print.pdf", error="printing disabled")
        info, = pages("inspect", "screen-edit.pdf", "--pages", "1")
        self.assertFalse(info["fields"]["serial"]["widgets"][0]["print_enabled"])
        self.assertTrue(info["fields"]["site"]["widgets"][0]["print_enabled"])
        marks, = pages("preview", "screen.pdf", "screen-boxes")
        self.assertEqual([b["field"] for b in marks["boxes"] if not b["print_enabled"]], ["serial"])
        self.assertEqual(Path("screen.pdf").read_bytes(), source)

    def test_screen_only_on_another_page(self):
        writer = PdfWriter(clone_from="ticket.pdf")
        writer.pages[1]["/Annots"][0].get_object().pop("/F")
        writer.write("screen-tickets.pdf")
        edit = write("screen-ticket.json", {"ticket": "C-308"})
        args = ["fill", "screen-tickets.pdf", edit]
        result = subprocess.run([sys.executable, SCRIPT, *args, "--final", "screen-final.pdf"],
                                capture_output=True, text=True, timeout=45, check=True)
        self.assertIn("printing disabled on pages 2", result.stderr)
        self.assertNotIn("Hall 1", result.stderr)
        self.assertEqual(PdfReader("screen-final.pdf").get_fields()["venue"]["/V"], "Hall 1")
        pages(*args, "--flatten", "screen-ticket-print.pdf", error="printing disabled on pages 2")

    def test_optional_checkbox_off(self):
        writer = PdfWriter(clone_from="subscription.pdf")
        box = writer.pages[0]["/Annots"][0].get_object()
        for key in ("/N", "/D", "/R"):
            box["/AP"][key].pop("/Off", None)
        writer.write("no-off.pdf")
        original = Path("no-off.pdf").read_bytes()
        plan = write("off.json", {"updates": "/Off"})
        pages("fill", "subscription.pdf", plan, "expected-off.pdf")
        pages("fill", "no-off.pdf", plan, "--final", "unchecked.pdf")
        pages("fill", "no-off.pdf", plan, "--flatten", "unchecked-flat.pdf")
        doc = PdfReader("unchecked.pdf")
        self.assertEqual(doc.get_fields()["updates"]["/V"], "/Off")
        self.assertEqual(doc.pages[0]["/Annots"][0].get_object()["/AS"], "/Off")
        self.assertEqual(doc.get_fields()["code"]["/V"], "KEEP")
        self.assertIsNone(PdfReader("unchecked-flat.pdf").get_fields())
        for path in ("unchecked.pdf", "unchecked-flat.pdf"):
            page = render(path).convert("L")
            self.assertGreater(page.crop((86, 154, 114, 182)).getextrema()[0], 180)
            self.assertLess(page.getpixel((83, 168)), 80)  # Original 2 pt border.
            if PRINT:
                self.assertIsNone(ImageChops.difference(print_view("expected-off.pdf"), print_view(path)).getbbox())
        pages("fill", "unchecked.pdf", write("on.json", {"updates": "/Yes"}), "checked.pdf")
        self.assertIsNone(ImageChops.difference(render("no-off.pdf"), render("checked.pdf")).getbbox())
        box[Key("/V")] = box[Key("/AS")] = Key("/Off")
        writer.write("already-off.pdf")
        pages("fill", "already-off.pdf", write("other-code.json", {"code": "NEXT"}), "--flatten", "other-code.pdf")
        region = (76, 144, 124, 192)
        self.assertIsNone(ImageChops.difference(render("other-code.pdf").crop(region),
                                               render("expected-off.pdf").crop(region)).getbbox())
        box.pop("/BS")
        box[Key("/Border")] = ArrayObject(map(NumberObject, (0, 0, 2)))
        writer.write("legacy-box.pdf")
        pages("fill", "legacy-box.pdf", plan, "legacy-off.pdf")
        self.assertIsNone(ImageChops.difference(render("unchecked.pdf"), render("legacy-off.pdf")).getbbox())
        box[Key("/Border")][0] = NumberObject(2)
        writer.write("rounded-box.pdf")
        pages("fill", "rounded-box.pdf", plan, "rounded-off.pdf", error="styled checkbox")
        self.assertEqual(Path("no-off.pdf").read_bytes(), original)

    def test_explicit_third_button_state(self):
        writer = PdfWriter(clone_from="subscription.pdf")
        normal = writer.pages[0]["/Annots"][0].get_object()["/AP"]["/N"]
        dash = DecodedStreamObject()
        dash[Key("/Type")] = Key("/XObject")
        dash[Key("/Subtype")] = Key("/Form")
        dash[Key("/BBox")] = RectangleObject([0, 0, 20, 20])
        dash.set_data(b"q 1 g 0 0 20 20 re f 0 G 0.5 0.5 19 19 re S 0 g 4 9 12 2 re f Q")
        normal[Key("/Later")] = writer._add_object(dash)
        writer.write("three-states.pdf")
        info, = pages("inspect", "three-states.pdf")
        self.assertCountEqual(info["fields"]["updates"]["options"], ["/Yes", "/Off", "/Later"])
        plan = write("later.json", {"updates": "/Later"})
        pages("fill", "three-states.pdf", plan, "--final", "later.pdf")
        doc = PdfReader("later.pdf")
        self.assertEqual(doc.get_fields()["updates"]["/V"], "/Later")
        self.assertEqual(doc.pages[0]["/Annots"][0].get_object()["/AS"], "/Later")
        self.assertEqual(doc.get_fields()["code"]["/V"], "KEEP")
        for view in ([render, print_view] if PRINT else [render]):
            page = view("later.pdf").convert("L")
            self.assertEqual([page.getpixel((100, y)) for y in (159, 168, 177)], [255, 0, 255])

    def test_refusals(self):
        for kind in ("ambiguous", "hidden", "empty"):
            with self.subTest(kind=kind):
                writer = PdfWriter(clone_from="registration.pdf")
                widgets = [ref.get_object() for ref in writer.pages[0]["/Annots"]]
                if kind == "ambiguous":
                    widgets[3][Key("/T")] = TextStringObject("site")
                elif kind == "hidden":
                    widgets[2][Key("/F")] = NumberObject(2)
                else:
                    normal = widgets[1]["/AP"]["/N"]
                    empty = DecodedStreamObject()
                    empty[Key("/BBox")] = normal["/PM"]["/BBox"]
                    empty.set_data(b"")
                    normal[Key("/PM")] = writer._add_object(empty)
                writer.write(kind+".pdf")
                pages("fill", kind+".pdf", self.values, kind+"-out.pdf", error=kind)

    def test_cropped_widget(self):
        writer = PdfWriter(clone_from="registration.pdf")
        writer.pages[0].cropbox = RectangleObject([0, 120, 420, 280])
        writer.write("cropped.pdf")
        result, = pages("preview", "cropped.pdf", "cropped-marks", "--pages", "1")
        self.assertEqual([b["field"] for b in result["boxes"]], ["slot", "slot", "site"])
        self.assertEqual(result["skipped"][0]["field"], "serial")
        pages("fill", "cropped.pdf", write("serial.json", {"serial": "NEW"}), "invisible.pdf", error="outside")
        pages("fill", "cropped.pdf", self.values, "visible.pdf")
        pages("fill", "cropped.pdf", self.values, "--flatten", "cut.pdf", error="outside")

    def test_local_edit(self):
        writer = PdfWriter(clone_from="ticket.pdf")
        venue = writer.pages[1]["/Annots"][0].get_object()
        venue["/Opt"].append(TextStringObject("Hall 2"))
        writer.write("options.pdf")
        info, = pages("inspect", "options.pdf", "--pages", "1")
        self.assertEqual(list(info["fields"]), ["ticket"])
        changes = write("ticket.json", {"ticket": "C-305"})
        pages("fill", "options.pdf", changes, "local.pdf")
        after = PdfReader("local.pdf")
        self.assertEqual(after.get_fields()["ticket"]["/V"], "C-305")
        untouched = after.pages[1]["/Annots"][0].get_object()
        for key in ("/Opt", "/V"):
            self.assertEqual(untouched[key], venue[key])
        self.assertIsNone(ImageChops.difference(render("options.pdf", 1), render("local.pdf", 1)).getbbox())
        pages("fill", "options.pdf", changes, "--final", "options-final.pdf", error="ambiguous choice")
        pages("fill", "options.pdf", write("venue.json", {"venue": "Hall 2"}), "bad-choice.pdf",
              error="ambiguous choice")

    def test_plain_choices(self):
        writer = PdfWriter(clone_from="ticket.pdf")
        page = writer.pages[1]
        venue = page["/Annots"][0].get_object()
        venue["/Opt"].append(TextStringObject("A"))
        page[Key("/Annots")] = writer._add_object(page["/Annots"])
        writer.write("plain-choices.pdf")
        info, = pages("inspect", "plain-choices.pdf", "--pages", "2")
        choices = ["Hall 1", "Hall 2", "A"]
        self.assertEqual(info["fields"]["venue"]["labels"], {v: v for v in choices})
        for i, label in enumerate(choices[1:], 1):
            plan = write("place.json", {"venue": label})
            dest = f"venue-{i}.pdf"
            pages("fill", "plain-choices.pdf", plan, dest, "--final")
            pdf = PdfReader(dest)
            field = pdf.pages[1]["/Annots"][0].get_object()
            self.assertEqual(field["/V"], label)
            self.assertEqual(field["/I"], [i])
            self.assertIn(f"({label}) Tj".encode(), field["/AP"]["/N"].get_data())
            self.assertEqual(pdf.get_fields()["ticket"]["/V"], "OLD")

    def test_scrollable_choices(self):
        for name, value in (("plain", "Session 12"), ("pair", "TS12")):
            with self.subTest(name=name):
                source, edit, static = (f"{name}-{suffix}.pdf" for suffix in ("list", "edit", "static"))
                samples.workshops(source, paired=name == "pair")
                original = Path(source).read_bytes()
                args = ["fill", source, write("last.json", {"course": value})]
                pages(*args, "--final", edit)
                doc = PdfReader(edit)
                field = doc.pages[0]["/Annots"][0].get_object()
                self.assertEqual(field["/V"], value)
                self.assertEqual(field["/I"], [11])
                self.assertEqual(field["/TI"], 8)
                self.assertEqual(field["/Opt"], PdfReader(source).get_fields()["course"]["/Opt"])
                self.assertEqual(doc.get_fields()["code"]["/V"], "KEEP")
                labels = [f"Session {n:02}" for n in (9, 10, 11, 12)]
                self.assertEqual(doc.pages[0].extract_xform_text(field["/AP"]["/N"]).split(), " ".join(labels).split())
                pages(*args, "--flatten", static)
                self.assertFalse(PdfReader(static).get_fields())
                self.assertEqual(Path(source).read_bytes(), original)
                for view in [render] + ([print_view] if PRINT else []):
                    for path in (edit, static):
                        box = view(path).convert("L").crop((220, 196, 572, 320))
                        self.assertGreater(box.getpixel((300, 74)), 160)
                        self.assertLess(box.getpixel((300, 106)), 115)
                        self.assertGreater(box.crop((8, 94, 130, 120)).getextrema()[1], 235)

    def test_multi_select(self):
        samples.workshops("courses.pdf", multiple=True)
        info, = pages("inspect", "courses.pdf")
        field = info["fields"]["course"]
        self.assertTrue(field["listbox"] and field["multi_select"])
        plan = write("two.json", {"course": ["TS12", "TS10"]})
        for flag, path in (("--final", "paired.pdf"), ("--flatten", "paper.pdf")):
            pages("fill", "courses.pdf", plan, flag, path)
            for view in [render] + ([print_view] if PRINT else []):
                gray = view(path).convert("L")
                self.assertEqual([gray.getpixel((520, y)) < 115 for y in (214, 244, 271, 301)],
                                 [False, True, False, True])
        course = PdfReader("paired.pdf").pages[0]["/Annots"][0].get_object()
        self.assertEqual(course["/V"], ["TS10", "TS12"])
        self.assertEqual(course["/I"], [9, 11])
        self.assertEqual(course["/TI"], 8)
        pages("fill", "paired.pdf", write("one.json", {"course": ["TS11"]}), "single.pdf")
        course = PdfReader("single.pdf").pages[0]["/Annots"][0].get_object()
        self.assertEqual(course["/V"], "TS11")
        self.assertEqual(course["/I"], [10])
        self.assertEqual(course["/TI"], 8)
        for value in (["TS12", "TS12"], ["TS00"], [[]], []):
            pages("fill", "courses.pdf", write("wrong.json", {"course": value}), "bad-list.pdf", error="invalid option")
        pages("fill", "registration.pdf", write("not-list.json", {"site": ["E", "W"]}),
              "bad-combo.pdf", error="invalid")

    def test_mixed_list_fonts(self):
        samples.workshops("mixed-list.pdf", multiple=True)
        name = "张晴 A36" if FONT else "A36"
        plan = write("mixed-list.json", {"course": ["TS10", "TS12"], "code": name})
        args = ["fill", "mixed-list.pdf", plan, "mixed-draft.pdf", "--proof", "mixed-draft"]
        pages(*args, *(["--font", FONT] if FONT else []))
        check_proof("mixed-draft", "mixed-draft.pdf", 1)
        # A reader may expose the space in "Session 10" as a separate font run.
        pages("fill", "mixed-draft.pdf", write("ref-only.json", {"code": "B37"}),
              "--flatten", "mixed-form-print.pdf")
        page = PdfReader("mixed-form-print.pdf").pages[0]
        self.assertIn("Session 10", page.extract_text())
        self.assertIn("Session 12", page.extract_text())
        self.assertIn("B37", page.extract_text())

    def test_distant_choices(self):
        samples.workshops("distance.pdf", multiple=True)
        selected = ["TS01", "TS12"]
        plan = write("distance.json", {"course": selected})
        result = subprocess.run([sys.executable, SCRIPT, "fill", "distance.pdf", plan, "scroll.pdf"],
                                capture_output=True, text=True, timeout=45)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("scroll", result.stderr)
        self.assertNotIn("TS01", result.stderr)
        self.assertEqual(PdfReader("scroll.pdf").get_fields()["course"]["/V"], selected)
        pages("fill", "distance.pdf", plan, "--final", "distance-final.pdf", error="not all selections")
        other = write("different.json", {"code": "OK"})
        pages("fill", "scroll.pdf", other, "--flatten", "distance-paper.pdf", error="not all selections")

    def test_stale_lists(self):
        samples.workshops("original-list.pdf")
        edit = write("id.json", {"code": "WS-17"})
        pages("fill", "original-list.pdf", edit, "--final", "ok-list.pdf")
        for case, number, index, top, error in [
            ("index", 1, 1, 0, "choice index"),
            ("hidden", 12, 11, 0, "not all selections"),
            ("stale", 2, 1, 0, "list highlight"),
            ("offset", 12, 11, 8, "list text"),
            ("past", 1, 0, 12, "list offset"),
        ]:
            with self.subTest(case=case):
                writer = PdfWriter(clone_from="original-list.pdf")
                field = writer.pages[0]["/Annots"][0].get_object()
                field[Key("/V")] = TextStringObject(f"TS{number:02}")
                field[Key("/I")] = ArrayObject([NumberObject(index)])
                field[Key("/TI")] = NumberObject(top)
                source = case+"-list-error.pdf"
                writer.write(source)
                pages("fill", source, edit, "--final", case+"-bad-final.pdf", error=error)
        pages("fill", "stale-list-error.pdf", edit, "keep-list.pdf")
        self.assertEqual(PdfReader("keep-list.pdf").get_fields()["course"]["/V"], "TS02")
        pages("fill", "stale-list-error.pdf", edit, "--flatten", "bad-copy.pdf", error="list highlight")
        plan = write("correct.json", {"code": "WS-17", "course": "TS02"})
        pages("fill", "stale-list-error.pdf", plan, "--flatten", "correct-list.pdf")
        gray = render("correct-list.pdf").convert("L")
        self.assertLess(gray.getpixel((520, 244)), 115)
        self.assertGreater(gray.getpixel((520, 214)), 160)

    def test_multiline(self):
        info, = pages("inspect", "notes.pdf")
        self.assertTrue(info["fields"]["notes"]["multiline"])
        self.assertFalse(info["fields"]["code"]["multiline"])
        for name, text in [
            ("words", "Wrap the sample securely and label each page with the project code.\n"
                      "Deliver to room A36 by 15:00."),
            ("mixed", "第一天讲解制图规范，核对编号 A36。\n第二天实地记录并提交样稿。" if FONT else "Code 17\nKeep dry."),
        ]:
            with self.subTest(name=name):
                args = ["fill", "notes.pdf", write("notes.json", {"notes": text})]
                if not text.isascii():
                    args.extend(["--font", FONT])
                edit, static = name+"-notes.pdf", name+"-print.pdf"
                pages(*args, "--final", edit)
                pages(*args, "--flatten", static)
                doc = PdfReader(edit)
                self.assertEqual(doc.get_fields()["notes"]["/V"], text)
                self.assertEqual(doc.get_fields()["code"]["/V"], "KEEP-22")
                field = doc.pages[0]["/Annots"][0].get_object()
                lines = doc.pages[0].extract_xform_text(field["/AP"]["/N"]).splitlines()
                self.assertEqual("".join("".join(lines).split()), "".join(text.split()))
                if name == "words":
                    self.assertGreaterEqual(len(lines), 3)
                    self.assertEqual(lines[-1], "Deliver to room A36 by 15:00.")
                flat = PdfReader(static).pages[0]
                self.assertEqual(flat["/Annots"][0].get_object()["/A"]["/URI"], "https://example.org/")
                self.assertIn("".join(text.split()), "".join(flat.extract_text().split()))
                for view in [render] + ([print_view] if PRINT else []):
                    for path in (edit, static):
                        box = view(path).crop((186, 172, 646, 300)).convert("L")
                        self.assertGreater(box.crop((454, 5, 457, 123)).getextrema()[0], 155)
                        self.assertLess(box.crop((8, 9, 180, 31)).getextrema()[0], 90)
                        self.assertLess(box.crop((8, 34, 200, 95)).getextrema()[0], 90)

    def test_multiline_breaks(self):
        text = "Code 17\r\n\r\nKeep dry.\nLast line."
        args = ["fill", "notes.pdf", write("breaks.json", {"notes": text})]
        pages(*args, "--proof", "breaks", "breaks.pdf")
        check_proof("breaks", "breaks.pdf", 1)
        self.assertEqual(PdfReader("breaks.pdf").get_fields()["notes"]["/V"], text)
        box = render("breaks.pdf").crop((186, 172, 646, 300)).convert("L")
        ink = [box.crop((8, y, 210, y+21)).getextrema()[0] < 90 for y in (10, 38, 65, 92)]
        self.assertEqual(ink, [True, False, True, True])
        pages("fill", "notes.pdf", write("no-lines.json", {"code": "A\nB"}), "bad-break.pdf",
              error="single-line")

    def test_multiline_tail(self):
        for suffix in ("8249", "8240"):
            plan = write("tail.json", {"notes": NOTE+suffix})
            pages("fill", "notes.pdf", plan, "--flatten", suffix+".pdf")
        for view in [render] + ([print_view] if PRINT else []):
            delta = ImageChops.difference(view("8249.pdf"), view("8240.pdf")).getbbox()
            self.assertIsNotNone(delta)
            x, y, r, b = delta
            self.assertTrue(190 < x < r < 642 and 230 < y < b < 296, delta)
        text = "W"*1200
        plan = write("long.json", {"notes": text})
        for mode, flags in (("edit", []), ("final", ["--final"]), ("print", ["--flatten"])):
            dest = mode+"-long-note.pdf"
            pages("fill", "notes.pdf", plan, *flags, dest, small=True)
            page = PdfReader(dest).pages[0]
            if mode == "print":
                self.assertIn(text, "".join(page.extract_text().split()))
            else:
                field = page["/Annots"][0].get_object()
                self.assertEqual(field["/V"], text)
                self.assertEqual("".join(page.extract_xform_text(field["/AP"]["/N"]).split()), text)
        writer = PdfWriter(clone_from="notes.pdf")
        writer.pages[0]["/Annots"][0].get_object()[Key("/Rect")] = RectangleObject([93, 150, 323, 156])
        writer.write("no-room.pdf")
        pages("fill", "no-room.pdf", plan, "--flatten", "cut-tail.pdf", error="overflow")

    def test_multiline_edit_size(self):
        for size in (0, 6, 8, 12):
            writer = PdfWriter(clone_from="notes.pdf")
            field = writer.pages[0]["/Annots"][0].get_object()
            field[Key("/DA")] = TextStringObject(f"/Helv {size} Tf 0 g")
            writer.write("sized-note.pdf")
            dest = f"note-{size}.pdf"
            pages("fill", "sized-note.pdf", write("long-note.json", {"notes": NOTE+"8249"}), dest)
            page = PdfReader(dest).pages[0]
            field = page["/Annots"][0].get_object()
            sizes = set()
            page.extract_xform_text(field["/AP"]["/N"],
                                    visitor_text=lambda s, cm, tm, font, pt: sizes.add(pt) if s.strip() else None)
            self.assertEqual(sizes, {float(field["/DA"].split()[1])})
            self.assertTrue(min(7, size or 12) <= sizes.pop() <= (size or 12))
            self.assertTrue(field["/DA"].endswith(" Tf 0 g"))

    def test_existing_note_ink(self):
        changes = write("ref-only.json", {"code": "KEEP-23"})
        pages("fill", "notes.pdf", changes, "--final", "existing-note.pdf")
        for name, text, point, shown, error in (
            ("wide", "W"*40, "4 50", "W"*40, "outside"),
            ("below", "Last line", "4 -8", "Last line", "outside"),
            ("old", "New text", "4 50", "Old text", "appearance text"),
            ("removed", "", "4 50", "Old text", "appearance text"),
        ):
            with self.subTest(case=name):
                writer = PdfWriter(clone_from="notes.pdf")
                notes = writer.pages[0]["/Annots"][0].get_object()
                notes[Key("/V")] = TextStringObject(text)
                stream = DecodedStreamObject()
                stream.update(notes["/AP"]["/N"])
                stream.pop("/Filter", None)
                stream.set_data(f"BT /Helv 12 Tf {point} Td ({shown}) Tj ET".encode())
                notes["/AP"][Key("/N")] = writer._add_object(stream)
                source = name+"-memo.pdf"
                writer.write(source)
                pages("fill", source, changes, "--final", name+"-memo-final.pdf", error=error)
        pages("fill", "wide-memo.pdf", changes, "wide-draft.pdf")
        pages("fill", "wide-memo.pdf", changes, "--flatten", "wide-static.pdf", error="outside")
        pages("fill", "wide-memo.pdf", write("verified.json", {"code": "KEEP-23", "notes": "W"*40}),
              "--flatten", "verified.pdf")
        self.assertIn("W"*40, "".join(PdfReader("verified.pdf").pages[0].extract_text().split()))

    def test_list_placeholders(self):
        samples.workshops("placeholder.pdf")
        writer = PdfWriter(clone_from="placeholder.pdf")
        options = writer.pages[0]["/Annots"][0].get_object()["/Opt"]
        options[0][1] = TextStringObject("")
        options[2][1] = TextStringObject(" ")
        writer.write("spaced.pdf")
        plan = write("fourth.json", {"course": "TS04"})
        pages("fill", "spaced.pdf", plan, "--final", "spaced-edit.pdf")
        pages("fill", "spaced.pdf", plan, "--flatten", "spaced-static.pdf")
        for path in ("spaced-edit.pdf", "spaced-static.pdf"):
            box = render(path).convert("L").crop((220, 196, 572, 320))
            self.assertGreater(box.crop((8, 6, 120, 29)).getextrema()[0], 160)
            self.assertLess(box.crop((8, 36, 120, 56)).getextrema()[0], 80)
            self.assertGreater(box.crop((8, 67, 120, 86)).getextrema()[0], 160)
            self.assertLess(box.getpixel((300, 105)), 115)
        pages("fill", "spaced.pdf", write("invisible.json", {"course": "TS03"}),
              "blank-choice.pdf", error="no visible label")

    def test_stale_combo_index(self):
        writer = PdfWriter(clone_from="registration.pdf")
        site = writer.pages[0]["/Annots"][2].get_object()
        site[Key("/I")] = ArrayObject([NumberObject(1)])
        writer.write("wrong-index.pdf")
        pages("fill", "wrong-index.pdf", write("ref.json", {"serial": "REF-17"}), "--final",
              "wrong-index-final.pdf", error="choice index")
        pages("fill", "wrong-index.pdf", write("west.json", {"site": "W"}), "--final", "confirmed-west.pdf")
        site = PdfReader("confirmed-west.pdf").pages[0]["/Annots"][2].get_object()
        self.assertEqual(site["/I"], [0])

    def test_duplicate_instructions(self):
        plan = Path("repeated.json")
        for action, source, payload, output in [
            ("fill", "registration.pdf", r'{"serial":"REF-318","seri\u0061l":"REF-452"}', "double.pdf"),
            ("overlay", "application.pdf", '[{"page":2,"page":1,"box":[70,56,216,86],"text":"A"}]', "wrong.pdf"),
            ("preview", "application.pdf", '[{"page":2,"box":[70,56,216,86],"box":[70,98,216,124]}]', "marks-dup"),
        ]:
            with self.subTest(action=action):
                plan.write_text(payload, encoding="utf-8-sig")
                args = ["--boxes", plan] if action == "preview" else [plan]
                pages(action, source, *args, output, error="duplicate JSON key")
        plan.write_text('{"serial":"REF-318"}', encoding="utf-8-sig")
        pages("fill", "registration.pdf", plan, "double.pdf")
        self.assertEqual(PdfReader("double.pdf").get_fields()["serial"]["/V"], "REF-318")

    def test_output_guards(self):
        plan = write("overlap.json", [dict(page=1, box=[40, 60, 120, 84], text="First"),
                                      dict(page=1, box=[110, 62, 155, 82], text="Second")])
        pages("preview", "application.pdf", "--boxes", plan, "overlap", error="overlapping")
        pages("overlay", "application.pdf", plan, "overlap.pdf", error="overlapping")
        copy = Path("existing.pdf")
        copy.write_bytes(self.originals[Path("registration.pdf")])
        for src in ("registration.pdf", copy):
            result = subprocess.run([sys.executable, SCRIPT, "fill", src, self.values, copy],
                                    capture_output=True, text=True, timeout=45)
            self.assertEqual(result.returncode, 1)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(copy.read_bytes(), self.originals[Path("registration.pdf")])

    def test_final_checks_existing_appearance(self):
        writer = PdfWriter(clone_from="ticket.pdf")
        blank_venue(writer)
        writer.write("missing-ink.pdf")
        changes = write("number.json", {"ticket": "C-305"})
        pages("fill", "missing-ink.pdf", changes, "draft.pdf")
        for mode in ("--flatten", "--final"):
            with self.subTest(mode=mode):
                pages("fill", "missing-ink.pdf", changes, mode, mode[2:]+"-missing.pdf", error="empty appearance")
        pages("fill", "ticket.pdf", changes, "--final", "complete.pdf")
        self.assertEqual(PdfReader("complete.pdf").get_fields()["venue"]["/V"], "Hall 1")

    def test_stale_comb(self):
        edits = write("other-badge.json", {"code0": "R-701"})
        for name, value in (("renumbered", "01234"), ("cleared-pin", "")):
            with self.subTest(name=name):
                writer = PdfWriter(clone_from="badges.pdf")
                pin = writer.pages[1]["/Annots"][3].get_object()
                pin[Key("/V")] = TextStringObject(value)
                source = name+".pdf"
                writer.write(source)
                pages("fill", source, edits, name+"-draft.pdf")
                for flag in ("--final", "--flatten"):
                    pages("fill", source, edits, flag, name+flag+".pdf", error="appearance text")
                plan = write("new-pin.json", {"code0": "R-701", "pin90": value})
                path = name+"-verified.pdf"
                pages("fill", source, plan, "--flatten", path)
                for view in [render] + ([print_view] if PRINT else []):
                    box = view(path, 1).crop((230, 484, 530, 536)).convert("L")
                    for x in range(0, 300, 60):
                        self.assertEqual(box.crop((x+6, 6, x+54, 46)).getextrema()[0] < 80, bool(value))

    def test_comb_space(self):
        pages("fill", "badges.pdf", write("pin-gap.json", {"pin90": "01 34"}), "--final", "gap.pdf")
        writer = PdfWriter(clone_from="gap.pdf")
        pin = writer.pages[1]["/Annots"][3].get_object()
        pin[Key("/V")] = TextStringObject("0134 ")
        writer.write("shifted.pdf")
        pages("fill", "shifted.pdf", write("pin-other.json", {"code0": "R-702"}), "--final",
              "shifted-final.pdf", error="comb position")

    def test_stale_appearance_text(self):
        writer = PdfWriter(clone_from="ticket.pdf")
        writer.root_object["/AcroForm"][Key("/NeedAppearances")] = BooleanObject(True)
        venue = writer.pages[1]["/Annots"][0].get_object()
        venue[Key("/V")] = TextStringObject("Hall 2")
        venue[Key("/I")] = ArrayObject([NumberObject(1)])
        self.assertIn(b"(Hall 1)", venue["/AP"]["/N"].get_data())
        writer.write("stale.pdf")
        edit = write("edit-ticket.json", {"ticket": "C-307"})
        pages("fill", "stale.pdf", edit, "draft-ticket.pdf")
        self.assertIsNone(ImageChops.difference(render("stale.pdf", 1), render("draft-ticket.pdf", 1)).getbbox())
        for mode in ("--final", "--flatten"):
            pages("fill", "stale.pdf", edit, mode, mode[2:]+"-stale.pdf", error="appearance text")
        confirmed = write("confirmed.json", {"ticket": "C-307", "venue": "Hall 2"})
        pages("fill", "stale.pdf", confirmed, "--flatten", "confirmed.pdf")
        text = PdfReader("confirmed.pdf").pages[1].extract_text()
        self.assertIn("Hall 2", text)
        self.assertNotIn("Hall 1", text)

        writer = PdfWriter(clone_from="registration.pdf")
        serial = writer.pages[0]["/Annots"][3].get_object()
        serial[Key("/V")] = TextStringObject("KEEP-008")
        writer.write("stale-code.pdf")
        pages("fill", "stale-code.pdf", self.values, "--final", "wrong-code.pdf", error="appearance text")

    def test_cleared_value_with_old_text(self):
        writer = PdfWriter(clone_from="ticket.pdf")
        writer.root_object["/AcroForm"][Key("/NeedAppearances")] = BooleanObject(True)
        ticket = writer.pages[0]["/Annots"][0].get_object()
        ticket[Key("/V")] = TextStringObject("")
        writer.write("cleared.pdf")
        edit = write("new-place.json", {"venue": "Hall 2"})
        # Writing the combo box changes the viewer setting for all pages.
        pages("fill", "cleared.pdf", edit, "old-number.pdf", error="appearance text")
        pages("fill", "cleared.pdf", edit, "--flatten", "old-print.pdf", error="appearance text")
        blank = write("clear-ticket.json", {"ticket": "", "venue": "Hall 2"})
        pages("fill", "cleared.pdf", blank, "--flatten", "blank-print.pdf")
        self.assertNotIn("OLD", PdfReader("blank-print.pdf").pages[0].extract_text())
        if PRINT:
            inside = print_view("blank-print.pdf").crop((66, 140, 490, 180))
            self.assertGreater(inside.convert("L").getextrema()[0], 150)
        # An untouched blank field need not have a stored appearance.
        ticket.pop("/AP")
        writer.write("blank-field.pdf")
        pages("fill", "blank-field.pdf", edit, "--final", "blank-final.pdf")
        self.assertEqual(PdfReader("blank-final.pdf").get_fields()["ticket"]["/V"], "")

    def test_missing_value_with_old_appearance(self):
        for name, number in [("serial", 3), ("site", 2), ("slot", 0)]:
            writer = PdfWriter(clone_from="registration.pdf")
            widget = writer.pages[0]["/Annots"][number].get_object()
            field = widget["/Parent"] if name == "slot" else widget
            for key in ("/V", "/DV", "/I"):
                field.pop(key, None)
            src = name+"-missing-value.pdf"
            writer.write(src)
            plan = write("other.json", {"slot": "/PM"} if name == "serial" else {"serial": "NEW"})
            pages("fill", src, plan, name+"-draft.pdf")
            for flag in ("--final", "--flatten"):
                with self.subTest(field=name, flag=flag):
                    pages("fill", src, plan, flag, name+flag+".pdf", error="appearance")

    def test_missing_value_with_empty_appearance(self):
        writer = PdfWriter(clone_from="registration.pdf")
        am = writer.pages[0]["/Annots"][0].get_object()
        am["/Parent"].pop("/V")
        am[Key("/AS")] = Key("/Off")
        serial = writer.pages[0]["/Annots"][3].get_object()
        serial[Key("/V")] = NullObject()
        serial.pop("/DV")
        serial.pop("/AP")
        writer.write("unfilled.pdf")
        plan = write("site-only.json", {"site": "E"})
        pages("fill", "unfilled.pdf", plan, "--final", "unfilled-final.pdf")
        self.assertEqual(PdfReader("unfilled-final.pdf").get_fields()["site"]["/V"], "E")

    def test_viewer_generated_appearances(self):
        writer = PdfWriter(clone_from="ticket.pdf")
        writer.root_object["/AcroForm"][Key("/NeedAppearances")] = BooleanObject(True)
        blank_venue(writer)
        writer.write("automatic.pdf")
        changes = write("local-number.json", {"ticket": "C-305"})
        pages("fill", "automatic.pdf", changes, "automatic-edit.pdf")
        edited = PdfReader("automatic-edit.pdf")
        self.assertTrue(edited.root_object["/AcroForm"]["/NeedAppearances"].value)
        self.assertEqual(edited.get_fields()["ticket"]["/V"], "C-305")
        self.assertEqual(edited.get_fields()["venue"]["/V"], "Hall 1")
        self.assertIsNone(ImageChops.difference(render("automatic.pdf", 1), render("automatic-edit.pdf", 1)).getbbox())
        pages("fill", "automatic.pdf", changes, "--final", "automatic-final.pdf", error="empty appearance")
        if FONT:
            changes = write("custom.json", {"ticket": "中文"})
            pages("fill", "automatic.pdf", changes, "--font", FONT, "custom-loss.pdf", error="empty appearance")

    def test_repeated_field(self):
        writer = PdfWriter(clone_from="ticket.pdf")
        first, second = writer.pages
        ref = first["/Annots"][0]
        widget = ref.get_object()
        parent = DictionaryObject()
        for key in ("/T", "/FT", "/V", "/DV", "/Ff", "/DA", "/MaxLen"):
            if key in widget:
                parent[Key(key)] = widget.pop(key)
        parent_ref = writer._add_object(parent)
        widget[Key("/Parent")] = parent_ref
        repeat = DictionaryObject(widget)
        repeat[Key("/P")] = second.indirect_reference
        repeat[Key("/Rect")] = RectangleObject([30, 60, 180, 85])
        duplicate = writer._add_object(repeat)
        parent[Key("/Kids")] = ArrayObject([ref, duplicate])
        writer.root_object["/AcroForm"]["/Fields"][0] = parent_ref
        second["/Annots"].append(duplicate)
        writer.write("repeat.pdf")
        info, = pages("inspect", "repeat.pdf", "--pages", "1")
        self.assertEqual(info["fields"]["ticket"]["pages"], [1, 2])
        changes = write("repeat.json", {"ticket": "C-305"})
        pages("fill", "repeat.pdf", changes, "both.pdf", "--proof", "both")
        check_proof("both", "both.pdf", 1, 2)
        after = PdfReader("both.pdf")
        self.assertEqual(after.get_fields()["ticket"]["/V"], "C-305")
        self.assertEqual(after.get_fields()["venue"]["/V"], "Hall 1")
        for i, top in enumerate([134, 310]):
            diff = ImageChops.difference(render("repeat.pdf", i), render("both.pdf", i))
            x, y, r, b = diff.getbbox()
            self.assertTrue(60 <= x < r <= 500 and top <= y < b <= top+50)
        long_code = "W"*14 + "-A"
        pages("fill", "repeat.pdf", write("wide.json", {"ticket": long_code}), "two-sizes.pdf")
        edited = PdfReader("two-sizes.pdf")
        sizes = []
        for page in edited.pages:
            normal = page["/Annots"][-1].get_object()["/AP"]["/N"]
            ops = ContentStream(normal, edited).operations
            sizes.extend(operands[1] for operands, command in ops if command == b"Tf")
        self.assertEqual(sizes[0], 12)
        self.assertTrue(7 <= sizes[1] < 12, sizes)
        # Same name on an unrelated field must not be mistaken for another widget.
        second["/Annots"][0].get_object()[Key("/T")] = TextStringObject("ticket")
        writer.write("collision.pdf")
        pages("fill", "collision.pdf", changes, "collision-out.pdf", error="ambiguous")

    def test_shared_appearance(self):
        writer = PdfWriter(clone_from="ticket.pdf")
        first, second = writer.pages
        src = first["/Annots"][0].get_object()
        src[Key("/AP")] = writer._add_object(src["/AP"])
        other = DictionaryObject(src)
        other[Key("/T")] = TextStringObject("other")
        other[Key("/P")] = second.indirect_reference
        ref = writer._add_object(other)
        writer.root_object["/AcroForm"]["/Fields"][1] = ref
        second["/Annots"][0] = ref
        writer.write("twins.pdf")
        changes = write("twin.json", {"ticket": "C-305"})
        pages("fill", "twins.pdf", changes, "one-twin.pdf")
        doc = PdfReader("one-twin.pdf")
        a, b = [page["/Annots"][0].get_object() for page in doc.pages]
        self.assertEqual([a["/V"], b["/V"]], ["C-305", "OLD"])
        self.assertIn(b"C-305", a["/AP"]["/N"].get_data())
        self.assertIn(b"OLD", b["/AP"]["/N"].get_data())
        self.assertIsNone(ImageChops.difference(render("twins.pdf", 1), render("one-twin.pdf", 1)).getbbox())

    def test_readback_scope(self):
        # Count actual widget reads, not elapsed time on a shared CI worker.
        with patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            import pages as cli
        samples.ticket("packet.pdf", pages=24, choices=200)
        plan = write("packet.json", {"ticket": "C-305"})
        read = PdfReader.get_object

        def observe(reader, *args, **kwargs):
            obj = read(reader, *args, **kwargs)
            if isinstance(obj, dict) and obj.get("/Subtype") == "/Widget":
                seen.setdefault(reader, set()).add(obj["/T"])
            return obj

        for dest, flags, count in [("one.pdf", [], 1), ("all.pdf", ["--final"], 24)]:
            seen = {}
            args = [str(SCRIPT), "fill", "packet.pdf", plan, dest, *flags]
            with patch.object(PdfReader, "get_object", observe), patch.object(sys, "argv", args):
                cli.main()
            self.assertEqual([len(names) for names in seen.values()], [24, count])
            values = {k: v["/V"] for k, v in PdfReader(dest).get_fields().items()}
            self.assertEqual(values.pop("ticket"), "C-305")
            self.assertEqual(list(values.values()), ["Hall 1"] * 23)

    def test_grouped_form(self):
        samples.roster()
        source = Path("roster.pdf").read_bytes()
        values = {"guest037.code": "WS-037", "guest037.site": "E",
                  "guest037.slot": "/PM", "guest037.dinner": "/Yes"}
        info, = pages("inspect", "roster.pdf", "--pages", "37")
        self.assertEqual(info["fields"].keys(), values.keys())
        pages("fill", "roster.pdf", write("guest.json", values), "guest.pdf", "--proof", "guest")
        self.assertEqual(Path("roster.pdf").read_bytes(), source)
        check_proof("guest", "guest.pdf", 37)

        def entries(path):
            doc = PdfReader(path)
            self.assertEqual(len(doc.pages), 48)
            return {k: v.get("/V") for k, v in doc.get_fields().items() if "/FT" in v}

        original = entries("roster.pdf")
        self.assertEqual(len(original), 192)
        self.assertEqual(entries("guest.pdf"), original | values)
        for i in range(48):
            left, right = (render(path, i) for path in ("roster.pdf", "guest.pdf"))
            if i == 36:
                gray = right.convert("L")
                self.assertGreater(gray.getpixel((252, 382)), 160)
                self.assertLess(gray.getpixel((412, 382)), 80)
                self.assertLess(gray.crop((238, 478, 266, 504)).getextrema()[0], 80)
            else:
                self.assertIsNone(ImageChops.difference(left, right).getbbox(), i+1)

    def test_proof_scope(self):
        changes = write("proof.json", {"venue": "Hall 2"})
        for name, flags, numbers in [("local", [], [2]), ("review", ["--final"], [1, 2]),
                                     ("flat", ["--flatten"], [1, 2])]:
            with self.subTest(mode=name):
                path = name+"-proof.pdf"
                pages("fill", "ticket.pdf", changes, path, "--proof", name, *flags)
                check_proof(name, path, *numbers)
        self.assertIsNone(PdfReader("flat-proof.pdf").get_fields())

    def test_proof_output_guards(self):
        plan = write("proof-id.json", {"ticket": "C-305"})
        args = ["fill", "ticket.pdf", plan, "--proof", "proof-check"]
        pages(*args, "--dpi", "0", "proof-fail.pdf", error="dpi")
        self.assertFalse(Path("proof-check").exists())
        pages("fill", "ticket.pdf", plan, "--proof", "nested.pdf/images", "nested.pdf", error="output path")
        pages(*args, "--dpi", "72", "proof-retry.pdf")
        png = Path("proof-check/page-0001.png")
        with Image.open(png) as image:
            self.assertEqual(image.size, (380, 240))
        before = png.read_bytes()
        pages(*args, "proof-again.pdf", error="exists")
        self.assertEqual(png.read_bytes(), before)
        source = Path("ticket.pdf").read_bytes()
        result = subprocess.run([sys.executable, SCRIPT, "fill", "ticket.pdf", plan, "ticket.pdf",
                                 "--proof", "proof-existing"], capture_output=True, timeout=45)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(Path("ticket.pdf").read_bytes(), source)
        self.assertFalse(Path("proof-existing").exists())

    def test_proof_late_failure(self):
        writer = PdfWriter(clone_from="ticket.pdf")
        writer.pages[1].mediabox = RectangleObject([0, 0, 3000, 3100])
        writer.write("poster.pdf")
        plan = write("poster.json", {"ticket": "C-308"})
        args = ["fill", "poster.pdf", plan, "--proof", "poster", "--final"]
        pages(*args, "poster-proof.pdf", error="large page")
        self.assertFalse(Path("poster").exists())
        pages(*args, "--dpi", "36", "poster-proof.pdf")
        self.assertEqual(len(list(Path("poster").glob("*.png"))), 2)

    def test_selected_preview(self):
        plan = write("subset.json", [dict(page=1, box=[40, 70, 180, 90], text="Draft"),
                                     dict(page=2, box=[710, 0, 720, 18], text="Pending")])
        info, = pages("preview", "application.pdf", "subset", "--pages", "1", "--boxes", plan)
        self.assertEqual(info["page"], 1)
        self.assertEqual(list(Path("subset").iterdir()), [Path("subset/page-0001.png")])
        pages("preview", "application.pdf", "--boxes", plan, "whole", error="page 2")
        pages("overlay", "application.pdf", plan, "bad-plan.pdf", error="page 2")

    def test_static_guides(self):
        plain, = pages("layout", "ballot.pdf", "--pages", "2")
        self.assertNotIn("guides", plain)
        result, = pages("layout", "ballot.pdf", "--pages", "2", "--guides")
        guides = result.pop("guides")
        self.assertEqual(result, plain)
        self.assertEqual(guides["rows"], [[36, 82, 384, 128], [36, 128, 384, 174]])
        self.assertEqual(guides["squares"], [[52, 98, 66, 112], [52, 144, 66, 158]])
        y = next(w["box"][1] for w in result["words"] if w["text"] == "Afternoon")
        row, = [r for r in guides["rows"] if r[1] < y < r[3]]
        box, = [b for b in guides["squares"] if row[1] < b[1] < b[3] < row[3]]
        plan = write("mark.json", [dict(page=2, box=box, text="X", align=1, size=9)])
        pages("overlay", "ballot.pdf", plan, "afternoon.pdf")
        self.assertIsNone(ImageChops.difference(render("ballot.pdf"), render("afternoon.pdf")).getbbox())
        delta = ImageChops.difference(render("ballot.pdf", 1), render("afternoon.pdf", 1))
        x, y, r, b = delta.getbbox()
        self.assertTrue(104 < x < r < 132 and 288 < y < b < 316)

    def test_one_page_render(self):
        samples.schedule()
        pages("render", "schedule.pdf", "--pages", "25", "one-page", error="invalid range")
        imports = loaded_modules("render", "schedule.pdf", "one-page", "--pages", "17", "--dpi", "200")
        self.assertFalse(imports & {"pypdf", "reportlab", "tesserocr"})
        path, = Path("one-page").iterdir()
        self.assertEqual(path.name, "page-0017.png")
        with Image.open(path) as image:
            self.assertEqual(image.size, (1000, 600))
            red, green, blue = image.convert("RGB").getpixel((636, 357))
            self.assertTrue(red < 10 and 80 < green < 100 and 185 < blue < 205)

    def test_radio_only(self):
        plan = write("slot.json", {"slot": "/PM"})
        imports = loaded_modules("fill", "registration.pdf", plan, "slot.pdf")
        fields = PdfReader("slot.pdf").get_fields()
        self.assertEqual({n: f["/V"] for n, f in fields.items()},
                         {"slot": "/PM", "site": "W", "serial": "KEEP-007"})
        page = render("slot.pdf").convert("L")
        self.assertGreater(page.getpixel((248, 154)), 150)
        self.assertLess(page.getpixel((428, 154)), 80)
        self.assertFalse(imports & {"reportlab", "pypdfium2"})

    def test_rotate_in_document(self):
        pages("rotate", "handout.pdf", "--pages", "2", "--degrees", "270", "-o", "upright.pdf")
        before, after = PdfReader("handout.pdf"), PdfReader("upright.pdf")
        self.assertEqual([p.rotation for p in after.pages], [0, 0, 0])
        self.assertEqual(after.metadata.title, before.metadata.title)
        self.assertEqual([(d.title, after.get_destination_page_number(d)) for d in after.outline],
                         [("Contents", 0), ("Schedule", 1), ("Contact", 2)])
        jump = after.pages[0]["/Annots"][0].get_object()["/Dest"][0]
        self.assertEqual(jump, after.pages[1].indirect_reference)
        for i, (old, new) in enumerate(zip(before.pages, after.pages, strict=True)):
            self.assertEqual(list(old.cropbox), list(new.cropbox))
            self.assertEqual(old.get_contents().get_data(), new.get_contents().get_data())
            expected = render("handout.pdf", i)
            if i == 1:
                self.assertEqual(render("upright.pdf", i).size, (660, 420))
            else:
                self.assertIsNone(ImageChops.difference(expected, render("upright.pdf", i)).getbbox())
        pages("assemble", "handout.pdf", "--pages", "2", "--rotate", "270", "-o", "excerpt.pdf")
        only, = PdfReader("excerpt.pdf").pages
        self.assertEqual(only.rotation, 0)
        self.assertIn("Schedule", only.extract_text())

    def test_rotate_interactive(self):
        pages("rotate", "ticket.pdf", "--pages", "2,2", "--degrees", "90", "-o", "turned.pdf")
        edited = PdfReader("turned.pdf")
        self.assertEqual([p.rotation for p in edited.pages], [0, 90])
        self.assertEqual(edited.get_fields()["venue"]["/V"], "Hall 1")
        self.assertIsNone(ImageChops.difference(render("ticket.pdf"), render("turned.pdf")).getbbox())
        marks, = pages("preview", "turned.pdf", "turned-marks", "--pages", "2")
        self.assertEqual(marks["boxes"][0]["box"], [148, 30, 173, 250])
        pages("rotate", "ticket.pdf", "--pages", "3", "--degrees", "90", "-o", "bad-turn.pdf", error="range")

    def test_print_rotated_appearances(self):
        plan = write("rotated-code.json", {"code90": "WS-007"})
        pages("fill", "badges.pdf", plan, "--final", "badge-edit.pdf")
        pages("fill", "badges.pdf", plan, "--flatten", "badge-flat.pdf")
        flat = PdfReader("badge-flat.pdf")
        self.assertIsNone(flat.get_fields())
        for i, page in enumerate(flat.pages):
            self.assertEqual(page.rotation, i*90)
            link, = page["/Annots"]
            self.assertEqual(link.get_object()["/A"]["/URI"], "https://example.org/")
            # Match PDFium's LCD antialiasing for form text and regular page text.
            edited = render("badge-edit.pdf", i, mode="lcd")
            printed = render("badge-flat.pdf", i, mode="lcd")
            self.assertIsNone(ImageChops.difference(edited, printed).getbbox())
            change = ImageChops.difference(edited, render("badges.pdf", i, mode="lcd")).getbbox()
            if i == 1:
                self.assertIn("WS-007", page.extract_text())
                x, y, r, b = change
                self.assertTrue(230 <= x < r <= 530 and 172 <= y < b <= 224)
            else:
                self.assertIsNone(change)
            if PRINT:
                proof = ImageChops.difference(print_view("badge-edit.pdf", i), print_view("badge-flat.pdf", i))
                self.assertIsNone(proof.getbbox())

    def test_singular_appearance(self):
        writer = PdfWriter(clone_from="registration.pdf")
        normal = writer.pages[0]["/Annots"][3].get_object()["/AP"]["/N"]
        normal[Key("/Matrix")] = ArrayObject(map(NumberObject, [1, 1, 1, 1, 0, 0]))
        writer.write("singular.pdf")
        pages("fill", "singular.pdf", self.values, "singular-draft.pdf")
        for mode in ("--final", "--flatten"):
            with self.subTest(mode=mode):
                pages("fill", "singular.pdf", self.values, mode, "singular"+mode+".pdf", error="appearance matrix")

    def test_rotation_inside_old_appearance(self):
        writer = PdfWriter(clone_from="badges.pdf")
        for page, (x, y) in zip(writer.pages, [(0, 0), (26, 0), (150, 26), (0, 150)], strict=True):
            # This form originally turned the glyphs inside the stream, not in /Matrix.
            widget = page["/Annots"][0].get_object()
            old = widget["/AP"]["/N"]
            transform = " ".join(str(n) for n in [*old["/Matrix"][:4], x, y])
            rotated = DecodedStreamObject()
            for key in ("/Type", "/Subtype", "/Resources"):
                rotated[Key(key)] = old[key]
            w, h = (26, 150) if page.rotation % 180 else (150, 26)
            rotated[Key("/BBox")] = RectangleObject([0, 0, w, h])
            rotated[Key("/Matrix")] = ArrayObject(map(NumberObject, (1, 0, 0, 1, 0, 0)))
            rotated.set_data(f"q {transform} cm\n".encode() + old.get_data() + b"\nQ")
            widget["/AP"][Key("/N")] = writer._add_object(rotated)
        writer.write("inline.pdf")
        plan = write("inline.json", {f"code{n}": "A36-012" for n in (0, 90, 180, 270)})
        pages("fill", "inline.pdf", plan, "--final", "inline-edit.pdf")
        for path in ("inline.pdf", "inline-edit.pdf"):
            control = render(path)
            for i in (1, 2, 3):
                self.assertIsNone(ImageChops.difference(control, render(path, i)).getbbox(), (path, i))

    def test_rotated_custom_fields(self):
        name = "李明 A36" if FONT else "Lin A36"
        data = {f"{key}{angle}": value for angle in (0, 90, 180, 270)
                for key, value in (("member", name), ("site", "E"), ("pin", "12345"))}
        plan = write("badge-entries.json", data)
        font = ["--font", FONT] if FONT else []
        pages("fill", "badges.pdf", plan, "--final", *font, "badges-edit.pdf")
        pages("fill", "badges.pdf", plan, "--flatten", *font, "badges-print.pdf")
        fields = PdfReader("badges-edit.pdf").get_fields()
        self.assertEqual({key: fields[key]["/V"] for key in data}, data)
        control = render("badges-edit.pdf", mode="lcd")
        for i, page in enumerate(PdfReader("badges-print.pdf").pages):
            text = page.extract_text()
            self.assertIn(name, text)
            self.assertIn("East Wing", text)
            for path in ("badges-edit.pdf", "badges-print.pdf"):
                self.assertIsNone(ImageChops.difference(control, render(path, i, mode="lcd")).getbbox(), (path, i))
        for x in range(230, 530, 60):
            self.assertLess(control.crop((x+5, 490, x+55, 532)).convert("L").getextrema()[0], 80)

    def test_fill_after_rotation(self):
        plan = write("turn-code.json", {"ticket": "Workshop-0012"})
        turn = ("--pages", "1", "--degrees", "90", "-o")
        pages("rotate", "ticket.pdf", *turn, "turn-first.pdf")
        pages("fill", "turn-first.pdf", plan, "turn-then-fill.pdf")
        pages("fill", "ticket.pdf", plan, "fill-first.pdf")
        pages("rotate", "fill-first.pdf", *turn, "fill-then-turn.pdf")
        edited = PdfReader("turn-then-fill.pdf")
        self.assertEqual(edited.pages[0].rotation, 90)
        self.assertEqual(edited.get_fields()["ticket"]["/V"], "Workshop-0012")
        for i in (0, 1):
            lhs, rhs = render("turn-then-fill.pdf", i), render("fill-then-turn.pdf", i)
            self.assertIsNone(ImageChops.difference(lhs, rhs).getbbox())

    def test_null_nodes(self):
        writer = PdfWriter(clone_from="ticket.pdf")
        writer.root_object["/AcroForm"]["/Fields"].insert(0, NullObject())
        writer.pages[0]["/Annots"].append(NullObject())
        writer.write("null-nodes.pdf")
        info, = pages("inspect", "null-nodes.pdf", "--pages", "1")
        self.assertEqual(list(info["fields"]), ["ticket"])
        pages("fill", "null-nodes.pdf", write("null.json", {"ticket": "OK"}), "null-filled.pdf")
        obj = PdfReader("null-filled.pdf").pages[0]["/Annots"][0].get_object()
        self.assertEqual(obj["/V"], "OK")
        pages("fill", "null-nodes.pdf", "null.json", "null-print.pdf", "--flatten")
        self.assertIn("OK", PdfReader("null-print.pdf").pages[0].extract_text())
        writer = PdfWriter(clone_from="application.pdf")
        writer.root_object[Key("/AcroForm")] = NullObject()
        writer.pages[1][Key("/Annots")] = NullObject()
        writer.write("null-keys.pdf")
        info, = pages("inspect", "null-keys.pdf")
        self.assertEqual(info, {"pages": 2, "xfa": False, "fields": {}})

    def test_visible_suffix(self):
        for mode in ("editable", "print"):
            outputs = []
            for suffix in "AB":
                serial = "W"*14 + "-" + suffix
                plan = write("suffix.json", {"serial": serial})
                dest = f"{mode}-{suffix}.pdf"
                pages("fill", "registration.pdf", plan, dest, *(["--flatten"] if mode == "print" else []))
                pdf = PdfReader(dest)
                if mode == "editable":
                    self.assertEqual(pdf.get_fields()["serial"]["/V"], serial)
                else:
                    self.assertIn(serial, pdf.pages[0].extract_text())
                outputs.append(render(dest))
            delta = ImageChops.difference(*outputs).getbbox()
            self.assertIsNotNone(delta, mode)
            x, y, r, b = delta
            self.assertTrue(490 < x < r < 530 and 326 < y < b < 378, delta)
        plan = write("long.json", {"serial": "W"*36})
        pages("fill", "registration.pdf", plan, "--final", "tiny.pdf", small=True)
        self.assertEqual(PdfReader("tiny.pdf").get_fields()["serial"]["/V"], "W"*36)

    def test_keep_small_field_when_changing_font(self):
        import reportlab
        font = Path(reportlab.__file__).parent/"fonts/Vera.ttf"
        writer = PdfWriter(clone_from="registration.pdf")
        writer.pages[0]["/Annots"][3].get_object()[Key("/DA")] = TextStringObject("/Helv 6 Tf 0 g")
        writer.write("small-source.pdf")
        plan = write("small-code.json", {"serial": "ID-23"})
        for suffix, args in (("native", []), ("custom", ["--font", font])):
            dest = "small-"+suffix+".pdf"
            pages("fill", "small-source.pdf", plan, "--final", *args, dest, small=True)
            page = PdfReader(dest).pages[0]
            normal = page["/Annots"][3].get_object()["/AP"]["/N"]
            sizes = set()
            page.extract_xform_text(normal, visitor_text=lambda s, cm, tm, font, pt: sizes.add(pt) if s.strip() else None)
            self.assertEqual(sizes, {6})

    def test_literal_text_and_auto_size(self):
        value = "/Entry 1 Tf"
        pages("fill", "registration.pdf", write("literal.json", {"serial": value}), "literal.pdf")
        pdf = PdfReader("literal.pdf")
        widget = pdf.pages[0]["/Annots"][3].get_object()
        self.assertEqual(widget["/V"], value)
        ops = ContentStream(widget["/AP"]["/N"], pdf).operations
        self.assertEqual([operands for operands, op in ops if op == b"Tf"], [["/Helv", 12]])
        writer = PdfWriter(clone_from="registration.pdf")
        writer.pages[0]["/Annots"][3].get_object()[Key("/DA")] = TextStringObject("/Helv 0 Tf 0 g")
        writer.write("autosize.pdf")
        for suffix in "AB":
            value = "W"*48 + suffix
            dest = "auto-tiny-"+suffix+".pdf"
            pages("fill", "autosize.pdf", write("long-auto.json", {"serial": value}),
                  "--flatten", dest, small=True)
            self.assertIn(value, PdfReader(dest).pages[0].extract_text())
        for view in [render] + ([print_view] if PRINT else []):
            delta = ImageChops.difference(view("auto-tiny-A.pdf"), view("auto-tiny-B.pdf")).getbbox()
            self.assertIsNotNone(delta)
            x, y, r, b = delta
            self.assertTrue(490 < x < r < 530 and 326 < y < b < 378, delta)

    def test_shared_contents(self):
        for action in ("overlay", "fill"):
            with self.subTest(action=action):
                source = "application.pdf" if action == "overlay" else "registration.pdf"
                writer = PdfWriter(clone_from=source)
                page = writer.pages[0]
                other = writer.add_blank_page(width=page.mediabox.width, height=page.mediabox.height)
                contents = page.raw_get("/Contents")
                if action == "fill":
                    contents = writer._add_object(ArrayObject([contents]))
                page[Key("/Contents")] = other[Key("/Contents")] = contents
                other[Key("/Resources")] = page.raw_get("/Resources")
                src, dst = action+"-shared.pdf", action+"-only.pdf"
                writer.write(src)
                if action == "overlay":
                    plan = write("one.json", [dict(page=1, box=[40, 70, 180, 90], text="One page")])
                    pages(action, src, plan, dst)
                    self.assertIn("One page", PdfReader(dst).pages[0].extract_text())
                else:
                    pages(action, src, self.values, dst, "--flatten")
                    self.assertIn("East Wing", PdfReader(dst).pages[0].extract_text())
                last = len(writer.pages)-1
                self.assertIsNone(ImageChops.difference(render(src, last), render(dst, last)).getbbox())

    def test_off_page_signature(self):
        writer = PdfWriter(clone_from="ticket.pdf")
        field = writer.pages[0]["/Annots"][0].get_object()
        field[Key("/FT")] = Key("/Sig")
        for key in ("/V", "/DV"):
            field.pop(key, None)
        writer.write("pending.pdf")
        field[Key("/V")] = writer._add_object(DictionaryObject({
            Key("/Type"): Key("/Sig"), Key("/Reason"): TextStringObject("Private reason")}))
        writer.write("value.pdf")
        writer.root_object["/AcroForm"][Key("/SigFlags")] = NumberObject(3)
        writer.write("flags.pdf")
        for name, markers in [("pending", ["empty_field"]), ("value", ["signature_value"]),
                              ("flags", ["SigFlags", "signature_value"])]:
            with self.subTest(name=name):
                src = name+".pdf"
                info, = pages("inspect", src, "--pages", "2")
                self.assertEqual(info.get("signature_markers"), markers)
                self.assertEqual(list(info["fields"]), ["venue"])
                self.assertNotIn("Private reason", str(info))
                pages("rotate", src, "--pages", "2", "--degrees", "90", "-o", name+"-out.pdf", error="signature")

    def test_append_only_flag(self):
        writer = PdfWriter(clone_from="application.pdf")
        writer.root_object[Key("/AcroForm")] = DictionaryObject({Key("/SigFlags"): NumberObject(2)})
        writer.write("append-only.pdf")
        original = Path("append-only.pdf").read_bytes()
        pages("assemble", "append-only.pdf", "--pages", "2", "-o", "copy-page.pdf", error="signature")
        info, = pages("inspect", "append-only.pdf", "--pages", "1")
        self.assertEqual(info.get("signature_markers"), ["SigFlags"])
        self.assertEqual(Path("append-only.pdf").read_bytes(), original)

    @unittest.skipUnless(os.getenv("OFFICE_PDF_SIGN") == "1", "requires NSS certutil and pdfsig")
    def test_signed_documents(self):
        with TemporaryDirectory() as home:
            env = dict(os.environ, HOME=home, XDG_CONFIG_HOME=home, XDG_DATA_HOME=home,
                       XDG_CACHE_HOME=home, LC_ALL="C")

            def run(*args):
                return subprocess.run(args, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                      text=True, check=True, timeout=20).stdout

            noise = Path(home)/"seed"
            noise.write_bytes(os.urandom(512))
            db = ("-d", "sql:"+home)
            run("certutil", "-N", *db, "--empty-password")
            run("certutil", "-S", *db, "-n", "fixture", "-s", "CN=PDF fixture", "-x", "-t", ",,",
                "-m", "1", "-v", "1", "-Z", "SHA256", "-k", "rsa", "-g", "2048", "-z", noise)
            pdfsig = ("pdfsig", "-backend", "NSS", "-nssdir", home)
            form = write("signed-edit.json", {"ticket": "C-305"})
            box = write("signed-box.json", [dict(page=1, box=[20, 20, 110, 40], text="Entry")])
            for source in ("handout.pdf", "ticket.pdf"):
                path = Path("signed-"+source)
                run(*pdfsig, "-nick", "fixture", "-add-signature", "-new-signature-field-name", "Proof",
                    source, path)
                original = path.read_bytes()
                info, = pages("inspect", path, "--pages", "2")
                self.assertIn("signature_value", info["signature_markers"])
                for args in [("rotate", path, "--pages", "2", "--degrees", "90", "-o"),
                             ("assemble", path, "--pages", "2", "-o"), ("overlay", path, box),
                             ("fill", path, form), ("fill", path, form, "--final"),
                             ("fill", path, form, "--flatten")]:
                    pages(*args, "refused.pdf", error="signature")
                    self.assertEqual(path.read_bytes(), original)
                validation = run(*pdfsig, "-nocert", "-no-ocsp", path)
                self.assertIn("Total document signed", validation)
                self.assertIn("Signature is Valid", validation)

    def test_certification_marker(self):
        for source in ("application", "registration"):
            writer = PdfWriter(clone_from=source+".pdf")
            signature = DictionaryObject({Key("/Type"): Key("/Sig")})
            writer.root_object[Key("/Perms")] = DictionaryObject({Key("/DocMDP"): writer._add_object(signature)})
            writer.write(source+"-cert.pdf")
            info, = pages("inspect", source+"-cert.pdf")
            self.assertEqual(info.get("signature_markers"), ["DocMDP"])
        box = write("cert.json", [dict(page=2, box=[70, 56, 216, 86], text="Z")])
        for args in [("overlay", "application-cert.pdf", box), ("assemble", "application-cert.pdf", "-o"),
                     ("rotate", "registration-cert.pdf", "--degrees", "90", "-o"),
                     ("fill", "registration-cert.pdf", self.values)]:
            with self.subTest(action=args[0]):
                pages(*args, args[0]+"-out.pdf", error="signature")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, chdir(tmp):
        unittest.main()
