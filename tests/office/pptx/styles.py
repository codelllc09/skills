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

FIGURE = ("SimSun", "Times New Roman")

FONTS = """
const save = require('./create.cjs');
const assert = require('node:assert/strict');
const win = ['Microsoft YaHei','Arial','Helvetica'];
const open = ['Source Han Sans CN','Source Han Sans TW','Nimbus Sans'];
function make(platform, families, lang='zh-CN') {
  return save.report({lang, target:{platform,families}});
}
for (const [families,east,latin] of [
  [['Microsoft YaHei','Helvetica'],'Microsoft YaHei','Helvetica'],
  [['Arial'],'Source Han Sans CN','Arial'],
  [['Microsoft YaHei'],'Microsoft YaHei','Nimbus Sans'],
  [[], 'Source Han Sans CN','Nimbus Sans'],
]) {
  const {font,latinFont} = make('win32', [...families,...open]);
  assert.deepEqual([font,latinFont],[east,latin]);
}
assert.equal(make('linux', open, 'zh-TW').font,'Source Han Sans TW');
async function build(platform) {
  const {deck,page,text,figureText} = make(platform,[...win,...open]);
  const s = page();
  text(s, '正文 ABC 123', .7,.4,8,.7,24);
  figureText(s, '输入 A 12', .7,1.5,3,.6,18, {shape:deck.ShapeType.rect});
  figureText(s, '输出 B 34', 4.2,1.5,3,.6,18);
  text(s, 'Custom 56', 8,1.5,3,.6,18, {fontFace:'Courier New'});
  s.addTable([['指标','分组 A'],['数量',12]], {x:.7,y:3,w:5,h:2});
  s.addChart(deck.ChartType.line,[{name:'指标',labels:['甲','乙'],values:[1,2]}],{
    x:6.5,y:2.6,w:6,h:4,showTitle:true,title:'结果 A',showLegend:true,showValue:true,
    showCatName:false,showCatAxisTitle:true,catAxisTitle:'批次',showValAxisTitle:true,valAxisTitle:'件数'});
  await save(deck,platform+'.pptx');
}
(async()=>{for(const platform of ['win32','linux'])await build(platform)})()
  .catch(error=>{console.error(error);process.exitCode=1});
"""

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
labels.figureText(s,'销售部',.75,4.5,2,.6,18,
    {shape:labels.deck.ShapeType.rect, color:colors.paper, fill:{color:colors.ink}, align:'center'});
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
    doc = (SCRIPTS.parent/"references/default-design.md").read_text(encoding="utf-8")
    code = doc.split("```js\n", 1)[1].split("\n```", 1)[0]
    for js in (code, SAMPLES):
        subprocess.run(["node", "-e", js], cwd=tmp, check=True, timeout=30)


def font_pairs(root):
    return {(latin.getparent().find("{*}ea").get("typeface"), latin.get("typeface"))
            for latin in root.iter("{*}latin")}


def check_fonts(tmp, schemas):
    subprocess.run(["node", "-e", FONTS], cwd=tmp, check=True, timeout=30)
    for name, body in (("win32", ("Microsoft YaHei", "Arial")), ("linux", ("Source Han Sans CN", "Nimbus Sans"))):
        path = tmp/(name+".pptx")
        cli("validate", path, "--final", *schemas)
        with ZipFile(path) as archive:
            def part(name):
                return ET.fromstring(archive.read("ppt/"+name+".xml"))
            for i in (1, 2):
                theme = part("theme/theme"+str(i))
                assert font_pairs(theme) == {body}
                assert {f.get("typeface") for f in theme.iter("{*}font")
                        if f.get("script") in ("Hans", "Hant")} == {body[0]}
            assert font_pairs(part("slideLayouts/slideLayout2")) == {body}
            slide = part("slides/slide1")
            shapes = [s for s in slide.iter("{*}sp") if s.find(".//{*}r/{*}t") is not None]
            assert [font_pairs(s) for s in shapes] == [{body}, {FIGURE}, {FIGURE}, {("Courier New",)*2}]
            assert font_pairs(slide.find(".//{*}tbl")) == {FIGURE}
            chart, = [ET.fromstring(archive.read(n)) for n in archive.namelist()
                      if n.startswith("ppt/charts/chart") and n.endswith(".xml")]
            assert font_pairs(chart) == {FIGURE}
            assert len(chart.findall(".//{*}title")) == 3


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
        expected = "zh-TW" if path.stem == "numbers" else "zh-CN"
        assert {p.get("lang") for p in slide.findall(".//{*}tbl//{*}r/{*}rPr")} == {expected}
        for shape in slide.iter("{*}sp"):
            if shape.find(".//{*}ph") is None:
                assert not shape.xpath('.//*[local-name()="spLocks" and (@noGrp="1" or @noGrp="true")]')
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
            label, = [s for s in slide.findall(".//{*}sp") if s.findtext(".//{*}t") == "销售部"]
            assert label.find(".//{*}rPr/{*}solidFill/{*}srgbClr").get("val") == "FFFFFF"
            assert label.find("{*}spPr/{*}solidFill/{*}srgbClr").get("val") == "171717"
        if path.stem == "numbers":
            assert [t.text for t in slide.iter("{*}t")].count("0") == 2
            assert len(slide.findall('.//{*}srgbClr[@val="AF2323"]')) == 1
            chart, = [s.chart for s in Presentation(path).slides[0].shapes if s.has_chart]
            assert [s.values for s in chart.series] == [(0, 0), (7, 5)]


def check_languages(tmp, schemas):
    script = """
const save = require('./create.cjs');
const {deck, page, text} = save.report({lang:'ja-JP'});
const s = page();
text(s, '分析結果。', 1, .4, 8, .6, 22);
s.addTable([['件数。', {text:'Count',options:{lang:'en-GB'}}]], {x:1,y:1.6,w:6,h:1});
s.addTable([['合计。']], {x:1,y:3,w:6,h:1,lang:'zh-CN'});
s.addText('資料の出典。',{x:1,y:4.2,w:8,h:.6,bullet:true});
s.addText([{text:'測定値。'},{text:'범위',options:{lang:'ko-KR'}}],{x:1,y:5,w:8,h:.6});
s.addText('来源。',{x:1,y:6,w:8,h:.6,lang:'zh-CN'});
save(deck, 'languages.pptx').catch(error => {console.error(error);process.exitCode=1;});
"""
    subprocess.run(["node", "-e", script], cwd=tmp, check=True, timeout=30)
    source = tmp/"languages.pptx"
    cli("validate_pptx", source, "--final", *schemas)
    with ZipFile(source) as archive:
        root = ET.fromstring(archive.read("ppt/slides/slide1.xml"))
    assert [r.get("lang") for r in root.findall(".//{*}r/{*}rPr")] == [
        "ja-JP", "ja-JP", "en-GB", "zh-CN", "ja-JP", "ja-JP", "ko-KR", "zh-CN"]
    assert [n.get("val") for n in root.iter("{*}buSzPct")] == ["100%"]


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
        check_fonts(tmp, schemas)
        check_languages(tmp, schemas)
        for stem in ("report", "numbers", "labels", "brand", "explicit"):
            path = tmp/(stem+".pptx")
            cli("validate", path, "--final", *schemas)
            (check_default if stem in ("report", "numbers", "labels") else check_brand)(path)
        check_borders(tmp/"report.pptx", tmp/"different.pptx")
