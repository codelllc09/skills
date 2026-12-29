"""Optional cross-reader and resave checks on generated forms."""
from contextlib import chdir
from io import BytesIO
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops
import pymupdf
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject as Key, NumberObject, RectangleObject, TextStringObject

from forms_test import FONT, NOTE, PRINT, pages, print_view, render, write
import samples


def poppler(path, index):
    n = str(index+1)
    png = subprocess.run(["pdftoppm", "-f", n, "-l", n, "-r", "144", "-cropbox",
                          "-png", "-singlefile", path], check=True, stdout=subprocess.PIPE, timeout=20)
    with Image.open(BytesIO(png.stdout)) as image:
        return image.convert("RGB")


def mupdf(path, index):
    with pymupdf.open(path) as doc:
        pix = doc[index].get_pixmap(dpi=144, alpha=False)
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def pdfium(path, index):
    return render(path, index, mode="lcd")


READERS = [pdfium, poppler, mupdf] + ([print_view] if PRINT else [])


def check_badges():
    samples.badges()
    entries = {f"{key}{angle}": value for angle in (0, 90, 180, 270)
               for key, value in (("member", "李明 A36"), ("site", "E"), ("pin", "12345"))}
    args = ["fill", "badges.pdf", write("plan.json", entries), "--font", FONT]
    pages(*args, "--final", "edit.pdf")
    pages(*args, "--flatten", "static.pdf")
    original = Path("edit.pdf").read_bytes()
    with pymupdf.open("edit.pdf") as doc:
        page = doc[1]
        code, = [w for w in page.widgets() if w.field_name == "code90"]
        assert code.field_value == "OLD"
        code.field_value = "REV-098"
        code.update()
        doc.save("resaved.pdf")
    assert original == Path("edit.pdf").read_bytes()
    entries.update({f"code{a}": "REV-098" if a == 90 else "OLD" for a in (0, 90, 180, 270)})
    doc = PdfReader("resaved.pdf")
    assert {k: field.get("/V") for k, field in doc.get_fields().items()} == entries
    assert [p.rotation for p in doc.pages] == [0, 90, 180, 270]
    for page in doc.pages:
        link, = [a.get_object() for a in page["/Annots"] if a.get_object()["/Subtype"] == "/Link"]
        assert link["/A"]["/URI"] == "https://example.org/"
    for reader in READERS:
        control = reader("edit.pdf", 0)
        gray = control.convert("L")
        for x in (234, 258):
            assert gray.crop((x, 282, x+24, 322)).getextrema()[0] < 80, (reader.__name__, x)
        for x in range(230, 530, 60):
            assert gray.crop((x+5, 490, x+55, 532)).getextrema()[0] < 80, (reader.__name__, x)
        for i in range(4):
            for path in ("edit.pdf", "static.pdf"):
                current = reader(path, i)
                assert current.size == control.size == (720, 720)
                assert not ImageChops.difference(control, current).getbbox(), (reader.__name__, path, i)
            saved = reader("resaved.pdf", i)
            assert saved.size == control.size
            delta = ImageChops.difference(control, saved).getbbox()
            if i == 1:
                x, y, r, b = delta
                assert 230 <= x < r <= 530 and 172 <= y < b <= 224, (reader.__name__, delta)
            else:
                assert delta is None, (reader.__name__, i, delta)
        print(reader.__name__, "4 pages match, resave changed only code90")


def check_notes():
    samples.instructions()
    pages("fill", "notes.pdf", write("memo.json", {"notes": NOTE+"8249"}), "--final", "memo.pdf")
    for suffix in ("8248", "8240"):
        with pymupdf.open("memo.pdf") as doc:
            page = doc[0]
            field, = [w for w in page.widgets() if w.field_name == "notes"]
            assert field.field_value == NOTE+"8249"
            field.field_value = NOTE+suffix
            field.update()
            doc.save(suffix+".pdf")
        assert PdfReader(suffix+".pdf").get_fields()["notes"]["/V"] == NOTE+suffix
    for reader in READERS:
        delta = ImageChops.difference(reader("8248.pdf", 0), reader("8240.pdf", 0)).getbbox()
        assert delta, reader.__name__
        x, y, r, b = delta
        assert 186 < x < r < 646 and 230 < y < b < 300, (reader.__name__, delta)
    print("resaved notes retain a visible last digit in", len(READERS), "views")


def check_lists():
    samples.workshops("workshops.pdf", multiple=True)
    plan = write("course.json", {"course": ["TS12", "TS10"]})
    for angle in (0, 90, 180, 270):
        writer = PdfWriter(clone_from="workshops.pdf")
        field = writer.pages[0]["/Annots"][0].get_object()
        for n, option in enumerate(field["/Opt"][4:], 5):
            option[1] = TextStringObject(f"第{n:02}场 课程 A")
        field["/MK"][Key("/R")] = NumberObject(angle)
        if angle % 180:
            field[Key("/Rect")] = RectangleObject([110, 84, 172, 260])
        writer.write("list.pdf")
        edit, static = f"list-edit{angle}.pdf", f"list-static{angle}.pdf"
        args = ["fill", "list.pdf", plan, "--font", FONT]
        pages(*args, "--final", edit)
        pages(*args, "--flatten", static)
        doc = PdfReader(edit)
        course = doc.pages[0]["/Annots"][0].get_object()
        assert course["/V"] == ["TS10", "TS12"] and course["/I"] == [9, 11]
        assert doc.get_fields()["code"]["/V"] == "KEEP"
        text = PdfReader(static).pages[0].extract_text()
        assert all(f"第{i:02}场 课程 A" in text for i in range(9, 13))
        for reader in READERS:
            before, after = reader(edit, 0), reader(static, 0)
            assert not ImageChops.difference(before, after).getbbox(), (reader.__name__, angle)
            box = before.crop((220, 40, 344, 392) if angle % 180 else (220, 196, 572, 320))
            gray = box.rotate(-angle, expand=True).convert("L")
            for n, y in enumerate((18, 48, 76, 105)):
                assert (gray.getpixel((300, y)) < 115) == bool(n % 2), (reader.__name__, angle, n)
                lo, hi = gray.crop((8, y-10, 26, y+10)).getextrema()
                assert hi-lo > 100, (reader.__name__, angle, n)
        print(angle, "list labels and highlights match in", len(READERS), "views")


if __name__ == "__main__":
    if not FONT:
        raise SystemExit("set OFFICE_CJK_FONT to a Chinese TrueType font")
    with TemporaryDirectory() as tmp, chdir(tmp):
        check_badges()
        check_lists()
        check_notes()
