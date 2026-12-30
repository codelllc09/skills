"""Regression cases for template changes that can disappear behind the page layer."""
from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml.ns import qn
from pptx.util import Inches

from edit import cli
from samples import MC, P, P14
from templates import fixed, layers


def layer_links(tmp, schema):
    source, saved = tmp/"links.pptx", tmp/"links-changed.pptx"
    d = Presentation()
    layout = d.slide_layouts[6]
    a, b = [d.slides.add_slide(layout) for _ in range(2)]
    b.element.set("showMasterSp", "false")
    box = fixed(a, layout, "说明", 72)
    props = box.element.find(".//"+P+"cNvPr")
    link = ET.SubElement(props, qn("a:hlinkClick"))
    for name, path in (("a", source), ("b", saved)):
        dest = layout.part.relate_to("https://example.invalid/"+name, RT.HYPERLINK, is_external=True)
        link.set(qn("r:id"), dest)
        d.save(path)
    cli("validate", source, "--final", *schema)
    report = cli("roundtrip", source, saved, fails=True)
    assert json.loads(report)["changes"] == [[1, "inherited"]] and "example.invalid" not in report

    tree = box.element.getparent()
    wrapper = ET.SubElement(tree, MC+"AlternateContent", nsmap={"mc": MC[1:-1], "p14": P14[1:-1]})
    ET.SubElement(wrapper, MC+"Choice", Requires="p14").append(box.element)
    ET.SubElement(wrapper, MC+"Fallback").append(deepcopy(box.element))
    d.save(source)
    for text in wrapper.iter(qn("a:t")):
        text.text = "更改说明"
    d.save(saved)
    assert layers(source, 1)[1]["partial"][0]["kind"] == "alternate content"
    assert "partial" not in layers(source, 2)[1]
    report = json.loads(cli("roundtrip", source, saved, fails=True))
    assert report["review"] == [[1, "inherited alternate content"]]


def picture_data(color, fmt="PNG"):
    data = BytesIO()
    Image.new("RGB", (5, 5), color).save(data, format=fmt)
    return data.getvalue()


def picture_overlap(tmp, schema):
    deck = Presentation()
    src = tmp/"picture-overlap.pptx"
    expected = []

    def picture(shapes, x, width):
        return shapes.add_picture(BytesIO(picture_data("silver")), *map(Inches, (x, .5, width, 2)))

    for case in ("cover", "backdrop", "partial", "touch", "hidden", "group", "hidden-group", "table",
                 "chart", "pictures"):
        page = deck.slides.add_slide(deck.slide_layouts[6])
        shapes = page.shapes
        if "group" in case:
            group = shapes.add_group_shape()
            if case == "hidden-group":
                group.element.find(".//"+P+"cNvPr").set("hidden", "1")
            shapes = group.shapes
        if case in ("backdrop", "partial"):
            image = picture(shapes, .5, 7 if case == "backdrop" else 2)
        coords = list(map(Inches, (1, 1, 5, 1)))
        if case == "table":
            box = shapes.add_table(1, 2, *coords)
        elif case == "chart":
            data = CategoryChartData()
            data.categories = ["A", "B"]
            data.add_series("counts", [1, 2])
            box = shapes.add_chart(XL_CHART_TYPE.PIE, *coords, data)
        elif case == "pictures":
            box = picture(shapes, 1, 5)
        else:
            box = shapes.add_textbox(*coords)
            box.text = "底图上的说明"
        if case not in ("backdrop", "partial"):
            x = .5 if case == "cover" else 6 if case == "touch" else 5
            image = picture(shapes, x, 7 if case == "cover" else 2)
            if case == "hidden":
                image.element.find(".//"+P+"cNvPr").set("hidden", "1")
        ids = [image.shape_id, box.shape_id] if case == "partial" else [box.shape_id, image.shape_id]
        expected.append([["picture overlap", *ids]] if case in ("cover", "partial", "table", "chart", "group") else [])
    deck.save(src)
    before = src.read_bytes()
    report = cli("deck", src, "--check", fails=True)
    header, *pages = [json.loads(line) for line in report.splitlines()]
    flags = [p["review"] for p in pages]
    assert not header["structural"] and flags == expected, flags
    assert not cli("deck", src, "--slide", 2, "--check")[1]["review"]
    partial = cli("deck", src, "--slide", 1, "--check", fails=True)
    assert json.loads(partial.splitlines()[1])["review"] == expected[0]
    assert src.read_bytes() == before


def image_links(tmp, schema):
    source, saved = tmp/"images.pptx", tmp/"images-changed.pptx"
    d = Presentation()
    layout = d.slide_layouts[6]
    a, b = [d.slides.add_slide(layout) for _ in range(2)]
    b.element.set("showMasterSp", "0")
    table = a.shapes.add_table(1, 2, 0, 0, Inches(4), Inches(1))
    for i, color in enumerate(("red", "green")):
        media = Part(PackURI(f"/ppt/media/logo{i}.png"), "image/png", d.part.package, picture_data(color))
        props = table.table.cell(0, i)._tc.get_or_add_tcPr()
        fill = ET.SubElement(props, qn("a:blipFill"))
        blip = ET.SubElement(fill, qn("a:blip"))
        blip.set(qn("r:embed"), layout.part.relate_to(media, RT.IMAGE))
    table.element.find(".//"+P+"cNvPr").set("id", "91")
    layout.element.find(".//"+P+"spTree").append(table.element)
    d.save(source)
    cli("validate", source, "--final", *schema)
    assert layers(source, 1)[1]["fixed"][0]["images"] == ["ppt/media/logo0.png", "ppt/media/logo1.png"]
    media.blob = picture_data("brown")
    d.save(saved)
    assert json.loads(cli("roundtrip", source, saved, fails=True))["changes"] == [[1, "inherited"]]
    d.save(source)
    url = "https://example.invalid/preview.png"
    blip.set(qn("r:link"), layout.part.relate_to(url, RT.IMAGE, is_external=True))
    d.save(saved)
    assert layers(saved, 1)[1]["fixed"][0]["linked"]
    assert json.loads(cli("roundtrip", source, saved, fails=True))["review"] == [
        [1, "missing or linked inherited image"]]
    blip.attrib.pop(qn("r:link"))
    pic = b.shapes.add_picture(BytesIO(picture_data("black")), 0, 0)
    d.save(source)
    pic.element.find(".//"+qn("a:blip")).set(qn("r:link"), b.part.relate_to(url, RT.IMAGE, is_external=True))
    d.save(saved)
    assert json.loads(cli("roundtrip", source, saved, fails=True))["review"] == [[2, "missing or linked image"]]


def notes_and_visibility(tmp, schema):
    source, saved = tmp/"notes.pptx", tmp/"notes-changed.pptx"
    d = Presentation()
    page = d.slides.add_slide(d.slide_layouts[1])
    page.shapes.title.text = "结果"
    notes = page.notes_slide
    notes.notes_text_frame.text = "备注"
    extra = fixed(page, notes, "说明", 78)
    thumb, = [s for s in notes.shapes if s.is_placeholder and
              s.element.find(".//"+P+"ph").get("type") == "sldImg"]
    d.save(source)
    cli("validate", source, "--final", *schema)
    thumb.element.find(".//"+P+"ph").set("idx", "45")
    d.save(saved)
    cli("roundtrip", source, saved)
    for item, field in ((page.shapes.title, "objects"), (thumb, "notes"), (extra, "notes")):
        meta = item.element.find(".//"+P+"cNvPr")
        meta.set("hidden", "1")
        d.save(saved)
        assert json.loads(cli("roundtrip", source, saved, fails=True))["changes"] == [[1, field]]
        del meta.attrib["hidden"]
    thumb.element.getparent().remove(thumb.element)
    d.save(saved)
    assert json.loads(cli("roundtrip", source, saved, fails=True))["changes"] == [[1, "notes"]]


def numeric_ids(tmp, schema):
    source, saved = tmp/"ids.pptx", tmp/"ids-changed.pptx"
    d = Presentation()
    page = d.slides.add_slide(d.slide_layouts[6])
    for i, sid in enumerate(("003", "3")):
        shape = page.shapes.add_textbox(0, Inches(i), Inches(4), Inches(1))
        shape.text = "样本"
        shape.element.find(".//"+P+"cNvPr").set("id", sid)
        d.save(source)
        out = saved if not i else tmp/"ambiguous.pptx"
        result = cli("spot", source, "--slide", 1, "--shape", 3, "--text", "样本", "--replace", "结果",
                     "-o", out, fails=bool(i))
        if i:
            assert "unique target" in result and not out.exists()
        else:
            assert Presentation(out).slides[0].shapes[0].text == "结果"
            cli("validate", out, "--final", *schema)

def charts(tmp, schema):
    source, saved = tmp/"projection.pptx", tmp/"projection-changed.pptx"
    d = Presentation()
    data = CategoryChartData()
    data.categories = ["甲", "乙"]
    data.add_series("样本", [3, 9])
    kinds = ("pie", "area", "line")
    for kind in kinds:
        slide = d.slides.add_slide(d.slide_layouts[6])
        chart = slide.shapes.add_chart(getattr(XL_CHART_TYPE, kind.upper()), *map(Inches, (1, 1, 6, 4)), data).chart
        chart.chart_title.text_frame.text = "原题"
        area = chart.part._element.find(".//"+qn("c:plotArea"))
        plot = area.find(qn("c:"+kind+"Chart"))
        plot.tag = qn("c:"+kind+"3DChart")
        for node in area.iter(qn("c:axId"), qn("c:crossAx")):
            node.set("val", str(abs(int(node.get("val")))))
        if kind == "line":
            for tag in ("marker", "smooth"):
                plot.remove(plot.find(qn("c:"+tag)))
            ET.SubElement(plot, qn("c:axId"), val="83")
            axis = ET.SubElement(area, qn("c:serAx"))
            ET.SubElement(axis, qn("c:axId"), val="83")
            ET.SubElement(axis, qn("c:scaling"))
            ET.SubElement(axis, qn("c:axPos"), val="b")
            ET.SubElement(axis, qn("c:crossAx"), val=plot.find(qn("c:axId")).get("val"))
    d.save(source)
    cli("validate", source, "--final", *schema)
    _, *pages = cli("deck", source, "--check")
    for page, kind in zip(pages, kinds, strict=True):
        obj, = page["objects"]
        assert obj["plots"] == [kind+"3DChart"] and obj["categories"] == ["甲", "乙"]
        assert obj["series"][0]["values"] == [3, 9] and not page["review"]
    d.save(saved)
    cli("roundtrip", source, saved)
    chart.chart_title.text_frame.text = "新题"
    d.save(saved)
    assert json.loads(cli("roundtrip", source, saved, fails=True))["changes"] == [[3, "chart_titles"]]


def unsupported(tmp, schema):
    source, saved = tmp/"stock.pptx", tmp/"stock-copy.pptx"
    d = Presentation()
    first = d.slides.add_slide(d.slide_layouts[6])
    data = CategoryChartData()
    data.categories = ["甲", "乙"]
    for label, values in (("高", [8, 9]), ("低", [3, 4]), ("收", [5, 6])):
        data.add_series(label, values)
    chart = first.shapes.add_chart(XL_CHART_TYPE.LINE, *map(Inches, (1, 1, 6, 4)), data).chart
    plot = chart.part._element.find(".//"+qn("c:lineChart"))
    plot.tag = qn("c:stockChart")
    for tag in ("grouping", "varyColors", "marker", "smooth"):
        plot.remove(plot.find(qn("c:"+tag)))
    d.slides.add_slide(d.slide_layouts[1]).shapes.title.text = "保留下一页"
    d.save(source)
    d.save(saved)
    cli("validate", source, "--final", *schema)
    _, one, two = cli("deck", source)
    assert one["objects"][0]["plots"] == ["stockChart"] and one["review"]
    assert two["objects"][0]["text"] == "保留下一页"
    assert "unsupported plot" in cli("deck", source, "--check", fails=True)
    assert json.loads(cli("roundtrip", source, saved, fails=True))["review"] == [[1, "unsupported plot data"]]


def hidden_chart(tmp, schema):
    path = tmp/"hidden-graph.pptx"
    d = Presentation()
    page = d.slides.add_slide(d.slide_layouts[6])
    data = CategoryChartData()
    data.categories = ["甲", "乙"]
    data.add_series("数量", [3, 9])
    rect = tuple(map(Inches, (1, 1, 6, 4)))
    frame = page.shapes.add_chart(XL_CHART_TYPE.PIE, *rect, data)
    label = page.shapes.add_textbox(*rect)
    label.text = "隐藏标记"
    inner = page.shapes.add_group_shape([frame, label])
    group = page.shapes.add_group_shape([inner])
    group.element.find(".//"+P+"cNvPr").set("hidden", "1")
    d.save(path)
    cli("validate", path, "--final", *schema)
    cli("deck", path, "--check")
    value = frame.chart.part._element.find(".//"+qn("c:val")+"//"+qn("c:pt")+"/"+qn("c:v"))
    value.text = "99"
    d.save(path)
    for options in ([], ["--slide", 1]):
        result = cli("deck", path, "--check", *options, fails=True)
        (flag,) = json.loads(result.splitlines()[1])["review"]
        assert flag[:2] == ["chart", frame.shape_id] and "inconsistent chart cache" in flag[2]


def jpeg(tmp, schema):
    source, saved = tmp/"photo.pptx", tmp/"photo-changed.pptx"
    d = Presentation()
    slide = d.slides.add_slide(d.slide_layouts[6])
    slide.shapes.add_picture(BytesIO(picture_data("gray", "JPEG")), 0, 0)
    d.save(source)
    cli("deck", source, "--check")
    with ZipFile(source) as old, ZipFile(saved, "x") as output:
        for name in old.namelist():
            content = old.read(name)
            if name == "[Content_Types].xml":
                assert b"image/jpeg" in content
                content = content.replace(b"image/jpeg", b"image/jpg")
            output.writestr(name, content)
    result = cli("deck", saved, "--check", fails=True)
    assert "wrong JPEG content type" in result and "image/jpg" in result


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        schema = ["--schemas", os.environ["OFFICE_SCHEMAS"]] if os.getenv("OFFICE_SCHEMAS") else []
        for check in (layer_links, image_links, picture_overlap, notes_and_visibility, numeric_ids,
                      charts, unsupported, hidden_chart, jpeg):
            check(tmp, schema)
