"""Inspect the editable report and a caller-supplied design in independent packages."""
from copy import deepcopy
import json
import os
from pathlib import Path
from shutil import copyfile, which
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from pptx import Presentation

from edit import SCRIPTS, cli

SAMPLES = """
const save = require('./create.cjs');
const Deck = require('pptxgenjs');
const {deck, page, text, colors} = save.report({lang:'zh-TW'});
const slide = page();
text(slide, [{text:'本月新增 '},{text:'12 人',options:{color:colors.emphasis}}], .75,.6,9,.8,32);
slide.addTable([['分組','上月','本月'],['甲',0,7],['乙',{text:0},5]], {x:.75,y:2,w:5,h:3});
const series = [{name:'上月',labels:['甲','乙'],values:[0,0]}, {name:'本月',labels:['甲','乙'],values:[7,5]}];
slide.addChart(deck.ChartType.bar, series, {x:6.5,y:2,w:6,h:3,showLegend:true,showValue:true});
slide.addNotes('模擬資料。');
const labels = save.report({title:'试用数据'});
const s = labels.page();
labels.text(s,'新建标题',.75,.5,5,.8,32,{bold:true});
labels.text(s,'查看数据',8,.5,3,.8,20,{hyperlink:{url:'https://example.org/report'}});
s.addTable([['项目','人数'],['东区','220']],{x:.75,y:2,w:4,h:2});
s.addChart(deck.ChartType.bar,[{name:'人数',labels:['一月','二月'],values:[9,10]}],
  {x:5.5,y:2,w:6,h:4,showValue:true,showLegend:true,showTitle:true,title:'试用人数'});
s.addNotes('检查含链接、图表与表格的新稿。');
const other = new Deck();
const brand = other.addSlide();
brand.addText('清新风格', {x:1,y:1,w:9,h:.8,color:'2358AB'});
brand.addTable([['分组','人数'],['甲','7']], {x:1,y:2,w:6,h:2,border:{pt:2,color:'164152'}});
const custom = save.report();
custom.page().addTable([['分组','人数'],['甲',{text:7,options:{color:'2358AB',align:'center'}}]],
    {x:1,y:2,w:6,h:2,border:{pt:2,color:'164152'}});
(async () => {
  await save(deck, 'numbers.pptx');
  await save(labels.deck, 'labels.pptx');
  await save(other, 'brand.pptx');
  await save(custom.deck, 'explicit.pptx');
})().catch(error => {console.error(error); process.exitCode=1;});
"""


def install(tmp):
    for name in ("package.json", "package-lock.json"):
        copyfile(SCRIPTS.parent/name, tmp/name)
    copyfile(SCRIPTS/"create.cjs", tmp/"create.cjs")
    npm = [which("node"), os.environ["npm_execpath"]] if os.getenv("npm_execpath") else [which("npm") or "npm"]
    subprocess.run([*npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
                   cwd=tmp, check=True, timeout=120)


def generate(tmp):
    doc = (SCRIPTS.parent/"references/design.md").read_text(encoding="utf-8")
    code = doc.split("```js\n", 1)[1].split("\n```", 1)[0]
    for js in (code, SAMPLES):
        subprocess.run(["node", "-e", js], cwd=tmp, check=True, timeout=30)


def check_default(path):
    with ZipFile(path) as archive:
        for name in archive.namelist():
            if not (name.startswith("ppt/") and name.endswith(".xml")):
                continue
            root = ET.fromstring(archive.read(name))
            for color in root.iter("{*}srgbClr"):
                rgb = color.get("val")
                if rgb == "AF2323":
                    assert color.getparent().getparent().getparent().findtext("{*}t") == "12 人"
                else:
                    assert rgb[:2] == rgb[2:4] == rgb[4:], (name, rgb)
            for p in root.iter("{*}p"):
                assert len(p.findall("{*}pPr")) <= 1
        slide = ET.fromstring(archive.read("ppt/slides/slide1.xml"))
        rows = slide.findall(".//{*}tr")
        assert len(rows) == (2 if path.stem == "labels" else 3)
        for i, row in enumerate(rows):
            for j, cell in enumerate(row.findall("{*}tc")):
                props = cell.find("{*}tcPr")
                assert props.find("{*}solidFill/{*}srgbClr").get("val") == "FFFFFF"
                for edge in "LRTB":
                    line = props.find("{*}ln"+edge)
                    width = {(0, "T"): 19050, (0, "B"): 9525, (len(rows)-1, "B"): 19050}.get((i, edge), 0)
                    assert int(line.get("w")) == width
                    assert (line.find("{*}noFill") is None) == bool(width)
                assert cell.find(".//{*}pPr").get("algn") == ("r" if j else "l")
        if path.stem == "labels":
            assert slide.find(".//{*}rPr/{*}hlinkClick") is not None
        if path.stem == "numbers":
            assert [t.text for t in slide.iter("{*}t")].count("0") == 2
            assert len(slide.findall('.//{*}srgbClr[@val="AF2323"]')) == 1
            chart, = [s.chart for s in Presentation(path).slides[0].shapes if s.has_chart]
            assert [s.values for s in chart.series] == [(0, 0), (7, 5)]


def check_brand(path):
    with ZipFile(path) as archive:
        slide = ET.fromstring(archive.read("ppt/slides/slide1.xml"))
        assert slide.find('.//{*}rPr/{*}solidFill/{*}srgbClr[@val="2358AB"]') is not None
        assert len(slide.findall('.//{*}lnL[@w="25400"]/{*}solidFill/{*}srgbClr[@val="164152"]')) == 4
        if path.stem == "brand":
            theme = ET.fromstring(archive.read("ppt/theme/theme1.xml"))
            assert theme.find(".//{*}clrScheme").get("name") != "Report"
        else:
            assert slide.findall(".//{*}tc")[-1].find(".//{*}pPr").get("algn") == "ctr"


def check_borders(path, other):
    deck = Presentation(path)
    table, = [s.table for s in deck.slides[0].shapes if s.has_table]
    # A single shared line may be stored once, twice, or on the next row only.
    head = table.cell(0, 0)._tc.find("{*}tcPr/{*}lnB")
    body = table.cell(1, 0)._tc.find("{*}tcPr/{*}lnT")
    duplicate = deepcopy(head)
    duplicate.tag = body.tag
    body.getparent().replace(body, duplicate)
    deck.save(other)
    cli("roundtrip", path, other)
    head.getparent().remove(head)
    deck.save(other)
    cli("roundtrip", path, other)
    for width in ("19050", None):
        if width is None:
            duplicate.getparent().remove(duplicate)
        else:
            duplicate.set("w", width)
        deck.save(other)
        result = json.loads(cli("roundtrip", path, other, fails=True))
        assert result["changes"] == [[1, "table_borders"]], result


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        tmp = Path(directory)
        install(tmp)
        generate(tmp)
        schemas = ["--schemas", os.environ["OFFICE_SCHEMAS"]] if os.getenv("OFFICE_SCHEMAS") else []
        for stem in ("report", "numbers", "labels", "brand", "explicit"):
            path = tmp/(stem+".pptx")
            cli("validate", path, "--final", *schemas)
            (check_default if stem in ("report", "numbers", "labels") else check_brand)(path)
        check_borders(tmp/"report.pptx", tmp/"different.pptx")
