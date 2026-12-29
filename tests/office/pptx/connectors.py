"""Independent connector diagnostics. Free lines are legal PowerPoint objects."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from lxml import etree as ET
from pptx import Presentation
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.util import Inches

from edit import cli

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def sample(path):
    deck = Presentation()
    page = deck.slides.add_slide(deck.slide_layouts[6])
    boxes = []
    for i, text in enumerate(("来源", "目标", "旁路")):
        item = page.shapes.add_shape(MSO_SHAPE.RECTANGLE, *map(Inches, (1+3*i, 2, 2, 1)))
        item.text = text
        boxes.append(item)
    line = page.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, *map(Inches, (3, 2.5, 4, 2.5)))
    line.begin_connect(boxes[0], 3)
    line.end_connect(boxes[1], 1)
    ET.SubElement(line.element.find("{*}spPr").get_or_add_ln(), A+"tailEnd", type="triangle")
    page.notes_slide.notes_text_frame.text = "确认两端的连接关系。"
    deck.save(path)


def check_edits(tmp, source):
    schema = ["--schemas", os.environ["OFFICE_SCHEMAS"]] if os.getenv("OFFICE_SCHEMAS") else []
    copy = tmp/"copy.pptx"
    edit = tmp/"edit.pptx"
    cli("compose", source, copy, "--slides", "1,1")
    cli("spot", copy, "--slide", 2, "--shape", 3, "--text", "目标", "--replace", "副本", "-o", edit)
    for path in (source, edit):
        cli("validate", path, "--final", *schema)
        _, *pages = cli("deck", path, "--check")
        assert len(pages) == (1 if path == source else 2)
        for i, page in enumerate(pages):
            assert page["notes"] == "确认两端的连接关系。"
            assert page["objects"][1]["text"] == ("目标" if not i else "副本")
            assert page["objects"][-1]["connector"] == dict(
                start=dict(shape=2, site=3), end=dict(shape=3, site=1),
                route="straight", head="none", tail="triangle")


def variants(tmp, source):
    cases = [
        ("missing connector target", lambda c, e: e.set("id", "99999")),
        ("invalid connector site", lambda c, e: e.set("idx", "4")),
        ("connector targets itself", lambda c, e: e.set("id", "5")),
        (None, lambda c, e: e.set("id", "4")),
        (None, lambda c, e: e.set("idx", "2")),
        (None, lambda c, e: e.getparent().remove(e)),
        (None, lambda c, e: c.find(".//{*}ln").remove(c.find(".//{*}tailEnd"))),
    ]
    for i, (problem, change) in enumerate(cases):
        deck = Presentation(source)
        line = deck.slides[0].shapes[-1].element
        change(line, line.find(".//{*}endCxn"))
        file = tmp/f"case{i}.pptx"
        deck.save(file)
        result = cli("validate", file, "--final", fails=bool(problem))
        if problem:
            assert problem in result, result
        report = cli("roundtrip", source, file, fails=True)
        assert json.loads(report)["changes"] == [[1, "connectors"]]
    deck = Presentation(source)
    line = deck.slides[0].shapes[-1].element
    line.find(".//{*}endCxn").set("id", "+00000000000003")
    line.find(".//{*}prstGeom").set("prst", "straightConnector1")
    deck.save(tmp/"equal.pptx")
    cli("validate", tmp/"equal.pptx", "--final")
    cli("roundtrip", source, tmp/"equal.pptx")
    deck.slides[0].shapes[2].element.find(".//{*}cNvPr").set("id", "003")
    deck.save(tmp/"duplicate.pptx")
    assert "duplicate shape ID" in cli("validate", tmp/"duplicate.pptx", "--final", fails=True)
    deck = Presentation(source)
    shapes = deck.slides[0].shapes
    shapes.add_group_shape(list(shapes))
    deck.save(tmp/"group.pptx")
    cli("validate", tmp/"group.pptx", "--final")
    _, page = cli("deck", tmp/"group.pptx")
    line = page["objects"][0]["children"][-1]
    assert line["connector"]["end"] == dict(shape=3, site=1)


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        source = tmp/"source.pptx"
        sample(source)
        check_edits(tmp, source)
        variants(tmp, source)
