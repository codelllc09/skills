"""Free coordinates, local slide edits and native connections to existing shapes."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn
from pptx.util import Inches

from edit import cli
from fixture import defense


def fixture(tmp):
    defense(tmp/"seed.pptx")
    deck = Presentation(tmp/"seed.pptx")
    page = deck.slides[2]
    source = page.shapes.add_shape(MSO_SHAPE.RECTANGLE, *map(Inches, (.6, 3.8, 1.8, .8)))
    source.text = "提出"
    tilted = page.shapes.add_shape(MSO_SHAPE.RECTANGLE, *map(Inches, (7, 5.5, .5, .5)))
    tilted.rotation = 90
    nested = page.shapes.add_shape(MSO_SHAPE.RECTANGLE, *map(Inches, (8, 5.5, .5, .5)))
    page.shapes.add_group_shape([nested])
    tree = page.element.find(".//{*}spTree")
    ET.SubElement(tree, qn("p:extLst"))
    for n, slide in enumerate(deck.slides):
        for part in (slide, slide.notes_slide):
            part.element.find(".//{*}fld/{*}t").text = str((8, 9, 7)[n])
    order = deck.slides._sldIdLst
    order.insert(0, order[-1])
    deck.save(tmp/"source.pptx")
    return source.shape_id, tilted.shape_id, nested.shape_id


def apply(source, dest, nodes, edges, *, fails=False):
    spec = dest.with_suffix(".json")
    spec.write_text(json.dumps(dict(nodes=nodes, edges=edges)), encoding="utf-8")
    return cli("draw", source, spec, "--slide", 1, "-o", dest, fails=fails)


def unchanged(source, dest, *, template=False):
    with ZipFile(source) as original, ZipFile(dest) as saved:
        path = "ppt/slides/slide3.xml"
        assert original.namelist() == saved.namelist()
        expected = {path, "[Content_Types].xml"} if template else {path}
        assert {p for p in original.namelist() if original.read(p) != saved.read(p)} == expected
        old, new = [ET.fromstring(z.read(path)).find(".//{*}spTree") for z in (original, saved)]
        assert new[-1].tag == qn("p:extLst")
        for a, b in zip(old[:-1], new):
            assert ET.tostring(a) == ET.tostring(b)
        return new


def drawing(tmp, first, schema):
    source, dest, closed = (tmp/name for name in ("source.pptx", "open.pptx", "loop.pptx"))
    nodes = [
        ["gate", "通过？", "diamond", 3.5, 3.45, 2.1, 1.5, "#f3eee6", "785943", 16],
        ["done", "归档", "roundRect", 7.1, 3.8, 2.1, .8, "E6ECE7", "", 17, {"bold": True}],
        ["fix", "修改\nV2 & <A>", "rect", 3.65, 5.6, 1.8, .8, "", "776655", 15],
        ["mark", "否", "text", 4.8, 5, .5, .3, "", "", 14, {"ink": "872727", "align": "left"}],
    ]
    edges = [[first, 3, "gate", 1, "straight", True], ["gate", 3, "done", 1, "straight", True],
             ["gate", "2", "fix", "0", "straight", True]]
    result, = apply(source, dest, nodes, edges)
    assert len(result["edges"]) == 3 and set(result["nodes"]) == {n[0] for n in nodes}
    tree = unchanged(source, dest)
    items = {s.find("./*/{*}cNvPr").get("name"): s for s in tree.findall("{*}sp")}
    assert items["gate"].find("{*}spPr/{*}solidFill/{*}srgbClr").get("val") == "F3EEE6"
    assert items["fix"].find("{*}spPr/{*}noFill") is not None
    assert items["done"].find("{*}spPr/{*}ln/{*}noFill") is not None
    assert items["done"].find(".//{*}rPr").get("b") == "1"
    assert items["mark"].find(".//{*}pPr").get("algn") == "l"
    assert items["mark"].find(".//{*}rPr/{*}solidFill/{*}srgbClr").get("val") == "872727"
    assert items["fix"].find(".//{*}ea").get("typeface") == "SimSun"
    assert items["fix"].find(".//{*}latin").get("typeface") == "Times New Roman"
    fix = result["nodes"]["fix"]
    line = [fix, 1, first, 2, "elbow", True, {"dash": True, "width": 1.5, "color": "614A31"}]
    added, = apply(dest, closed, [], [line])
    last = unchanged(dest, closed)[-2]
    assert last.find(".//{*}ln").get("w") == "19050"
    assert last.find(".//{*}ln/{*}solidFill/{*}srgbClr").get("val") == "614A31"
    assert last.find(".//{*}prstDash").get("val") == "dash"
    cli("validate", closed, "--final", *schema)
    _, page = cli("deck", closed, "--slide", 1, "--check")
    assert not page["review"] and page["notes"] == "下一步扩大样本。"
    assert next(s for s in page["objects"] if s["id"] == fix)["text"] == "修改\nV2 & <A>"
    lines = [s for s in page["objects"] if "connector" in s]
    assert [s["id"] for s in lines] == result["edges"]+added["edges"]
    lookup = result["nodes"].get
    for obj, (a, i, b, j, route, *_) in zip(lines, edges+[line]):
        assert obj["connector"] == dict(start=dict(shape=lookup(a, a), site=int(i)),
                                        end=dict(shape=lookup(b, b), site=int(j)),
                                        route="bentConnector2" if route == "elbow" else "straight",
                                        head="none", tail="triangle")


def elbow(tmp, first, schema):
    source, dest = tmp/"source.potx", tmp/"elbow.pptx"
    with ZipFile(tmp/"source.pptx") as z, ZipFile(source, "x") as out:
        for name in z.namelist():
            data = z.read(name)
            if name == "[Content_Types].xml":
                data = data.replace(b"presentationml.presentation.main+xml", b"presentationml.template.main+xml")
            out.writestr(name, data)
    before = source.read_bytes()
    node = ["n", "接收", "rect", 3.6, 5.5, 1.8, .8, "", "604A34", 16]
    edges = [[first, 2, "n", 0, "elbow", False]]
    apply(source, dest, [node], edges)
    assert source.read_bytes() == before
    shape = unchanged(source, dest, template=True)[-2]
    assert shape.find(".//{*}prstGeom").get("prst") == "bentConnector3"
    xf = shape.find(".//{*}xfrm")
    assert xf.get("rot") == "5400000" and xf.get("flipV") == "1"
    cli("validate", dest, "--final", *schema)
    _, page = cli("deck", dest, "--slide", 1)
    assert page["objects"][-1]["xywh"] == [1.5, 4.6, 3.0, .9]
    assert page["objects"][-1]["connector"]["tail"] == "none"


def rejection(tmp, first, tilted, nested):
    source, out = tmp/"source.pptx", tmp/"invalid.pptx"
    node = ["n", "任务", "rect", 5, 4, 2, 1, "", "646464", 14]
    edge = [first, 3, "n", 1, "straight", True]
    cases = [
        ([node, node], [edge]), ([node+[{"width": -1}]], []),
        ([[*node[:3], 9.9, *node[4:]]], []), ([node], [[tilted, *edge[1:]]]),
        ([node], [[nested, *edge[1:]]]), ([node], [edge, [first, 4, *edge[2:]]]),
        ([node], [[first, True, *edge[2:]]]), ([node], [[*edge[:-1], "false"]]),
    ]
    for nodes, edges in cases:
        assert "row" in apply(source, out, nodes, edges, fails=True)
        assert not out.exists()
    spec = tmp/"repeated.json"
    spec.write_text('{"nodes":[],"nodes":[],"edges":[]}', encoding="utf-8")
    assert "duplicate JSON key" in cli("draw", source, spec, "--slide", 1, "-o", out, fails=True)
    assert not out.exists()
    before = source.read_bytes()
    apply(source, source, [node], [edge], fails=True)
    assert source.read_bytes() == before


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        first, tilted, nested = fixture(tmp)
        schema = ["--schemas", os.environ["OFFICE_SCHEMAS"]] if os.getenv("OFFICE_SCHEMAS") else []
        drawing(tmp, first, schema)
        elbow(tmp, first, schema)
        rejection(tmp, first, tilted, nested)
