"""Opt-in fixture preparation and independent verification of native desktop saves."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from shutil import copyfile
import subprocess
from tempfile import TemporaryDirectory
import warnings
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook
from pptx import Presentation

from charts import KINDS, check_zeros, generate_charts, zero_charts
from edit import batch, cli, copy_result, local
from samples import P14, navigation, pictures, sections, structured
from styles import generate, install

PAGES = {"a-generated": 1, "original": 3, "title": 3, "chart": 4, "mixed": 2, "picture": 1,
         "multi": 4, "section": 4, "reverse": 3, "select": 2, "negative": 3, "repaired": 4,
         "numbers": 1, "report": 1, "labels": 1, "motion": 3, "motion-copy": 4,
         "zeros": len(KINDS)+1, **dict.fromkeys(KINDS, 1)}

MULTI = """
const Deck = require('pptxgenjs');
const save = require('./create.cjs');
const deck = new Deck();
deck.layout = 'LAYOUT_WIDE';
deck.author = deck.company = '';
for (let i = 1; i <= 4; i++) {
    const slide = deck.addSlide();
    slide.addText('样本批次 '+i, {x:1, y:.6, w:8, h:.6, fontSize:28});
    slide.addTable([['分区','样本量'],['东区',String(i*21)],['西区',String(i*35)]], {x:1, y:2, w:7, h:2});
    slide.addNotes('第'+i+'次抽样。');
}
save(deck, process.argv[1]).catch(e => { console.error(e); process.exitCode = 1; });
"""


def repair(source, path, dest, offset):
    """Recreate a pair of signed axis IDs or their old unsigned conversion."""
    with ZipFile(source) as old, ZipFile(path, "x") as new:
        for name in old.namelist():
            data = old.read(name)
            if name.startswith("ppt/charts/chart") and name.endswith(".xml"):
                root = ET.fromstring(data)
                for node in root.iter("{*}axId", "{*}crossAx"):
                    value = (2226939960, 2180972856)[int(node.get("val"))-1]
                    node.set("val", str(value-offset))
                data = ET.tostring(root)
            new.writestr(name, data)
    cli("compose", path, dest, "--repair-axes")


def prepare(out, tmp):
    out.mkdir()
    install(tmp)
    generate(tmp)
    generate_charts(tmp, out)
    zero_charts(tmp, out/"zeros.pptx")
    check_zeros(out/"zeros.pptx")
    cli("deck", tmp/"numbers.pptx", "--check")
    for name in ("numbers.pptx", "report.pptx", "labels.pptx"):
        copyfile(tmp/name, out/name)
    navigation(out/"motion.pptx")
    cli("compose", out/"motion.pptx", out/"motion-copy.pptx", "--slides", "3,1,2,2")
    subprocess.run(["node", "create.cjs", out/"a-generated.pptx"], cwd=tmp, check=True, timeout=60)
    subprocess.run(["node", "-e", MULTI, out/"multi.pptx"], cwd=tmp, check=True, timeout=60)
    sections(tmp)
    pictures(tmp)
    structured(tmp/"structured.pptx")
    copyfile(tmp/"source.pptx", out/"original.pptx")
    copyfile(tmp/"inherited.pptx", out/"picture.pptx")
    local(tmp/"source.pptx", out/"title.pptx")
    copy_result(tmp/"source.pptx", tmp/"result.pptx")
    copyfile(tmp/"result.pptx", out/"chart.pptx")
    for name, order in (("section", "1,2,2,3"), ("reverse", "3,2,1"), ("select", "2,3")):
        cli("compose", tmp/"sections.pptx", out/(name+".pptx"), "--slides", order)
    batch(tmp/"structured.pptx", tmp/"mixed.pptx", [
        ["--slide", "1", "--title", "--text", "秋季报告", "--replace", "冬季报告"],
        ["--slide", "2", "--shape", "2", "--text", "第三季度", "--replace", "第四季度"],
        ["--slide", "2", "--notes", "--text", "样本", "--replace", "来源"],
        ["--slide", "2", "--shape", "3", "--cell", "2,2", "--text", "35", "--replace", "36"],
        ["--slide", "2", "--shape", "5", "--text", "申请截止日", "--italic"],
    ])
    copyfile(tmp/"mixed.pptx", out/"mixed.pptx")
    repair(out/"chart.pptx", tmp/"oversized.pptx", out/"repaired.pptx", 0)
    repair(out/"original.pptx", tmp/"signed.pptx", out/"negative.pptx", 2**32)
    for stem in PAGES:
        cli("validate_pptx", out/(stem+".pptx"), "--final")


def verify_state(path, state):
    """Two identical native reads can both misinterpret the source."""
    deck = Presentation(path)
    start = int(deck._element.get("firstSlideNum", "1"))
    assert state["first"] == start and state["masters"] == len(deck.slide_masters), path.name
    groups = []
    index = 1
    for group in deck._element.iter(P14+"section"):
        size = len(group.findall(P14+"sldIdLst/"+P14+"sldId"))
        groups.append(dict(name=group.get("name"), first=index, count=size))
        index += size
    assert state["sections"] == groups, path.name
    for i, (slide, seen) in enumerate(zip(deck.slides, state["pages"], strict=True), 1):
        expected = dict(id=slide.slide_id, number=start+i-1, shapes=len(slide.shapes),
                        hidden=slide.element.get("show") in ("0", "false", "off"))
        for key, value in expected.items():
            assert seen[key] == value, (path.name, i, key, value, seen[key])


def check_resave(path, schema):
    """Report raw desktop XSD errors separately from the verified repair copy."""
    if not schema or path.stem not in ("pie", "doughnut", "zeros"):
        cli("validate_pptx", path, "--final", *schema)
        return
    with TemporaryDirectory() as tmp:
        copy = Path(tmp)/path.name
        info, = cli("compose", path, copy, "--repair-label-extensions")
        removed = info["label_extensions_removed"]
        if not removed:
            cli("validate_pptx", path, "--final", *schema)
            return
        issues = json.loads(cli("validate_pptx", path, "--final", *schema, fails=True))["issues"]
        assert len(issues) == removed and all(
            issue[1] == "schema" and "/c:dLbls/" in issue[2] and "/c:extLst/c:ext" in issue[2]
            for issue in issues), issues
        print(path.name, "raw XSD failed:", removed, "empty label extensions. Checking a separate copy.")
        cli("validate_pptx", copy, "--final", *schema)
        cli("roundtrip", path, copy)


def verify(inputs, results):
    schema = ["--schemas", os.environ["OFFICE_SCHEMAS"]] if os.getenv("OFFICE_SCHEMAS") else []
    report = json.loads((results/"report.json").read_text(encoding="utf-8-sig"))
    assert report["application"] == "Microsoft PowerPoint" and report["preview"]
    rows = {r["file"]: r for r in report["results"]}
    assert len(report["results"]) == len(rows) and set(rows) == {n+".pptx" for n in PAGES}
    for stem, count in PAGES.items():
        name = stem+".pptx"
        row = rows[name]
        assert row["ok"] and row["sourceIntact"] and not row["unstable"], name
        assert row["before"] == row["after"] and len(row["before"]["pages"]) == count, name
        verify_state(inputs/name, row["before"])
        for i, page in enumerate(row["before"]["pages"], 1):
            for phase in ("before", "after"):
                png = results/(stem+"."+phase)/f"slide-{i}.png"
                assert sha256(png.read_bytes()).hexdigest().upper() == page["png"], png
        cli("validate_pptx", inputs/name, "--final", *schema)
        check_resave(results/name, schema)
        if stem == "zeros":
            check_zeros(results/name)
        if stem == "numbers":
            cli("deck", results/name, "--check")
        data, = cli("roundtrip", inputs/name, results/name)
        assert data["slides"] == [count, count], name
        print(name, "OK", flush=True)
    print(report["application"], report["version"], report["build"], len(rows), "decks", sum(PAGES.values()), "slides")


def fixture_cells(path):
    with ZipFile(path) as deck:
        part, = [name for name in deck.namelist() if name.endswith(".xlsx")]
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Workbook contains no stylesheet", module="openpyxl.*")
            book = load_workbook(BytesIO(deck.read(part)), keep_links=False)
    assert book.sheetnames == ["Sheet1"]
    return {cell.coordinate: cell.value for row in book.active for cell in row}


def verify_charts(inputs, results):
    """Check the saved package independently of Office's in-memory cache."""
    schema = ["--schemas", os.environ["OFFICE_SCHEMAS"]] if os.getenv("OFFICE_SCHEMAS") else []
    rows = json.loads((results/"report.json").read_text(encoding="utf-8-sig"))["results"]
    assert len(rows) == len(KINDS)+1 and {r["name"] for r in rows} == {"a-generated", *KINDS}
    for row in rows:
        stem = row["name"]
        assert row["application"] == "Microsoft PowerPoint" and row["excel"] and row["ok"] and row["sourceIntact"]
        folder = results/stem
        src, out = inputs/(stem+".pptx"), folder/(stem+".pptx")
        assert (folder/f"{stem}-edit.png").read_bytes() != (folder/f"{stem}-reopen.png").read_bytes(), stem
        cell = "C5" if stem == "combo" else "B5"
        expected = fixture_cells(src)
        assert row["cell"] == cell and row["before"] == expected[cell] != 29 and row["reopened"] == 29
        targets = {cell: 29}
        if stem == "bubble3d":
            targets["C5"] = 35
        assert fixture_cells(out) == expected | targets, stem
        cli("deck", out, "--check")
        check_resave(out, schema)
        delta = json.loads(cli("roundtrip", src, out, fails=True))
        assert delta["changes"] == [[1, "objects"], [1, "workbooks"]] and not delta["review"], delta
        locations = delta["locations"]
        assert sorted(l["cell"] for l in locations if "cell" in l) == sorted(targets), stem
        points = [(l["plot"], l["series"], l["field"], l["point"]) for l in locations if l["kind"] == "cache"]
        field = "yVal" if stem in ("scatter", "bubble", "bubble3d") else "val"
        wanted = [(2 if stem == "combo" else 1, 1, field, 4)]
        if stem == "bubble3d":
            wanted.append((1, 1, "bubbleSize", 4))
        assert sorted(points) == sorted(wanted), stem
        print(stem, "OK", flush=True)
    print(len(rows), "edits verified. Stale on first refresh:", sum(r["firstRefresh"] != 29 for r in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.add_subparsers(dest="action", required=True)
    args.add_parser("prepare").add_argument("inputs", type=Path)
    for action in ("verify", "verify-charts"):
        check = args.add_parser(action)
        check.add_argument("inputs", type=Path)
        check.add_argument("results", type=Path)
    options = parser.parse_args()
    if options.action == "prepare":
        with TemporaryDirectory() as tmp:
            prepare(options.inputs.resolve(), Path(tmp))
    elif options.action == "verify":
        verify(options.inputs, options.results)
    else:
        verify_charts(options.inputs, options.results)
