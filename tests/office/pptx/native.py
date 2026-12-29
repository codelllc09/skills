"""Opt-in fixture preparation and independent verification of native desktop saves."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile, which
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET

from edit import SCRIPTS, batch, cli, copy_result, local
from samples import pictures, sections, structured

PAGES = {"a-generated": 1, "original": 3, "title": 3, "chart": 4, "mixed": 2, "picture": 1,
         "multi": 4, "section": 4, "reverse": 3, "select": 2, "negative": 3, "repaired": 4}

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
    for name in ("package.json", "package-lock.json"):
        copyfile(SCRIPTS.parent/name, tmp/name)
    copyfile(SCRIPTS/"create.cjs", tmp/"create.cjs")
    subprocess.run([which("npm") or "npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
                   cwd=tmp, check=True, timeout=120)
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
        cli("validate", out/(stem+".pptx"), "--final")


def verify(inputs, results):
    report = json.loads((results/"report.json").read_text(encoding="utf-8-sig"))
    assert report["application"] == "Microsoft PowerPoint" and report["preview"]
    rows = {r["file"]: r for r in report["results"]}
    assert len(report["results"]) == len(rows) and set(rows) == {n+".pptx" for n in PAGES}
    for stem, count in PAGES.items():
        name = stem+".pptx"
        row = rows[name]
        assert row["ok"] and row["sourceIntact"] and not row["unstable"], name
        assert row["before"] == row["after"] and len(row["before"]["pages"]) == count, name
        for i, page in enumerate(row["before"]["pages"], 1):
            for phase in ("before", "after"):
                png = results/(stem+"."+phase)/f"slide-{i}.png"
                assert sha256(png.read_bytes()).hexdigest().upper() == page["png"], png
        cli("validate", results/name, "--final")
        data, = cli("roundtrip", inputs/name, results/name)
        assert data["slides"] == [count, count], name
        print(name, "OK", flush=True)
    print(report["application"], report["version"], report["build"], len(rows), "decks", sum(PAGES.values()), "slides")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.add_subparsers(dest="action", required=True)
    args.add_parser("prepare").add_argument("inputs", type=Path)
    check = args.add_parser("verify")
    check.add_argument("inputs", type=Path)
    check.add_argument("results", type=Path)
    options = parser.parse_args()
    if options.action == "prepare":
        with TemporaryDirectory() as tmp:
            prepare(options.inputs.resolve(), Path(tmp))
    else:
        verify(options.inputs, options.results)
