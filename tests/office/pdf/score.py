"""Independent check of single-page raster forms. No field names or values in the result."""
from argparse import ArgumentParser
from collections import Counter
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unicodedata import normalize
import json
import math
import subprocess

from PIL import Image, ImageChops
import pymupdf

DPI = 216


def screen(page):
    pix = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY, annots=True)
    return Image.frombytes("L", (pix.width, pix.height), pix.samples)


def printed(path):
    with TemporaryDirectory() as tmp:
        ps = Path(tmp)/"print.ps"
        subprocess.run(["pdftops", "-level3", "-origpagesizes", path, ps],
                       check=True, timeout=60, capture_output=True)
        out = subprocess.run(["gs", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-q", "-sDEVICE=pgmraw",
                              f"-r{DPI}", "-sOutputFile=-", ps], check=True, timeout=60, capture_output=True)
        with Image.open(BytesIO(out.stdout)) as image:
            return image.convert("L")


def reference(path):
    with pymupdf.open(path) as doc:
        if len(doc) != 1 or doc[0].get_text().strip():
            raise ValueError("expected a single blank raster page")
        return doc[0].rect, screen(doc[0]), printed(path)


def ink(blank, result):
    if blank.size != result.size:
        raise ValueError("page dimensions changed")
    return ImageChops.subtract(blank, result).point([0]*32+[255]*224)


def values(page, entries):
    fields = [pymupdf.Rect(e["box"]) for e in entries]
    runs = [[] for _ in entries]
    stray = 0
    for span in page.get_texttrace():
        if span["type"] not in (0, 1) or span["opacity"] == 0:
            continue
        for code, gid, origin, rect in span["chars"]:
            char = chr(code)
            l, t, r, b = rect
            x = (l+r)/2
            y = (t+b)/2
            best = None
            for i, (left, top, right, bottom) in enumerate(fields):
                if left <= x <= right and top <= y <= bottom:
                    d = ((x-left)/(right-left)-.5)**2 + ((y-top)/(bottom-top)-.5)**2
                    if best is None or d < best[0]:
                        best = (d, i)
            if best is None:
                stray += int(not char.isspace())
            else:
                runs[best[1]].append((char, gid, rect))
    return fields, runs, stray


def content(chars, want):
    # Ignore whitespace introduced at line breaks. Preserve spaces within a line.
    lines = []
    current = ""
    last = None
    for c, gid, (l, t, r, b) in chars:
        y = (t+b)/2
        if last is not None and y-last > .55*(b-t):
            lines.append(current)
            current = ""
        last = y
        current += c
    lines.append(current)
    want = " ".join(normalize("NFC", want).split())
    for text in lines:
        line = " ".join(normalize("NFC", text).split())
        if not want.startswith(line):
            return False
        want = want[len(line):].lstrip()
    return not want


def visible(mask, glyphs, margin=0):
    k = DPI/72
    for l, t, r, b in glyphs:
        crop = (math.floor(l*k)-margin, math.floor(t*k)-margin, math.ceil(r*k)+margin, math.ceil(b*k)+margin)
        if mask.crop(crop).getbbox() is None:
            return False
    return True


def check(ref, path, entries, detail=False):
    if not path or not path.exists():
        return {"total": len(entries), "screen": 0, "print": 0, "both": 0, "any_ink": 0, "missing": 1}
    bounds, original, paper = ref
    with pymupdf.open(path) as doc:
        if len(doc) != 1 or doc[0].rect != bounds:
            raise ValueError("page structure changed")
        page = doc[0]
        view = ink(original, screen(page))
        boxes, runs, stray = values(page, entries)
    hardcopy = ink(paper, printed(path))
    counts = Counter(total=len(entries), screen=0, print=0, both=0, any_ink=0, stray=stray)
    errors = []
    for i, (box, chars, entry) in enumerate(zip(boxes, runs, entries, strict=True)):
        counts["any_ink"] += int(visible(hardcopy, [box]))
        glyphs = [rect for char, gid, rect in chars if not char.isspace()]
        if not glyphs or any(not gid for ch, gid, rect in chars if not ch.isspace()):
            why = "glyph"
        elif not content(chars, entry["text"]):
            why = "value"
        else:
            union = pymupdf.Rect(glyphs[0])
            for rect in glyphs[1:]:
                union.include_rect(rect)
            if not box.contains((union.tl+union.br)*.5):
                why = "position"
            else:
                shown = visible(view, glyphs)
                printed_ok = visible(hardcopy, glyphs, margin=1) and visible(hardcopy, [box])
                counts["screen"] += int(shown)
                counts["print"] += int(printed_ok)
                counts["both"] += int(shown and printed_ok)
                if shown and printed_ok:
                    continue
                why = "invisible" if not shown else "not_printed"
        counts[why] += 1
        if detail:
            errors.append((i+1, why))
    if detail:
        counts["errors"] = errors
    return dict(counts)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("blank", type=Path)
    parser.add_argument("fields", type=Path)
    parser.add_argument("filled", type=Path, nargs="+")
    args = parser.parse_args()
    ref = reference(args.blank)
    entries = json.loads(args.fields.read_bytes())
    if not entries or any(e["page"] != 1 or not e["text"].strip() or
                          not ref[0].contains(pymupdf.Rect(e["box"])) or pymupdf.Rect(e["box"]).is_empty
                          for e in entries):
        parser.error("expected nonempty entries with boxes inside page 1")
    for path in args.filled:
        print(json.dumps(check(ref, path, entries)))
