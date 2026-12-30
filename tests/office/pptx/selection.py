"""Scattered local edits and previews retain original slide identity."""
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches

from edit import cli

PAGES = [3, 8, 13, 19, 26]
HIDDEN = {4, 13, 25}


def build(source):
    deck = Presentation()
    for i in range(1, 31):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        if i in HIDDEN:
            slide.element.set("show", "0")
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor(i*7, 98, 111)
        for row, label in enumerate(("PAGE", "KEEP"), 1):
            left = -1 if i == 6 else 1  # Existing fault outside the selected pages.
            box = slide.shapes.add_textbox(Inches(left), Inches(row), Inches(4), Inches(.6))
            box.text = f"{label} {i:02}"
        slide.notes_slide.notes_text_frame.text = f"NOTES {i:02}"
        if i == 13:
            table = slide.shapes.add_table(3, 1, Inches(1), Inches(3), Inches(2), Inches(2)).table
            for row, text in enumerate(("3", "7", "10")):
                table.cell(row, 0).text = text
    deck.save(source)


def preview(source, directory, pages, *options):
    from PIL import Image
    cli("deck", source, *options, "--preview", directory)
    assert set(directory.glob("slide-*.png")) == {directory/f"slide-{n}.png" for n in pages}
    assert len(list(directory.glob("overview-*.png"))) == ((len(pages)+11)//12 if len(pages) > 1 else 0)
    for n in pages:
        with Image.open(directory/f"slide-{n}.png") as image:
            # Compare actual slide color to catch a plausible count with shifted pages.
            assert image.getpixel((40, 40))[:3] == (n*7, 98, 111), n


def run(tmp):
    source, dest = tmp/"source.pptx", tmp/"dest.pptx"
    build(source)
    initial = sha256(source.read_bytes()).digest()
    plan = tmp/"edits.json"
    plan.write_text(json.dumps([["--slide", str(i), "--shape", "2", "--text", "PAGE", "--replace", "DONE"]
                                for i in reversed(PAGES)]), encoding="utf-8")
    result, = cli("spot", source, "--batch", plan, "-o", dest)
    with ZipFile(source) as before, ZipFile(dest) as after:
        assert before.namelist() == after.namelist()
        changed = {n for n in before.namelist() if before.read(n) != after.read(n)}
        assert changed == set(result["parts"]) == {f"ppt/slides/slide{i}.xml" for i in PAGES}
    selected = "26,3,8,13,19,3"
    header, *pages = cli("deck", dest, "--slides", selected, "--check")
    assert header["slides"] == 30 and [p["slide"] for p in pages] == PAGES
    assert result["edits"] == 5 and result["checked_slides"] == PAGES
    for n, page in zip(PAGES, pages, strict=True):
        assert page["hidden"] == (n in HIDDEN) and page["notes"] == f"NOTES {n:02}"
        assert [obj["text"] for obj in page["objects"][:2]] == [f"DONE {n:02}", f"KEEP {n:02}"]
    assert "outside" in cli("deck", dest, "--slides", "3,6", "--check", fails=True)
    _, *span = cli("deck", dest, "--slides", "12-14,13")
    assert [p["slide"] for p in span] == [12, 13, 14]
    rules = tmp/"totals.json"
    rules.write_text(json.dumps([dict(slide=13, shape=4, rows=[1, 2], total=3, columns=[1])]))
    cli("deck", dest, "--slides", selected, "--totals", rules)
    assert "outside selection" in cli("deck", dest, "--slides", "3,8", "--totals", rules, fails=True)
    for spec in ("", "0", "26,31", "1,,3", "4-2"):
        cli("deck", dest, "--slides", spec, "--preview", tmp/"invalid", fails=True)
        assert not (tmp/"invalid").exists()
    if os.getenv("OFFICE_RENDER") == "1":
        preview(dest, tmp/"subset", PAGES, "--slides", selected, "--check")
        preview(dest, tmp/"one", [13], "--slide", "13")
        preview(dest, tmp/"whole", [n for n in range(1, 31) if n not in HIDDEN])
    assert sha256(source.read_bytes()).digest() == initial


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        run(Path(folder))
