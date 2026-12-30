"""Exercise fixed-size layout through both the new-deck and one-slide interfaces."""
import json
import os
from pathlib import Path
from shutil import copyfile
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from pptx import Presentation

from edit import SCRIPTS, cli
from routes import A, node
from styles import install


def verify(path, slide):
    schemas = ["--schemas", os.environ["OFFICE_SCHEMAS"]] if os.getenv("OFFICE_SCHEMAS") else []
    cli("validate_pptx", path, "--final", *schemas)
    _, page = cli("deck", path, "--slide", slide, "--check")
    assert not page["review"], page
    return page["objects"]


def new_deck(tmp):
    copyfile(SCRIPTS/"layout.mjs", tmp/"layout.mjs")
    doc = (SCRIPTS.parent/"references/drawing.md").read_text(encoding="utf-8")
    example = doc.split("```js\n", 1)[1].split("\n```", 1)[0]
    code = """
import save from "./create.cjs";
import PptxGenJS from "pptxgenjs";
import assert from "node:assert/strict";
const deck = new PptxGenJS();
deck.layout = "LAYOUT_4x3";
const slide = deck.addSlide(), labels = {a:"输入", b:"输出"};
""" + example + """
const items = Array.from({length:5}, (_, i) => [i,1.25,.75]);
const groups = [{frame:[.5,4,4.25,2],items,wrap:true,align:"start",justify:"start",padding:.125,gap:.125}];
for (const { id, ...rect } of layout(groups, [10,7.5])) slide.addText(String(id), rect);
const flush = [
  {frame:[.1,.1,.6,.6],items:[["top",.6,.6]]},
  {frame:[null,1,.8,1],centerOn:"top",items:[["below",.8,.5]]},
  {frame:[1,null,1,.8],centerOn:"top",items:[["right",.5,.8]]}];
const [, below, right] = layout(flush, [10,7.5]);
assert.equal(below.x, 0);
assert.equal(right.y, 0);
flush[1].frame[2] = .81;
assert.throws(() => layout(flush, [10,7.5]), /outside slide/);
await save(deck, "new.pptx");
"""
    (tmp/"build.mjs").write_text(code, encoding="utf-8")
    subprocess.run(["node", "build.mjs"], cwd=tmp, timeout=30, check=True)
    objects = verify(tmp/"new.pptx", 1)
    assert [o["xywh"] for o in objects] == [
        [1, 2.3, 1.5, .6], [7, 2.2, 2, .8],
        [.625, 4.125, 1.25, .75], [2, 4.125, 1.25, .75], [3.375, 4.125, 1.25, .75],
        [.625, 5, 1.25, .75], [2, 5, 1.25, .75]]


def editing(tmp):
    source, result = tmp/"source.pptx", tmp/"result.pptx"
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[6])
    page = deck.slides.add_slide(deck.slide_layouts[6])
    page.notes_slide.notes_text_frame.text = "保留"
    a = node(page, 1, 3, "提交", 1.25, .5).shape_id
    b = node(page, 5, 3, "归档", 1.25, .5).shape_id
    fixed = node(page, 1, 6.5, "原稿", 2, .5)
    ET.SubElement(fixed.element.find(".//{*}cNvSpPr"), A+"spLocks", noMove="true")
    deck.save(source)
    original = source.read_bytes()

    def run(spec, dest=result, *, src=source, error=None, runtime=True):
        (tmp/"draw.json").write_text(json.dumps(spec), encoding="utf-8")
        flags = ["--layout-dir", tmp] if runtime else []
        report = cli("draw", src, tmp/"draw.json", "--slide", 2, "-o", dest, *flags, fails=bool(error))
        if error:
            assert error in report and not dest.exists(), report
        else:
            return report[0]

    # The numeric shape ID and the new string key are distinct. Stacking order is independent.
    ids = [a, str(a), "gate", "end", b]
    nodes = [[key, text, "rect", None, None, w, h, "E6ECE7", "", 16] for key, text, w, h in [
        ("gate", "评审", 1.75, 1), ("end", "签发", 1.75, .75), (str(a), "初审", 1.5, .5),
        ("first", "技术", 1.25, .5), ("last", "合规", 1.25, .5)]]
    row = dict(frame=[.5, 1, 9, 1.5], items=ids, gap=.375)
    below = dict(frame=[None, 4, 4, 1], items=["first", "last"], centerOn="gate")
    edges = [[i, 3, j, 1, "straight", True] for i, j in zip(ids, ids[1:])]
    edges.extend([["gate", 2, key, 0, "elbow", True] for key in below["items"]])
    plan = dict(nodes=nodes, layouts=[row, below], edges=edges)
    report = run(plan)
    assert report["moved"] == [a, b] and len(report["edges"]) == 6
    objects = verify(result, 2)
    assert [o["text"] for o in objects[:8]] == ["提交", "归档", "原稿", "评审", "签发", "初审", "技术", "合规"]
    assert [o["xywh"] for o in objects[:8]] == [
        [.5, 1.5, 1.25, .5], [8.25, 1.5, 1.25, .5], [1, 6.5, 2, .5],
        [4, 1.25, 1.75, 1], [6.125, 1.375, 1.75, .75], [2.125, 1.5, 1.5, .5],
        [2.875, 4.25, 1.25, .5], [5.625, 4.25, 1.25, .5]]
    for obj, (start, _, end, *_) in zip(objects[8:], edges, strict=True):
        get = report["nodes"].get
        assert obj["connector"]["start"]["shape"] == get(start, start)
        assert obj["connector"]["end"]["shape"] == get(end, end)
    with ZipFile(source) as z, ZipFile(result) as out:
        key = "ppt/slides/slide2.xml"
        assert z.namelist() == out.namelist()
        assert [p for p in z.namelist() if z.read(p) != out.read(p)] == [key]
        before, after = [ET.fromstring(f.read(key)).find(".//{*}spTree") for f in (z, out)]
        for old, new in zip(before, after):
            if old.find("./*/{*}cNvPr") is not None and old.find("./*/{*}cNvPr").get("id") in (str(a), str(b)):
                old.find("{*}spPr/{*}xfrm/{*}off").attrib.update(new.find("{*}spPr/{*}xfrm/{*}off").attrib)
            assert ET.tostring(old) == ET.tostring(new)

    column = dict(frame=[1, 1, 2, 4], direction="column", align="end", items=[a, b])
    vertical = tmp/"column.pptx"
    run(dict(layouts=[column]), vertical)
    assert [o["xywh"] for o in verify(vertical, 2)[:2]] == [[1.75, 1, 1.25, .5], [1.75, 4.5, 1.25, .5]]
    bad = tmp/"bad.pptx"
    run(plan, bad, runtime=False, error="--layout-dir")
    run(dict(layouts=[column]), bad, src=result, error="independent")
    run(dict(layouts=[dict(column, items=[fixed.shape_id])]), bad, error="movable")
    run(dict(layouts=[column], moves=[[a, 1, 1]]), bad, error="independent")
    for param, msg in [
        (dict(gap=.5), "0.500000 in width"), (dict(frame=[0, 0, 9, .75]), "0.250000 in height"),
        (dict(frame=[2, 1, 9, 1]), "outside slide"), (dict(items=[a, a]), "duplicate layout item"),
        (dict(items=[True]), "existing shape"), (dict(align="middle"), "unknown layout option"),
        (dict(shrink=True), "unknown layout option"), (dict(gap=-.3), "dimensions"),
    ]:
        run(dict(plan, layouts=[dict(row, **param), below]), bad, error=msg)
    run(dict(plan, layouts=[below, row]), bad, error="centerOn")
    run(dict(plan, layouts=[row, below, below]), bad, error="duplicate layout item")
    nodes[0][3:5] = [1, 2]
    run(plan, bad, error="null x, y")
    assert source.read_bytes() == original


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        install(tmp)
        new_deck(tmp)
        editing(tmp)
