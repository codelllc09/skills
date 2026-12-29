"""Replay one manually located FormGym subset from a local snapshot. No network or dataset in CI."""
import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import pdfplumber
from PIL import ImageChops
from reportlab.pdfgen.canvas import Canvas

from forms_test import pages, render, write

# Fictitious requests and candidate boxes measured on the blank 144 dpi images.
# Ground truth is loaded separately, only after the PDF has been written.
CASES = {
    "al_0_0": [
        ("LastName", "Vale", [24, 107, 207, 120]),
        ("FirstName", "Mira", [211, 107, 315, 120]),
        ("EmailAddress", "mira@example.org", [24, 155, 198, 171]),
        ("Zip", "01234", [411, 155, 468, 171]),
    ],
    "al_7_0": [
        ("FirstName", "小舟", [117, 102, 276, 117]),
        ("LastName", "林", [447, 102, 542, 117]),
        ("EmployerName", "青岚样品厂", [96, 203, 258, 217]),
        ("EmployerPosition", "制图员", [290, 203, 403, 217]),
    ],
}


def grade(data, case, blank, filled):
    ids = json.loads((data / "targets" / f"{case}_targets.json").read_bytes())["selected_ids"]
    annotations = json.loads((data / "annotations" / f"{case}.json").read_bytes())["annotations"]
    with pdfplumber.open(filled) as pdf:
        page, = pdf.pages
        words = page.extract_words()
    delta = ImageChops.difference(render(blank), render(filled))
    assert delta.size == (1224, 1584) and len(words) == len(CASES[case])
    for field, value, box in CASES[case]:
        target, = [a["bounding_box"] for a in annotations if a["id"] in ids and a["name"] == field]
        word, = [w for w in words if w["text"] == value]
        # Page points at 144 dpi: twice the midpoint is the sum of the edges.
        x, y = word["x0"] + word["x1"], word["top"] + word["bottom"]
        assert target["x"] <= x <= target["x"] + target["w"], field
        assert target["y"] <= y <= target["y"] + target["h"], field
        rect = [2*p for p in box]
        assert rect[0] < x < rect[2] and rect[1] < y < rect[3], field
        assert delta.crop(rect).getbbox(), field
        delta.paste("black", rect)
    assert not delta.getbbox(), "the background changed outside the requested fields"


def replay(data, case, work):
    blank, filled = work/"blank.pdf", work/"filled.pdf"
    c = Canvas(str(blank), pagesize=(612, 792), invariant=1)
    c.drawImage(str(data/"pngs"/f"{case}.png"), 0, 0, 612, 792)
    c.showPage()
    c.save()
    original = blank.read_bytes()
    size = 8 if case == "al_0_0" else 9
    entries = [dict(page=1, box=b, text=v, align=1, size=size) for _, v, b in CASES[case]]
    plan = write(work/"plan.json", entries)
    options = ["--font", os.environ["OFFICE_CJK_FONT"]] if "OFFICE_CJK_FONT" in os.environ else []
    pages("overlay", blank, plan, filled, *options)
    assert blank.read_bytes() == original
    grade(data, case, blank, filled)
    print(case, "4/4")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="snapshot root containing pngs, annotations and targets")
    parser.add_argument("case", choices=CASES)
    args = parser.parse_args()
    if args.case == "al_7_0" and not os.getenv("OFFICE_CJK_FONT"):
        parser.error("set OFFICE_CJK_FONT to a TrueType font that covers the Chinese entries")
    with TemporaryDirectory() as tmp:
        replay(args.data, args.case, Path(tmp))
