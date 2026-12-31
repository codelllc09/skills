"""Scattered local edits and previews retain original slide identity."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from lxml import etree as ET
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from edit import SCRIPTS, cli

sys.path.insert(0, str(SCRIPTS))
from deck import convert_pdf, preview_source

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
            cell = table.cell(0, 0)
            cell.fill.solid()
            cell.fill.fore_color.rgb = RGBColor.from_string("DEDEDE")
            cell.text_frame.paragraphs[0].runs[0].font.bold = True
    deck.save(source)


def preview(source, directory, pages, *options):
    from PIL import Image
    header, *rows = cli("deck", source, *options, "--preview", directory)
    if "--summary" in options:
        assert header["preview_dir"] == str(directory)
        assert header["preview_source"] == ("PowerPoint" if "--powerpoint" in options else "LibreOffice")
        assert [row["slide"] for row in rows] == pages and all("objects" not in row for row in rows)
    assert set(directory.glob("slide-*.png")) == {directory/f"slide-{n}.png" for n in pages}
    assert len(list(directory.glob("overview-*.png"))) == ((len(pages)+11)//12 if len(pages) > 1 else 0)
    for n in pages:
        with Image.open(directory/f"slide-{n}.png") as image:
            # Compare actual slide color to catch a plausible count with shifted pages.
            assert image.getpixel((40, 40))[:3] == (n*7, 98, 111), n


def native_preview(tmp, source):
    """A previous export of the same name is unsafe even if its slide count still matches."""
    from PIL import Image
    saved = tmp/"native"
    before = saved/(source.stem+".before")
    before.mkdir(parents=True)
    original = source.read_bytes()
    pages = [dict(id=s.slide_id, hidden=i in HIDDEN)
             for i, s in enumerate(Presentation(source).slides, 1)]
    for n in PAGES:
        image = before/f"slide-{n}.png"
        Image.new("RGB", (1440, 1080), (n*7, 98, 111)).save(image)
        pages[n-1]["png"] = sha256(image.read_bytes()).hexdigest().upper()
    entry = dict(file=source.name, sourceSha256=sha256(original).hexdigest().upper(),
                 ok=True, sourceIntact=True, before=dict(pages=pages))
    report = dict(application="Microsoft PowerPoint", preview=True, results=[entry])

    def write():
        (saved/"report.json").write_text(json.dumps(report), encoding="utf-8-sig")

    write()
    preview(source, tmp/"exact", PAGES, "--slides", "26,13,8,19,3,8", "--powerpoint", saved)
    for n in PAGES:
        name = f"slide-{n}.png"
        assert (tmp/"exact"/name).read_bytes() == (before/name).read_bytes()
    preview(source, tmp/"one-hidden", [13], "--slide", 13, "--powerpoint", saved, "--summary")

    def rejected(page=13):
        write()
        message = cli("deck", source, "--slides", f"3,{page}", "--preview", tmp/"stale",
                      "--powerpoint", saved, fails=True)
        assert "PowerPoint preview" in message and "Traceback" not in message, message
        assert not (tmp/"stale").exists()

    rejected(14)
    for item, attr, value in [(report, "preview", False), (entry, "ok", False), (entry, "sourceIntact", False),
                              (entry, "sourceSha256", None), (pages[12], "id", pages[0]["id"]),
                              (pages[12], "unstable", True), (pages[12], "png", pages[2]["png"])]:
        old = item.get(attr)
        item[attr] = value
        rejected()
        item[attr] = old
    report["results"].append(entry)
    rejected()
    report["results"].pop()
    revised = Presentation(source)
    revised.slides[12].shapes[0].text = "Revised"
    revised.save(source)
    rejected()
    source.write_bytes(original)
    broken = before/"slide-13.png"
    broken.write_bytes(b"not an image")
    pages[12]["png"] = sha256(broken.read_bytes()).hexdigest()
    rejected()
    Image.new("RGB", (1440, 40)).save(broken)
    pages[12]["png"] = sha256(broken.read_bytes()).hexdigest()
    rejected()
    broken.unlink()
    rejected()


def conversion(tmp):
    source = tmp/"locked.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for i, value in enumerate(("75%", "100%", "150%")):
        box = slide.shapes.add_textbox(*map(Inches, [1, 1+i*1.5, 7, 1]))
        box.text = "Measurement"
        props = box.text_frame.paragraphs[0]._p.get_or_add_pPr()
        ET.SubElement(props, qn("a:buSzPct"), val=value)
        ET.SubElement(props, qn("a:buChar"), char="•")
    deck.save(source)
    original = source.read_bytes()
    lock = tmp/".~lock.locked.pptx#"
    lock.write_bytes(b"owned by a different editor")
    part = "ppt/slides/slide1.xml"
    converted = preview_source(source, tmp, {part})
    with ZipFile(converted) as copy, ZipFile(source) as old:
        assert [n for n in old.namelist() if copy.read(n) != old.read(n)] == [part]
        assert [n.get("val") for n in ET.fromstring(copy.read(part)).iter("{*}buSzPct")] == [
            "75000", "100000", "150000"]
    if os.getenv("OFFICE_RENDER") == "1":
        for path in (source, converted):
            cli("deck", path, "--slide", 1, "--preview", tmp/path.stem)
        assert (tmp/"locked/slide-1.png").read_bytes() == (tmp/"preview/slide-1.png").read_bytes()

    calls = []

    def busy(args, **kwargs):
        calls.append(args)
        assert "--norestore" in args and kwargs["timeout"] == 120
        if len(calls) == 1:
            return subprocess.CompletedProcess(args, 1, b"", b"Profile locked")
        staged = Path(args[-1])
        assert staged != source and staged.read_bytes() == original and args[1] != calls[0][1]
        staged.with_suffix(".pdf").write_bytes(b"%PDF-test")
        return subprocess.CompletedProcess(args, 0, b"", b"")

    with patch("deck.subprocess.run", side_effect=busy):
        assert convert_pdf("office", source, tmp, "pdf").read_bytes() == b"%PDF-test"
    assert len(calls) == 2
    for message, tries, reason in ((b"File locked", 2, "busy"),
                                   (b"Error: source file could not be loaded", 1, "Impress"),
                                   (b"", 1, "no usable PDF")):
        result = subprocess.CompletedProcess([], 0, b"", message)
        with TemporaryDirectory(dir=tmp) as work, patch("deck.subprocess.run", return_value=result) as run:
            try:
                convert_pdf("office", source, Path(work), "pdf")
                raise AssertionError("accepted missing PDF")
            except SystemExit as error:
                assert reason in str(error) and run.call_count == tries
    assert source.read_bytes() == original and lock.read_bytes() == b"owned by a different editor"


def summary(tmp):
    """A long page must not push a nested finding out of the tool's response."""
    source = tmp/"nested.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.notes_slide.notes_text_frame.text = "Private notes"
    group = slide.shapes.add_group_shape()
    nested = group.shapes.add_group_shape()
    box = nested.shapes.add_textbox(*map(Inches, (1, 1, 3, 1)))
    box.text = "TODO " + "正文" * 9000
    label = nested.shapes.add_textbox(*map(Inches, (1, 3, 3, 1)))
    label.text = "组内"
    title = slide.shapes.add_textbox(*map(Inches, (5, 1, 3, 1)))
    title.text = "组外"
    deck.save(source)
    full = cli("deck", source, "--check", fails=True)
    brief = cli("deck", source, "--check", "--summary", fails=True)
    assert len(full.encode()) > 51200 and len(brief.encode()) < 1024
    header, page = map(json.loads, brief.splitlines())
    assert header["check"] and "layouts" not in header
    assert page["object_count"] == 5 and "objects" not in page and "notes" not in page
    assert page["review"] == json.loads(full.splitlines()[1])["review"] == [["placeholder", box.shape_id]]
    filtered = cli("deck", source, "--fields", "id", "--has", "connector", "--check", fails=True)
    _, empty = map(json.loads, filtered.splitlines())
    assert empty == dict(page, objects=[])
    info, read = cli("deck", source, "--summary")
    assert not info["check"] and read == page

    # Restrict the response, never the checks. Preserve each local coordinate frame.
    def view(ids):
        raw = cli("deck", source, "--slide", 1, "--objects", ids, "--check", fails=True)
        row = json.loads(raw.splitlines()[1])
        assert row["object_count"] == 5 and row["review"] == page["review"] and "notes" not in row
        return row["objects"]

    outer, heading = json.loads(full.splitlines()[1])["objects"]
    top, text = view("top")
    assert text == heading and top["child_count"] == 1 and "children" not in top
    assert view(str(group.shape_id)) == [outer]
    part, text = view(f"{title.shape_id},{label.shape_id}")
    assert part["xywh"] == outer["xywh"] and text == heading
    inner, = part["children"]
    assert inner["xywh"] == outer["children"][0]["xywh"] and inner["child_count"] == 2
    assert inner["children"] == [outer["children"][0]["children"][1]]
    for spec in ("", "1,", "999", f"{title.shape_id},999"):
        assert "--objects" in cli("deck", source, "--slide", 1, "--objects", spec, fails=True)
    missing = subprocess.run([sys.executable, SCRIPTS/"deck.py", source, "--objects", "top"],
                             capture_output=True, text=True, timeout=30)
    assert missing.returncode == 2 and "requires --slide" in missing.stderr and not missing.stdout


def fields(tmp):
    source = tmp/"fields.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    group = slide.shapes.add_group_shape()
    nested = group.shapes.add_group_shape()
    label = nested.shapes.add_textbox(*map(Inches, (1, 1, 3, 1)))
    label.fill.solid()
    label.fill.fore_color.rgb = RGBColor.from_string("F0E8E4")
    label.line.width = Pt(1.5)
    para = label.text_frame.paragraphs[0]
    for value, bold in [("复核", False), ("中", True)]:
        run = para.add_run()
        run.text = value
        run.font.size = Pt(18)
        run.font.bold = bold
        run.font.color.rgb = RGBColor.from_string("313131")
    empty = nested.shapes.add_textbox(*map(Inches, (1, 3, 3, 1)))
    empty.text = "  "
    hidden = slide.shapes.add_textbox(*map(Inches, (5, 1, 3, 1)))
    hidden.text = "隐藏"
    hidden.element.find(".//{*}cNvPr").set("hidden", "1")
    slide.notes_slide.notes_text_frame.text = "不应回传"
    deck.save(source)
    original = source.read_bytes()

    header, page = cli("deck", source, "--fields", "id,text", "--has", "text")
    assert "layouts" not in header and "notes" not in page and page["object_count"] == 5
    outer, last = page["objects"]
    assert last == dict(id=hidden.shape_id, hidden=True, text="隐藏")
    inner, = outer["children"]
    assert outer["id"] == group.shape_id and inner["child_count"] == 2
    assert inner["children"] == [dict(id=label.shape_id, text="复核中")]
    _, all_text = cli("deck", source, "--fields", "text")
    assert all_text["objects"][0]["children"][0]["children"][1] == dict(id=empty.shape_id, text="  ")
    _, top = cli("deck", source, "--slide", 1, "--objects", "top", "--fields", "name")
    assert top["objects"][0] == dict(id=group.shape_id, name=group.name, child_count=1)
    _, sub = cli("deck", source, "--slide", 1, "--objects", group.shape_id, "--has", "text")
    child, = sub["objects"][0]["children"][0]["children"]
    assert child["name"] == label.name and child["text"] == "复核中" and "style" not in child
    _, selected = cli("deck", source, "--slide", 1, "--objects", label.shape_id, "--fields", "xywh,style")
    one = selected["objects"][0]["children"][0]["children"][0]
    assert set(one) == {"id", "xywh", "style"} and one["xywh"] == [1, 1, 3, 1]
    style = one["style"]
    assert style["fill"] == "F0E8E4" and style["line_width"] == 1.5
    assert style["paragraphs"] == [dict(paragraph=1, size=18, color="313131", bold=[[0, False], [2, True]])]
    assert "复核" not in json.dumps(selected, ensure_ascii=False)
    # An unselected object's malformed formatting must not block inspection of a good one.
    broken = tmp/"bad-size.pptx"
    para.runs[-1]._r.find(qn("a:rPr")).set("sz", "invalid")
    deck.save(broken)
    _, good = cli("deck", broken, "--slide", 1, "--objects", hidden.shape_id, "--fields", "style")
    assert good["objects"] == [dict(id=hidden.shape_id, hidden=True, style={"fill": {"kind": "noFill"}})]
    assert f"invalid style on object {label.shape_id}" in cli("deck", broken, "--fields", "style", fails=True)
    for args in [("--fields", ""), ("--fields", "text,"), ("--fields", "unknown"),
                 ("--has", "typo"), ("--summary", "--fields", "id"), ("--style", "--has", "text"),
                 ("--template", "--fields", "type")]:
        bad = subprocess.run([sys.executable, SCRIPTS/"deck.py", source, *args, "--preview", tmp/"unused"],
                             capture_output=True, text=True, timeout=30)
        assert bad.returncode == 2 and not bad.stdout and not (tmp/"unused").exists(), bad.stderr
    assert source.read_bytes() == original


def field_kinds(tmp):
    from connectors import sample
    from fixture import defense
    from samples import structured

    path = tmp/"types.pptx"
    structured(path)
    _, entry = cli("deck", path, "--slide", 1, "--has", "placeholder", "--fields", "placeholder_type,placeholder")
    assert [(o["placeholder"], o["placeholder_type"]) for o in entry["objects"]] == [(100, "title"), (0, "obj")]
    sample(path)
    _, entry = cli("deck", path, "--has", "connector", "--fields", "connector")
    line, = entry["objects"]
    assert set(line) == {"id", "connector"} and line["connector"]["end"] == dict(shape=3, site=1)
    defense(path)
    _, before, page, after = cli("deck", path, "--fields", "categories,series", "--has", "plots")
    assert before["objects"] == after["objects"] == []
    assert page["objects"] == [dict(id=4, categories=["第一轮", "第二轮", "第三轮"],
                                   series=[dict(name="平均分", values=[69, 75, 85])])]


def run(tmp):
    summary(tmp)
    fields(tmp)
    field_kinds(tmp)
    conversion(tmp)
    source, dest = tmp/"source.pptx", tmp/"dest.pptx"
    build(source)
    initial = sha256(source.read_bytes()).digest()
    native_preview(tmp, source)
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
    rules.write_text(json.dumps([dict(slide=13, shape=4, rows=[1], total=3, columns=[1])]))
    result = cli("deck", dest, "--slides", selected, "--totals", rules, "--summary", fails=True)
    _, *rows = map(json.loads, result.splitlines())
    assert [(r["slide"], r["hidden"]) for r in rows] == [(i, i in HIDDEN) for i in PAGES]
    assert rows[2]["review"] == [["total mismatch", 4, 3, 1, "3", "10"]]
    narrowed = cli("deck", dest, "--slides", selected, "--totals", rules,
                   "--fields", "style,rows", "--has", "rows", fails=True)
    _, *filtered = map(json.loads, narrowed.splitlines())
    assert [{k: v for k, v in page.items() if k != "objects"} for page in filtered] == rows
    table, = filtered[2]["objects"]
    assert table["rows"] == [["3"], ["7"], ["10"]]
    assert table["style"]["cells"] == [dict(cell=[1, 1], fill="DEDEDE")]
    assert table["style"]["paragraphs"] == [dict(cell=[1, 1], paragraph=1, bold=True)]
    for spec in ("", "0", "26,31", "1,,3", "4-2"):
        cli("deck", dest, "--slides", spec, "--preview", tmp/"invalid", fails=True)
        assert not (tmp/"invalid").exists()
    if os.getenv("OFFICE_RENDER") == "1":
        preview(dest, tmp/"subset", PAGES, "--slides", selected, "--check", "--summary")
        preview(dest, tmp/"one", [13], "--slide", "13", "--fields", "rows", "--has", "rows")
        preview(dest, tmp/"whole", [n for n in range(1, 31) if n not in HIDDEN])
    assert sha256(source.read_bytes()).digest() == initial


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        run(Path(folder))
