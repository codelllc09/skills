"""Native chart data and markup. Exercise the installed generator and CLI."""
from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import warnings
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter, coordinate_to_tuple
from openpyxl.worksheet.table import Table
from pptx import Presentation

from edit import cli
from fixture import defense
from styles import FIGURE, font_pairs, install

KINDS = ("bar", "line", "area", "radar", "pie", "doughnut", "combo", "scatter", "bubble", "bubble3d", "bar3d")
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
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


def zero_charts(tmp, output):
    script = """
const save = require('./create.cjs'), Deck = require('pptxgenjs'), assert = require('node:assert/strict');
const d = new Deck(), sources = [];
d.layout = 'LAYOUT_WIDE';
d.author = d.company = '';
const opts = {x:1,y:1,w:10,h:5,showValue:true};
for (const kind of process.argv.slice(2)) {
  const a = {name:'甲',labels:['春','夏','秋','冬'],values:[0,1,0,3]};
  const b = {name:'乙',labels:a.labels.slice(),values:[4,0,2,0]};
  const slide = d.addSlide();
  if (kind === 'scatter' || kind.startsWith('bubble')) {
    delete a.labels;
    delete b.labels;
    if (kind !== 'scatter') b.sizes = [0,2,0,5];
  }
  if (kind === 'combo') slide.addChart([{type:'bar',data:[a]},{type:'line',data:[b]}], {...opts});
  else slide.addChart(d.ChartType[kind], ['pie','doughnut'].includes(kind) ? [a] : [a,b], {...opts});
  sources.push(a,b);
}
const gap = {name:'间隔',labels:['甲','乙','丙'],values:[null,0,1]};
d.addSlide().addChart('line',[gap],{...opts});
sources.push(gap);
const before = JSON.stringify(sources);
save(d, process.argv[1]).then(() => assert.equal(JSON.stringify(sources), before))
  .catch(error => { console.error(error); process.exitCode = 1; });
"""
    subprocess.run(["node", "-e", script, output, *KINDS], cwd=tmp, check=True, timeout=45)


def check_zeros(path):
    # Read worksheet values independently. A zero missing in both caches would otherwise pass.
    cli("deck", path, "--check")
    for kind, slide in zip((*KINDS, "gap"), Presentation(path).slides, strict=True):
        chart, = [s.chart for s in slide.shapes if s.has_chart]
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Workbook contains no stylesheet", module="openpyxl.*")
            book = load_workbook(BytesIO(chart.part.chart_workbook.xlsx_part.blob), data_only=True)
        columns = list(zip(*list(book.active.values)[1:]))
        if kind == "gap":
            assert columns[1] == (None, 0, 1)
        elif kind in ("scatter", "bubble", "bubble3d"):
            assert columns[:2] == [(0, 1, 0, 3), (4, 0, 2, 0)]
            if kind != "scatter":
                assert columns[2] == (0, 2, 0, 5)
        else:
            assert columns[1] == (0, 1, 0, 3)
            if kind not in ("pie", "doughnut"):
                assert columns[2] == (4, 0, 2, 0)


def check_generated_tables(path):
    """These generated workbooks each contain just one rectangular dataset."""
    with ZipFile(path) as pkg:
        books = [n for n in pkg.namelist() if n.endswith(".xlsx")]
        assert books
        for name in books:
            with ZipFile(BytesIO(pkg.read(name))) as book:
                sheet = ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
                table = ET.fromstring(book.read("xl/tables/table1.xml"))
                cells = sheet.findall("{*}sheetData/{*}row/{*}c")
                rows, columns = zip(*(coordinate_to_tuple(c.get("r")) for c in cells))
                expected = f"A1:{get_column_letter(max(columns))}{max(rows)}"
                assert table.get("ref") == expected, (path.name, table.get("ref"), expected)
                assert len(table.findall("{*}tableColumns/{*}tableColumn")) == max(columns)
                assert not sheet.findall("{*}tableParts")  # do not activate an unused Excel table


def replace_book(source, output, change):
    with ZipFile(source) as outer, ZipFile(output, "x") as dest:
        for n in outer.namelist():
            blob = outer.read(n)
            dest.writestr(n, change(blob) if n.endswith(".xlsx") else blob)


def rewrite_part(blob, part, change):
    stream = BytesIO()
    with ZipFile(BytesIO(blob)) as old, ZipFile(stream, "w") as new:
        assert part in old.namelist()
        for name in old.namelist():
            data = old.read(name)
            if name == part:
                changed = change(data)
                assert data != changed
                data = changed
            new.writestr(name, data)
    return stream.getvalue()


def workbook_owners(tmp, bad):
    """Renumbering every embedded file does not create a new defect on every slide."""
    def rename(src, dest, share=False):
        with ZipFile(src) as pkg, ZipFile(dest, "x") as out:
            for name in pkg.namelist():
                data = pkg.read(name)
                if name.endswith(".rels") or name == "[Content_Types].xml":
                    data = data.replace(b"Microsoft_Excel_Worksheet", b"Workbook")
                if share and name.endswith("chart2.xml.rels"):
                    data = data.replace(b"Workbook2.xlsx", b"Workbook1.xlsx")
                out.writestr(name.replace("Microsoft_Excel_Worksheet", "Workbook"), data)

    changed = tmp/"rename.pptx"
    rename(bad, changed)
    args = "--original", bad
    same, = cli("validate_pptx", changed, *args)
    assert same["preexisting"] == same["renamed_workbooks"] == 1
    assert "Workbook1.xlsx!" in same["inherited"][0][0] and not same["issues"]
    cli("validate_pptx", changed, *args, "--final", fails=True)

    double, renamed = tmp/"twice.pptx", tmp/"twice-renamed.pptx"
    cli("compose", bad, double, "--slides", "1,1")
    rename(double, renamed)
    result = json.loads(cli("validate_pptx", renamed, *args, fails=True))
    assert result["preexisting"] == 1 and len(result["issues"]) == 1
    assert "Workbook2.xlsx!" in result["issues"][0][0]
    assert result["workbook_locations"] == {"ppt/embeddings/Workbook2.xlsx": dict(slide=2, chart=1)}
    ordered = tmp/"renamed-reversed.pptx"
    cli("compose", renamed, ordered, "--slides", "2,1")
    reordered = json.loads(cli("validate_pptx", ordered, *args, fails=True))
    assert reordered["issues"] == result["issues"]
    assert reordered["workbook_locations"] == {"ppt/embeddings/Workbook2.xlsx": dict(slide=1, chart=1)}
    shared = tmp/"twice-shared.pptx"
    rename(double, shared, share=True)
    assert not json.loads(cli("validate_pptx", shared, *args, fails=True))["inherited"]

    # A different slide must not inherit the first slide's warning, even at the same path.
    moved = tmp/"other-slide.pptx"
    from compatibility import make
    make(bad, moved, {"ppt/presentation.xml": lambda r: r.find(".//{*}sldId").set("id", "4321")})
    assert not json.loads(cli("validate_pptx", moved, *args, fails=True))["inherited"]
    new = tmp/"other-bytes.pptx"
    replace_book(bad, new, lambda b: rewrite_part(b, "xl/tables/table1.xml",
                                                 lambda data: data.replace(b"A1:B5'", b"A1:B9'")))
    assert not json.loads(cli("validate_pptx", new, *args, fails=True))["inherited"]


def table_cases(tmp, schemas):
    for kind, ref, issue in (("default", "A1:B5'", "invalid table range"),
                             ("bubble", "A1:C3", "incomplete generated table range"),
                             ("line", "A1:D5", "table column count")):
        source, bad = tmp/(kind+".pptx"), tmp/(kind+"-bad.pptx")
        def set_ref(data):
            root = ET.fromstring(data)
            root.set("ref", ref)
            return ET.tostring(root)

        replace_book(source, bad, lambda b: rewrite_part(b, "xl/tables/table1.xml", set_ref))
        before = bad.read_bytes()
        assert issue in cli("deck", bad, "--slide", 1, "--check", fails=True)
        result = json.loads(cli("validate_pptx", bad, "--final", fails=True))
        assert any("!xl/tables/table1.xml" in item[0] and item[1] == issue for item in result["issues"])
        inherited, = cli("validate_pptx", bad, "--original", bad)
        assert inherited["preexisting"] and not inherited["issues"]
        cli("validate_pptx", bad, "--original", bad, "--final", fails=True)
        assert bad.read_bytes() == before
        report, = cli("validate_pptx", source, "--final", *schemas)
        assert report["workbooks"] == 1 and report["xsd_requested"] == bool(schemas)
        assert (report["schema_checked"] > 0) == (report["embedded_schema_checked"] > 0) == bool(schemas)
        if kind == "default":
            workbook_owners(tmp, bad)
            twice = tmp/"stale-and-invalid.pptx"
            replace_book(bad, twice, lambda b: rewrite_part(b, "xl/worksheets/sheet1.xml",
                         lambda data: data.replace(b">2.5<", b">2.4<")))
            report = cli("deck", twice, "--check", fails=True)
            assert issue in report and "inconsistent chart cache" in report
            if schemas:
                wrong = tmp/"bad-sheet-attribute.pptx"
                replace_book(bad, wrong, lambda b: rewrite_part(b, "xl/worksheets/sheet1.xml",
                             lambda data: data.replace(b"<worksheet ", b'<worksheet unknown="1" ')))
                plain = json.loads(cli("validate_pptx", wrong, "--final", fails=True))
                assert not plain["xsd_requested"] and plain["issues"] == result["issues"]
                strict = json.loads(cli("validate_pptx", wrong, "--final", *schemas, fails=True))
                assert any(row[1] == issue for row in strict["issues"]), strict
                assert any(row[1] == "schema" and row[0].endswith("!xl/worksheets/sheet1.xml")
                           for row in strict["issues"])


def real_table(tmp, schemas):
    """An actual table can be smaller than the data and live next to other worksheets."""
    def with_table(blob):
        wb = load_workbook(BytesIO(blob))
        wb.active["D1"], wb.active["D2"], wb.active["D3"] = "备注", "甲", "乙"
        wb.active.add_table(Table(displayName="Table1", ref="D1:D3"))
        out = BytesIO()
        wb.save(out)
        return out.getvalue()

    raw, source = tmp/"input.pptx", tmp/"small-table.pptx"
    defense(raw)
    replace_book(raw, source, with_table)
    before = source.read_bytes()
    cli("validate_pptx", source, "--final", *schemas)
    cli("deck", source, "--check", "--slide", 2)
    assert source.read_bytes() == before
    for part, change, reason in (
            ("xl/workbook.xml", lambda b: b"<other/>", "invalid workbook root"),
            ("xl/worksheets/sheet2.xml", lambda b: b"<other/>", "invalid sheet root"),
            ("xl/_rels/workbook.xml.rels", lambda b: b.replace(b'/worksheet"', b'/image"', 1),
             "invalid sheet link"),
            ("xl/_rels/workbook.xml.rels", lambda b: b.replace(b"sheet2.xml", b"sheet1.xml"),
             "duplicate sheet target"),
            ("xl/worksheets/_rels/sheet1.xml.rels", lambda b: b.replace(b"/table1.xml", b"/absent.xml"),
             "missing target"),
            ("xl/worksheets/_rels/sheet1.xml.rels", lambda b: b.replace(b'/table"', b'/image"'),
             "invalid worksheet table link"),
            ("xl/worksheets/sheet2.xml", lambda b: b[:-4], "XML syntax")):
        bad = tmp/(reason+".pptx")
        replace_book(source, bad, lambda b: rewrite_part(b, part, change))
        report = json.loads(cli("validate_pptx", bad, "--final", fails=True))
        assert any(row[1] == reason for row in report["issues"]), report
        if schemas:
            assert reason in cli("validate_pptx", bad, "--final", *schemas, fails=True)
        assert reason in cli("deck", bad, "--check", "--slide", 2, fails=True)
        cli("deck", bad, "--check", "--slide", 1)


def check_chart(path, schemas):
    cli("validate_pptx", path, "--final", *schemas)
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


def cache_cases(tmp):
    # The second plot's category names are not exposed by the first plot.
    for kind, field, plot, series in (("combo", "cat", 2, 1), ("bar", "val", 1, 2), ("bubble", "bubbleSize", 1, 1)):
        def alter(tree):
            point = tree.findall(".//"+C+"ser/"+C+field)[-1].findall(".//"+C+"pt/"+C+"v")[-1]
            point.text = "新类别" if field == "cat" else "93.25"
        source, dest = tmp/(kind+".pptx"), tmp/(kind+"-cache.pptx")
        variant(source, dest, alter)
        result = json.loads(cli("roundtrip", source, dest, fails=True))
        assert result["changes"] == [[1, "objects"]]
        assert result["locations"] == [dict(slide=1, shape=3, kind="cache", plot=plot, series=series,
                                             field=field, point=4)]
        assert "新类别" not in str(result) and "93.25" not in str(result)
    source, dest = tmp/"bar.pptx", tmp/"shared.pptx"
    replace_book(source, dest, lambda blob: rewrite_part(blob, "xl/sharedStrings.xml",
                 lambda b: b.replace("四月".encode(), "五月".encode())))
    shared = json.loads(cli("roundtrip", source, dest, fails=True))
    assert shared["changes"] == [[1, "workbooks"]]
    assert dict(slide=1, shape=3, kind="workbook", part="xl/worksheets/sheet1.xml",
                cell="A5") in shared["locations"], shared
    assert "五月" not in str(shared)

    def empty_corner(data, text):
        strings = ET.fromstring(data)
        first = strings.find("{*}si/{*}t")
        assert not first.text
        first.attrib.pop("{http://www.w3.org/XML/1998/namespace}space")
        first.text = text
        return ET.tostring(strings)

    for suffix, text in (("empty", None), ("space", " ")):
        changed = tmp/(suffix+".pptx")
        replace_book(source, changed, lambda b: rewrite_part(b, "xl/sharedStrings.xml",
                                                             lambda data: empty_corner(data, text)))
        delta = json.loads(cli("roundtrip", source, changed, fails=True))
        assert delta["changes"] == [[1, "workbooks"]]
        assert [l["cell"] for l in delta["locations"] if "cell" in l] == ([] if text is None else ["A1"])
        raw = json.loads(cli("roundtrip", source, changed, "--raw-formats", fails=True))
        assert [l["cell"] for l in raw["locations"] if "cell" in l] == ["A1"]


def label_positions(tmp):
    source = tmp/"default.pptx"

    def change(root, mode):
        plot = root.find(".//"+C+"barChart")
        row = plot.find(C+"ser")
        labels = plot.find(C+"dLbls")
        if mode == "mixed":
            other = deepcopy(row)
            for field in ("idx", "order"):
                other.find(C+field).set("val", "1")
            row.addnext(other)
            row = other
        if mode != "overridden":
            row.remove(row.find(C+"dLbls"))
        if mode == "point":
            point = ET.Element(C+"dLbl")
            labels.insert(0, point)
            ET.SubElement(point, C+"idx", val="0")
            ET.SubElement(point, C+"dLblPos", val="r")
        else:
            lead = labels.find(C+"showLegendKey")
            lead.addprevious(ET.Element(C+"dLblPos", val="outEnd" if mode == "valid" else "r"))
        if mode in ("off", "implicit"):
            labels.find(C+"showVal").set("val", "0")
            if mode == "implicit":
                labels.remove(labels.find(C+"showCatName"))

    for mode in ("valid", "overridden", "off", "inherited", "implicit", "point", "mixed"):
        dest = tmp/("label-"+mode+".pptx")
        variant(source, dest, lambda root: change(root, mode))
        if mode in ("valid", "overridden", "off"):
            cli("validate_pptx", dest, "--final")
            continue
        result = json.loads(cli("validate_pptx", dest, "--original", source, fails=True))
        assert [i[1:] for i in result["issues"]] == [["invalid label position", "barChart", "r"]]
        if mode == "inherited":
            assert "invalid label position" in cli("deck", dest, "--check", "--slide", 1, fails=True)


def label_overrides(tmp):
    """A missing display flag differs from an explicit zero, even on one point."""
    source = tmp/"default.pptx"

    def sample(mode, point=False):
        def change(root):
            group = root.find(".//"+C+"barChart")
            series = group.find(C+"ser/"+C+"dLbls")
            common = group.find(C+"dLbls")
            if mode == "shadow":
                common.find(C+"showLegendKey").addprevious(ET.Element(C+"dLblPos", val="inEnd"))
                return
            if mode == "plot":
                series.getparent().remove(series)
                return
            labels = series
            if point:
                labels = ET.Element(C+"dLbl")
                series.insert(0, labels)
                ET.SubElement(labels, C+"idx", val="0")
                for item in common:
                    if item.tag.startswith(C+"show") and item.tag != C+"showLeaderLines":
                        labels.append(deepcopy(item))
            for node in list(labels):
                if node.tag.startswith(C+"show") and node.tag not in (C+"showVal", C+"showLeaderLines"):
                    if mode == "all":
                        node.set("val", "1")
                    elif mode == "implicit":
                        labels.remove(node)

        path = tmp/f"{mode}-{point}.pptx"
        variant(source, path, change)
        return path

    for point in (False, True):
        base = sample("one", True) if point else sample("plot")
        implicit, explicit = sample("implicit", point), sample("all", point)
        diff = json.loads(cli("roundtrip", base, implicit, fails=True))
        assert diff["changes"] == [[1, "chart_labels"]], diff
        assert {v["point"] for v in diff["locations"]} == {1 if point else None}
        assert {v["field"] for v in diff["locations"]} == {
            "showLegendKey", "showCatName", "showSerName", "showPercent", "showBubbleSize"}
        same, = cli("roundtrip", implicit, explicit)
        assert not same["changes"] and same["chart_rewrites"] == [1]
        raw = json.loads(cli("roundtrip", implicit, explicit, "--raw-formats", fails=True))
        assert raw["changes"] == [[1, "chart_labels"]] and len(raw["locations"]) == 5

    covered = sample("shadow")
    same, = cli("roundtrip", source, covered)
    assert not same["changes"] and same["chart_rewrites"] == [1]
    raw = json.loads(cli("roundtrip", source, covered, "--raw-formats", fails=True))
    item, = raw["locations"]
    assert item["series"] is None and item["field"] == "position"


def native_styles(tmp):
    """Model a native redistribution of defaults, then introduce one real change."""
    def rewrite(root):
        plot = next(g for g in root.find(".//"+C+"plotArea") if g.find(C+"ser") is not None)
        common = plot.find(C+"dLbls")
        style = common.find(C+"txPr")
        common.remove(style)
        for row in plot.findall(C+"ser"):
            labels = row.find(C+"dLbls")
            if labels is None:
                labels = deepcopy(common)
                labels.append(deepcopy(style))
                row.append(labels)
            props = ET.SubElement(labels, C+"spPr")
            ET.SubElement(props, A+"noFill")
            ET.SubElement(ET.SubElement(props, A+"ln"), A+"noFill")
            if plot.tag == C+"lineChart":
                shape = row.find(C+"spPr")
                shape.remove(shape.find(A+"solidFill"))

    for kind in ("line", "bubble"):
        src, copy = tmp/(kind+".pptx"), tmp/(kind+"-resaved.pptx")
        variant(src, copy, rewrite)
        report, = cli("roundtrip", src, copy)
        assert report["chart_rewrites"] == [1] and not report["changes"]
        raw = json.loads(cli("roundtrip", src, copy, "--raw-formats", fails=True))
        expected = [[1, "formats"]]
        if kind == "bubble":
            expected.append([1, "chart_labels"])  # original plot block was copied to the series
            assert all(i["series"] == 1 for i in raw["locations"])
        assert raw["changes"] == expected

    def alter(path, attr, value):
        def apply(root):
            root.find(".//"+C+"ser/"+path).set(attr, value)
        return apply

    src, copy = tmp/"line.pptx", tmp/"line-resaved.pptx"
    labels = C+"dLbls/"
    for field, fn in [
        ("size", alter(labels+C+"txPr//"+A+"defRPr", "sz", "1950")),
        ("line", alter(C+"spPr/"+A+"ln/"+A+"solidFill/"+A+"srgbClr", "val", "951B1B")),
        ("fill", alter(C+"marker/"+C+"spPr/"+A+"solidFill/"+A+"srgbClr", "val", "951B1B")),
        ("line_width", alter(labels+C+"spPr/"+A+"ln", "w", "19050")),
    ]:
        bad = tmp/("format-"+field+".pptx")
        variant(copy, bad, fn)
        delta = json.loads(cli("roundtrip", src, bad, fails=True))
        assert field in {x["property"] for x in delta["formats"]}, delta

    for kind, selector, attr, value in [
        ("line", ".//{*}ser/{*}dLbls/{*}showVal", "val", "0"),
        ("bubble", ".//{*}bubbleChart/{*}dLbls/{*}numFmt", "formatCode", "0.0% PRIVATE"),
        ("pie", ".//{*}dLbl/{*}showLegendKey", "val", "1"),
    ]:
        bad = tmp/(kind+"-label.pptx")
        original = tmp/(kind+".pptx")
        variant(original, bad, lambda root: root.find(selector).set(attr, value))
        delta = json.loads(cli("roundtrip", original, bad, fails=True))
        label, = delta["locations"]
        assert label["kind"] == "label" and label["field"] == selector.split("}")[-1]
        assert label["point"] == (1 if kind == "pie" else None)
        assert delta["changes"] == [[1, "chart_labels"]] and "PRIVATE" not in str(delta)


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
        subprocess.run(["node", "create.cjs", "default.pptx"], cwd=tmp, check=True, timeout=30)
        for kind in ("default", *KINDS):
            check_generated_tables(tmp/(kind+".pptx"))
        schemas = ["--schemas", os.environ["OFFICE_SCHEMAS"]] if os.getenv("OFFICE_SCHEMAS") else []
        zero_charts(tmp, tmp/"zeros.pptx")
        check_zeros(tmp/"zeros.pptx")
        cli("validate_pptx", tmp/"zeros.pptx", "--final", *schemas)
        table_cases(tmp, schemas)
        real_table(tmp, schemas)
        cache_cases(tmp)
        label_positions(tmp)
        label_overrides(tmp)
        native_styles(tmp)
        for kind in KINDS:
            check_chart(tmp/(kind+".pptx"), schemas)
        bad = tmp/"axis.pptx"
        variant(tmp/"scatter.pptx", bad, lambda root: ET.SubElement(root.find(".//"+C+"valAx"), C+"auto", val="1"))
        assert "category setting on value axis" in cli("validate", bad, "--final", fails=True)
        check_extensions(tmp, schemas)
