"""Exercise the installed CLI. The editor gets only the original files."""
import json
from pathlib import Path
import subprocess
import sys

from pptx import Presentation

SCRIPTS = Path(__file__).resolve().parents[3] / "skills/pptx/scripts"


def cli(tool, *args, fails=False):
    result = subprocess.run([sys.executable, SCRIPTS/(tool+".py"), *map(str, args)],
                            capture_output=True, text=True, timeout=120)
    if fails:
        assert result.returncode == 1, (tool, result.stderr, result.stdout)
        return result.stderr or result.stdout
    assert result.returncode == 0, (tool, result.stderr, result.stdout)
    return [json.loads(line) for line in result.stdout.splitlines()]


def local(source, dest):
    cli("spot", source, "--slide", 2, "--shape", 2, "--size", 32, "-o", dest)


def copy_result(source, dest):
    tmp = dest.parent
    dup, edited, caption = (tmp/name for name in ("dup.pptx", "edited.pptx", "caption.pptx"))
    cli("compose", source, dup, "--slides", "1,2,2,3")
    record, = [item for item in cli("chart_edit", "list", dup)
               if item["owners"] == [{"slide": 3, "shape": 4}]]
    cli("chart_edit", "set", dup, edited, record["chart"], "Sheet1!B4", 89)
    cli("spot", edited, "--slide", 3, "--shape", 3, "--text", "85", "--replace", "89", "-o", caption)
    cli("compose", caption, dest, "--slides", "1,3,2,4")


def batch(source, dest, edits):
    plan = dest.with_suffix(".json")
    plan.write_text(json.dumps(edits, ensure_ascii=False), encoding="utf-8")
    result, = cli("spot", source, "--batch", plan, "-o", dest)
    assert result["edits"] == len(edits)


def arena(number, source, dest):
    deck = Presentation(source)
    edits = []
    if number == 14:
        edits = [["--slide", str(i), "--title", "--bold"] for i in range(2, len(deck.slides)+1)]
    elif number == 10:
        from pptx.util import Inches
        for i, slide in enumerate(deck.slides, 1):
            for shape in slide.shapes:
                if not shape.has_text_frame:
                    continue
                if shape.is_placeholder:
                    if shape.placeholder_format.type.name in ("TITLE", "CENTER_TITLE"):
                        continue
                elif shape.top < Inches(.8):  # This deck also has an untagged heading in the title band.
                    continue
                if any(p.runs and p.level == 0 for p in shape.text_frame.paragraphs):
                    edits.append(["--slide", str(i), "--shape", str(shape.shape_id), "--level", "0", "--italic"])
    elif number == 59:
        body, = [s for s in deck.slides[0].shapes if s.has_text_frame and s.text.startswith("Visit ")]
        for url in body.text.split():
            if url.startswith("https://"):
                edits.append(["--slide", "1", "--shape", str(body.shape_id), "--text", url, "--link", url])
    elif number == 86:
        body, = [s for s in deck.slides[0].shapes if s.has_text_frame and "2019-" in s.text]
        for p in body.text_frame.paragraphs:
            text = p.text
            new = text.replace("2019-", "2019–").replace("-5", "−5").replace("—", " – ")
            if new != text:
                edits.append(["--slide", "1", "--shape", str(body.shape_id), "--text", text, "--replace", new])
    else:
        raise ValueError(number)
    batch(source, dest, edits)
