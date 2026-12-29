"""Native chart data and markup. Exercise the installed generator and CLI."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET

from edit import cli
from styles import FIGURE, font_pairs, install

KINDS = ("bar", "line", "area", "radar", "pie", "doughnut", "combo", "scatter", "bubble", "bubble3d", "bar3d")
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
TYPES = """
const save = require('./create.cjs');
const types = process.argv.slice(3);
const names = ['柱形图','折线图','面积图','雷达图','饼图','圆环图','柱线组合图','散点图','气泡图','立体气泡图','立体柱形图'];
async function build(type, i, dir) {
  const { deck, page, text, colors } = save.report({title: names[i]});
  const c = deck.ChartType, slide = page();
  const categories = ['一月','二月','三月','四月'];
  const a = {name:'甲组', labels:categories, values:[18,21,16,24]};
  const b = {name:'乙组', labels:categories, values:[12,14,19,17]};
  const opts = {x:.7,y:1.68,w:11.95,h:4.9,showLegend:true,legendPos:'b', showValue:true, barDir:'col',
    catAxisLabelFontSize:14,valAxisLabelFontSize:12,legendFontSize:15,dataLabelFontSize:14};
  text(slide, names[i]+'示例',.75,.54,11,.78,32,{bold:true});
  if(type==='combo') slide.addChart([{type:c.bar,data:[a]},{type:c.line,data:[b]}], opts);
  else if(type==='scatter'||type.startsWith('bubble')) {
    if(type!=='scatter') b.sizes=[25,16,10,30];
    delete a.labels;
    delete b.labels;
    slide.addChart(c[type], [a,b], opts);
  } else slide.addChart(c[type], ['pie','doughnut'].includes(type) ? [a] : [a,b], opts);
  text(slide, '模拟数据，仅供核对图表。',.75,6.87,10,.33,12,{color:colors.muted});
  slide.addNotes('核对'+names[i]+'的数值和图例。');
  await save(deck, dir+'/'+type+'.pptx');
}
(async()=>{for(const [i,t] of types.entries())await build(t,i,process.argv[2])})()
  .catch(e=>{console.error(e);process.exitCode=1});
"""


def generate_charts(tmp, output):
    (tmp/"charts.cjs").write_text(TYPES, encoding="utf-8")
    subprocess.run(["node", "charts.cjs", output, *KINDS], cwd=tmp, check=True, timeout=45)


def check_chart(path, schemas):
    cli("validate", path, "--final", *schemas)
    _, page = cli("deck", path, "--check")
    chart, = [obj for obj in page["objects"] if "series" in obj]
    with ZipFile(path) as archive:
        assert not any(f.is_dir() for f in archive.infolist())
        part, = [n for n in archive.namelist() if n.startswith("ppt/charts/chart") and n.endswith(".xml")]
        root = ET.fromstring(archive.read(part))
        assert font_pairs(root) == {FIGURE}, (path, font_pairs(root))
        for color in root.iter("{*}srgbClr"):
            val = color.get("val")
            assert val[:2] == val[2:4] == val[4:], (part, val)
    a, b = [18, 21, 16, 24], [12, 14, 19, 17]
    stem = path.stem
    if stem in ("scatter", "bubble", "bubble3d"):
        series, = chart["series"]
        assert series["values"] == b and series["xVal"] == list(map(str, a))
        if stem != "scatter":
            assert series["bubbleSize"] == ["25", "16", "10", "30"]
    else:
        assert chart["categories"] == ["一月", "二月", "三月", "四月"]
        assert [s["values"] for s in chart["series"]] == ([a] if stem in ("pie", "doughnut") else [a, b])
    if stem == "bar3d":
        assert chart["plots"] == ["bar3DChart"]
        assert len(root.findall(".//"+C+"bar3DChart/"+C+"axId")) == 3
    if stem == "combo":
        assert chart["plots"] == ["barChart", "lineChart"]
    if stem in ("line", "combo"):
        assert root.find(".//"+C+"lineChart/"+C+"grouping").get("val") == "standard"
    if stem in ("line", "combo", "area", "radar"):
        for kind in ("lineChart", "areaChart", "radarChart"):
            assert root.find(".//"+C+kind+"/"+C+"ser/"+C+"invertIfNegative") is None


def variant(source, dest, mutate):
    with ZipFile(source) as old, ZipFile(dest, "x") as new:
        for item in old.namelist():
            data = old.read(item)
            if item.startswith("ppt/charts/chart") and item.endswith(".xml"):
                tree = ET.fromstring(data)
                mutate(tree)
                data = ET.tostring(tree)
            new.writestr(item, data)


def check_extensions(tmp, schemas):
    # Recreate the empty label extension observed in native resaves, alongside
    # a populated extension with the same URI that must stay untouched.
    uri = "{CE6537A1-D6FC-4f65-9D91-7224C49458BB}"

    def extensions(tree):
        labels = tree.find(".//"+C+"dLbls")
        for node in [labels, *labels.findall(C+"dLbl")]:
            listing = ET.SubElement(node, C+"extLst")
            ET.SubElement(listing, C+"ext", uri=uri)
        keep = ET.SubElement(listing, C+"ext", uri=uri)
        ET.SubElement(keep, "{http://schemas.microsoft.com/office/drawing/2012/chart}showLeaderLines", val="0")

    source, repaired, again = (tmp/(name+".pptx") for name in ("raw", "fixed", "again"))
    variant(tmp/"pie.pptx", source, extensions)
    if schemas:
        assert "c:ext" in cli("validate", source, "--final", *schemas, fails=True)
    before = source.read_bytes()
    for src, dest, count in ((source, repaired, 5), (repaired, again, 0)):
        info, = cli("compose", src, dest, "--repair-label-extensions")
        assert info["label_extensions_removed"] == count
        cli("validate", dest, "--final", *schemas)
        cli("roundtrip", src, dest)
        with ZipFile(src) as old, ZipFile(dest) as new:
            assert set(old.namelist()) == set(new.namelist())
            changed = [name for name in old.namelist() if old.read(name) != new.read(name)]
            if count:
                name, = changed
                assert name.startswith("ppt/charts/chart")
                root = ET.fromstring(new.read(name))
                kept, = [n for n in root.iter(C+"ext") if n.get("uri") == uri]
                assert kept.find("{*}showLeaderLines").get("val") == "0"
            else:
                assert not changed
    assert before == source.read_bytes()


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        install(tmp)
        generate_charts(tmp, tmp)
        schemas = ["--schemas", os.environ["OFFICE_SCHEMAS"]] if os.getenv("OFFICE_SCHEMAS") else []
        for kind in KINDS:
            check_chart(tmp/(kind+".pptx"), schemas)
        bad = tmp/"axis.pptx"
        variant(tmp/"scatter.pptx", bad, lambda root: ET.SubElement(root.find(".//"+C+"valAx"), C+"auto", val="1"))
        assert "category setting on value axis" in cli("validate", bad, "--final", fails=True)
        check_extensions(tmp, schemas)
