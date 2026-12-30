"""Native connector paths, local label moves and DrawingML line order."""
import json
import os
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from pptx import Presentation
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.util import Inches

from edit import cli

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
CROSS = "connector crosses text box"
ORDER = "invalid connector line order"


def node(page, x, y, title, w=1, h=.5):
    s = page.shapes.add_shape(MSO_SHAPE.RECTANGLE, *map(Inches, (x, y, w, h)))
    s.text = title
    return s


def connect(page, src, start, dst, end, preset):
    line = page.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 1, 1)
    line.begin_connect(src, start)
    line.end_connect(dst, end)
    line.element.find(".//{*}prstGeom").set("prst", preset)
    ET.SubElement(line.element.find("{*}spPr").get_or_add_ln(), A+"tailEnd", type="triangle")
    return line


def rejection(tmp, path, rows):
    spec, out = tmp/"bad.json", tmp/"bad.pptx"
    spec.write_text(json.dumps({"moves": rows}), encoding="utf-8")
    result = cli("draw", path, spec, "--slide", 1, "-o", out, fails=True)
    assert "moves row" in result and not out.exists(), result


def move(tmp, schema):
    source, dest, spec = tmp/"source.pptx", tmp/"dest.pptx", tmp/"spec.json"
    deck = Presentation()
    page = deck.slides.add_slide(deck.slide_layouts[6])
    page.notes_slide.notes_text_frame.text = "原稿不动"
    a = node(page, 1, 1, "提交")
    b = node(page, 6, 1, "复核")
    c = node(page, 6, 4, "修改")
    label = node(page, 6.25, 2.5, "否", .5)
    label.fill.background()
    memo = node(page, 1, 2.5, "版本记录")
    node(page, 3, 2.5, "中间留白")
    down = connect(page, b, 2, c, 0, "line")
    back = connect(page, c, 1, a, 2, "bentConnector2")
    deck.save(source)
    original = source.read_bytes()
    _, clean = cli("deck", source, "--slide", 1)
    assert not clean["review"]
    flags = [[CROSS, down.shape_id, label.shape_id], [CROSS, back.shape_id, memo.shape_id]]
    for extra in ([], ["--slide", 1]):
        report = cli("deck", source, "--check", *extra, fails=True)
        assert json.loads(report.splitlines()[1])["review"] == flags, report
    rows = [[label.shape_id, 6.75, 2.5], [memo.shape_id, 1, 5]]
    spec.write_text(json.dumps({"moves": rows}), encoding="utf-8")
    result, = cli("draw", source, spec, "--slide", 1, "-o", dest)
    assert result["moved"] == [row[0] for row in rows]
    _, page = cli("deck", dest, "--slide", 1, "--check")
    assert not page["review"] and page["notes"] == "原稿不动"
    cli("validate", dest, "--final", *schema)
    with ZipFile(source) as z, ZipFile(dest) as out:
        key = "ppt/slides/slide1.xml"
        assert z.namelist() == out.namelist()
        assert [p for p in z.namelist() if z.read(p) != out.read(p)] == [key]
        expected = ET.fromstring(z.read(key))
        for sid, x, y in rows:
            obj = expected.find(f".//{{*}}cNvPr[@id='{sid}']").getparent().getparent()
            off = obj.find("{*}spPr/{*}xfrm/{*}off")
            off.set("x", str(Inches(x)))
            off.set("y", str(Inches(y)))
        assert ET.tostring(expected) == ET.tostring(ET.fromstring(out.read(key)))
    for invalid in ([a.shape_id, 0, 0], [down.shape_id, 0, 0], [memo.shape_id, 9.5, 1],
                    [True, 1, 1], rows[0], [1, 2]):
        rejection(tmp, source, [rows[0], invalid])
    assert source.read_bytes() == original


def guarded_moves(tmp, schema):
    deck = Presentation()
    page = deck.slides.add_slide(deck.slide_layouts[5])
    title = page.shapes.title
    title.text = "不可移动"
    locked = node(page, 1, 3, "锁定")
    props = locked.element.find(".//{*}cNvSpPr")
    ET.SubElement(props, A+"spLocks", noMove="true")
    tilted = node(page, 2, 3, "旋转")
    tilted.rotation = 45
    nested = node(page, 3, 3, "组内")
    page.shapes.add_group_shape([nested])
    movable = node(page, 4, 3, "说明")
    target = node(page, 8, 3, "目标")
    source, spec, dest = tmp/"guard.pptx", tmp/"new.json", tmp/"new.pptx"
    deck.save(source)
    row = [movable.shape_id, 5, 3]
    for blocked in (title, locked, tilted, nested):
        rejection(tmp, source, [row, [blocked.shape_id, 1, 5]])
    edge = [movable.shape_id, 3, target.shape_id, 1, "straight", True]
    spec.write_text(json.dumps(dict(moves=[row], edges=[edge])), encoding="utf-8")
    cli("draw", source, spec, "--slide", 1, "-o", dest)
    cli("validate", dest, "--final", *schema)
    line = Presentation(dest).slides[0].shapes[-1]
    assert line.begin_x == Inches(6) and line.end_x == Inches(8)
    rejection(tmp, dest, [row])


def geometry(tmp):
    deck, expected = Presentation(), []
    # Start (2,2), finish (6,6). Each test position is the center of a small text box.
    cases = [
        ("straightConnector1", (4, 4), (), True),
        ("line", (5, 3), (), False),
        ("line", (4, 4.5), (), False),  # touches one corner
        ("bentConnector2", (4, 2.25), (), False),  # along the border
        ("bentConnector2", (4, 4), (), False),
        ("bentConnector3", (4, 3), (), True),
        ("bentConnector3", (3, 4), ("val 25000",), True),
        ("bentConnector3", (4, 3), ("val 25000",), False),
        ("bentConnector3", (1, 4), ("val -25000",), True),
        ("bentConnector3", (4, 3), ("*/ w 1 2",), False),
        ("bentConnector4", (5, 5), ("val 25000", "val 75000"), True),
        ("bentConnector5", (5, 4), ("val 25000", "val 25000", "val 75000"), True),
        ("curvedConnector3", (4, 4), (), False),
    ]
    variants = [(preset, center, guides, hit, "") for preset, center, guides, hit in cases]
    for mode in ("turn", "reverse", "nested", "free", "hidden", "noFill", "empty", "half", "outgroup"):
        variants.append(("bentConnector2", (2, 4), (), mode in ("turn", "reverse", "nested"), mode))
    for preset, center, guides, hit, mode in variants:
        page = deck.slides.add_slide(deck.slide_layouts[6])
        src, dst = node(page, 1, 1.75, "起"), node(page, 6, 5.75, "止")
        mark = node(page, center[0]-.25, center[1]-.25, "注", .5)
        line = connect(page, src, 3, dst, 1, preset)
        geom = line.element.find(".//{*}prstGeom")
        if guides:
            av = geom.find(A+"avLst")
            if av is None:
                av = ET.SubElement(geom, A+"avLst")
            for i, formula in enumerate(guides, 1):
                ET.SubElement(av, A+"gd", name=f"adj{i}", fmla=formula)
        if mode:
            xf = line.element.find(".//{*}xfrm")
            reverse = mode == "reverse"
            xf.set("rot", "16200000" if reverse else "5400000")
            xf.set("flipH" if reverse else "flipV", "1")
            if mode == "nested":
                page.shapes.add_group_shape(list(page.shapes))
            if mode == "outgroup":
                page.shapes.add_group_shape([mark])
            if mode in ("free", "half"):
                end = line.element.find(".//{*}endCxn")
                end.getparent().remove(end)
                if mode == "free":
                    start = line.element.find(".//{*}stCxn")
                    start.getparent().remove(start)
            if mode == "noFill":
                line.line.fill.background()
            if mode == "hidden":
                line.element.find(".//{*}cNvPr").set("hidden", "1")
            if mode == "empty":
                mark.text = ""
        expected.append([[CROSS, line.shape_id, mark.shape_id]] if hit else [])
    path = tmp/"geometry.pptx"
    deck.save(path)
    report = cli("deck", path, "--check", fails=True)
    pages = [json.loads(line) for line in report.splitlines()[1:]]
    assert len(pages) == len(expected)
    for i, (page, want) in enumerate(zip(pages, expected), 1):
        assert page["review"] == want, (i, want, page["review"])


def off_page(tmp):
    # A bend can leave the page while both connection sites are inside.
    deck, expected = Presentation(), []
    for value, mode, outside in [
        (-75000, "", True), (210000, "", True), (-50000, "", False),
        (-75000, "turn", True), (-75000, "free", True), (-75000, "hidden", False),
        (-75000, "noFill", False), (-75000, "endpoint", True),
    ]:
        page = deck.slides.add_slide(deck.slide_layouts[6])
        a, b = node(page, 1, 1.75, "甲"), node(page, 6, 5.75, "乙")
        line = connect(page, a, 3, b, 1, "bentConnector3")
        geom = line.element.find(".//{*}prstGeom")
        guides = ET.SubElement(geom, A+"avLst") if geom.find(A+"avLst") is None else geom.find(A+"avLst")
        ET.SubElement(guides, A+"gd", name="adj1", fmla=f"val {value}")
        if mode == "turn":
            line.rotation = 90
        elif mode == "free":
            for tip in ("stCxn", "endCxn"):
                tag = line.element.find(".//"+A+tip)
                tag.getparent().remove(tag)
        elif mode == "hidden":
            line.element.find(".//{*}cNvPr").set("hidden", "1")
        elif mode == "noFill":
            line.line.fill.background()
        elif mode == "endpoint":
            line.begin_x = Inches(-1)
        expected.append([["outside", line.shape_id]] if outside else [])
    path = tmp/"bends.pptx"
    deck.save(path)
    result = cli("deck", path, "--check", fails=True)
    reviews = [json.loads(line)["review"] for line in result.splitlines()[1:]]
    assert reviews == expected, reviews
    assert json.loads(cli("deck", path, "--slide", 4, "--check", fails=True).splitlines()[1])["review"] == expected[3]


def adjustments(tmp):
    deck = Presentation()
    cases = [
        ("rightArrow", (), True),
        ("rightArrow", ("adj1", "adj2"), True),
        ("rightArrow", ("adj",), False),
        ("rightArrow", ("adj1",), False),
        ("rightArrow", ("adj2", "adj1"), False),
        ("rightArrow", ("adj1", "adj1"), False),
        ("rightArrow", ("adj1", "adj2", "adj3"), False),
        ("roundRect", ("adj1",), False),
        ("roundRect", ("adj",), True),
        ("foldedCorner", ("adj",), True),
        ("upDownArrow", ("adj1", "adj2"), True),
        ("star5", ("adj",), False),
        ("star5", ("adj", "hf", "vf"), True),
        ("bentConnector4", ("adj1",), False),
        ("bentConnector4", ("adj1", "adj2"), True),
    ]
    for preset, names, _ in cases:
        page = deck.slides.add_slide(deck.slide_layouts[6])
        if "Connector" in preset:
            shape = page.shapes.add_connector(MSO_CONNECTOR.ELBOW, *map(Inches, (1, 1, 6, 3)))
        else:
            shape = page.shapes.add_shape(MSO_SHAPE.RECTANGLE, *map(Inches, (1, 1, 5, 3)))
        geom = shape.element.find(".//"+A+"prstGeom")
        geom.set("prst", preset)
        guides = geom.find(A+"avLst")
        for name in names:
            ET.SubElement(guides, A+"gd", name=name, fmla="val 15000")
    path = tmp/"adjustments.pptx"
    deck.save(path)
    result = json.loads(cli("validate_pptx", path, "--final", fails=True))
    expected = {f"ppt/slides/slide{n}.xml" for n, (_, _, valid) in enumerate(cases, 1) if not valid}
    assert {p for p, msg, *_ in result["issues"] if msg == "incompatible shape adjustments"} == expected
    assert "incompatible shape adjustments" in cli("deck", path, "--slide", 4, "--check", fails=True)
    cli("deck", path, "--slide", 2, "--check")


def custom_connectors(tmp, schema):
    """PowerPoint accepts this path on a freeform but refuses it on a connector."""
    deck = Presentation()
    good, bad = [deck.slides.add_slide(deck.slide_layouts[6]) for _ in range(2)]
    path = tmp/"custom.pptx"

    def custom(shape):
        geom = shape.element.find(".//"+A+"prstGeom")
        geom.getparent().replace(geom, ET.fromstring(f"""
            <a:custGeom xmlns:a="{A[1:-1]}"><a:pathLst><a:path w="300" h="200" fill="none">
              <a:moveTo><a:pt x="0" y="0"/></a:moveTo>
              <a:lnTo><a:pt x="300" y="200"/></a:lnTo>
            </a:path></a:pathLst></a:custGeom>"""))

    custom(node(good, 2, 2, "", 3, 2))
    a, b = node(bad, 1, 1.75, "甲"), node(bad, 5, 3.75, "乙")
    bound = connect(bad, a, 3, b, 1, "bentConnector3")
    bad.shapes.add_group_shape([a, b, bound])
    free = bad.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, *map(Inches, (2, 2, 5, 4)))
    deck.save(path)
    cli("validate_pptx", path, "--final", *schema)

    custom(bound)
    custom(free)
    deck.save(path)
    reason = "incompatible connector geometry"
    flags = [[reason, line.shape_id, "custGeom"] for line in (bound, free)]
    expected = [["ppt/slides/slide2.xml", *flag] for flag in flags]
    result = json.loads(cli("validate_pptx", path, "--final", *schema, fails=True))
    assert result["issues"] == expected, result
    full = cli("deck", path, "--check", fails=True).splitlines()
    assert json.loads(full[0])["structural"] == expected
    cli("deck", path, "--slide", 1, "--check")
    one = cli("deck", path, "--slide", 2, "--check", fails=True).splitlines()
    assert json.loads(one[1])["review"] == flags

    added = []
    for part in (good.slide_layout, deck.slide_master, good.notes_slide):
        line = deepcopy(free.element)
        line.find(".//{*}cNvPr").set("id", "98")
        part.shapes._spTree.append(line)
        added.append([str(part.part.partname).lstrip("/"), reason, 98, "custGeom"])
    changed = tmp/"custom-parts.pptx"
    deck.save(changed)
    result = json.loads(cli("validate_pptx", changed, "--original", path, *schema, fails=True))
    assert result["inherited"] == expected and sorted(result["issues"]) == sorted(added), result


def ordering(tmp, schema):
    deck = Presentation()
    page = deck.slides.add_slide(deck.slide_layouts[6])
    line = connect(page, node(page, 1, 1, "甲"), 3, node(page, 5, 1, "乙"), 1, "line")
    props = line.element.find(".//{*}ln")
    corner = ET.SubElement(props, A+"round")
    path = tmp/"order.pptx"

    def failure(a, b):
        deck.save(path)
        expected = [ORDER, line.shape_id, a, b]
        message = cli("validate", path, "--final", fails=True)
        assert json.loads(message)["issues"] == [["ppt/slides/slide1.xml", *expected]]
        page = cli("deck", path, "--slide", 1, "--check", fails=True)
        assert json.loads(page.splitlines()[1])["review"] == [expected]
        if schema:
            report = cli("validate", path, "--final", *schema, fails=True)
            assert any(t[1] == "schema" for t in json.loads(report)["issues"])

    failure("tailEnd", "round")
    props.find(A+"tailEnd").addprevious(corner)
    deck.save(path)
    cli("validate", path, "--final", *schema)
    corner.addnext(ET.Element(A+"bevel"))
    failure("round", "bevel")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        schema = ["--schemas", os.environ["OFFICE_SCHEMAS"]] if os.getenv("OFFICE_SCHEMAS") else []
        move(tmp, schema)
        guarded_moves(tmp, schema)
        geometry(tmp)
        off_page(tmp)
        adjustments(tmp)
        custom_connectors(tmp, schema)
        ordering(tmp, schema)
