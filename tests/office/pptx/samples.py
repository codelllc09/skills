"""Original editing and inspection fixtures. No answer key or downloaded material."""
from copy import deepcopy
from io import BytesIO
from uuid import UUID

from lxml import etree as ET
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import PROG_ID
from pptx.opc.constants import CONTENT_TYPE as CT, RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml.ns import qn
from pptx.util import Inches

from fixture import defense

P14 = "{http://schemas.microsoft.com/office/powerpoint/2010/main}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
DGM = "{http://schemas.openxmlformats.org/drawingml/2006/diagram}"


def structured(path):
    deck = Presentation()
    layout = deck.slide_layouts[1]
    for ph in layout.placeholders:
        if ph.placeholder_format.idx in (0, 1):
            node = ph.element.find(".//{*}ph")
            node.set("idx", "100" if ph.placeholder_format.idx == 0 else "0")
    page = deck.slides.add_slide(layout)
    page.placeholders[100].text = "秋季报告"
    page.placeholders[0].text = "正文保留"
    page.notes_slide.notes_text_frame.text = "报告顺序不变"

    page = deck.slides.add_slide(deck.slide_layouts[6])
    box = page.shapes.add_textbox(*map(Inches, [1, .5, 8, 1]))
    para = box.text_frame.paragraphs[0]
    for piece in ("本期为第", "三", "季度，详见", "附录"):
        run = para.add_run()
        run.text = piece
    run.hyperlink.address = "https://example.org/appendix"
    table = page.shapes.add_table(2, 2, *map(Inches, [1, 2, 7, 1])).table
    table.cell(0, 0).merge(table.cell(0, 1))
    table.cell(0, 0).text = "报名人数"
    table.cell(1, 0).text = table.cell(1, 1).text = "35"
    group = page.shapes.add_group_shape()
    item = group.shapes.add_textbox(*map(Inches, [1, 4, 7, 1]))
    for i, piece in enumerate(("申请", "截止", "日不变")):
        run = item.text_frame.paragraphs[0].add_run()
        run.text = piece
        run.font.bold = i == 1
    page.notes_slide.notes_text_frame.text = "请先说明样本。\n再展示结果。"
    page.notes_slide.notes_text_frame.paragraphs[1].level = 1
    deck.save(path)


def sections(folder):
    defense(folder/"source.pptx")
    deck = Presentation(folder/"source.pptx")
    rows = deck._element.find(qn("p:sldIdLst"))
    rows[-1].set("id", "2147483647")
    deck.slides[2].element.set("show", "0")
    deck.save(folder/"limit.pptx")
    ext = deck._element.find(qn("p:extLst"))
    if ext is None:
        ext = ET.SubElement(deck._element, qn("p:extLst"))
    entry = ET.SubElement(ext, qn("p:ext"), uri="{521415D9-36F7-43E2-AB2F-B90AF26B5E84}")
    listing = ET.SubElement(entry, P14+"sectionLst", nsmap={"p14": P14[1:-1]})
    for i, (name, pages) in enumerate([("引言", rows[:1]), ("研究", rows[1:])], 1):
        section = ET.SubElement(listing, P14+"section", name=name, id="{"+str(UUID(int=i))+"}")
        ids = ET.SubElement(section, P14+"sldIdLst")
        for page in pages:
            ET.SubElement(ids, P14+"sldId", id=page.get("id"))
    deck.save(folder/"sections.pptx")
    ids[-1].set("id", "777")
    deck.save(folder/"stale.pptx")


def pictures(folder):
    image = BytesIO()
    Image.new("RGB", (160, 120), "#0a7996").save(image, format="PNG")
    deck = Presentation()
    page = deck.slides.add_slide(deck.slide_layouts[8])
    page.placeholders[1].insert_picture(image)
    deck.save(folder/"inherited.pptx")
    body = deck.slide_master.placeholders[1]
    geom = body.element.find(".//{*}prstGeom")
    geom.getparent().remove(geom)
    deck.save(folder/"missing.pptx")


def objects(folder):
    deck = Presentation()
    page = deck.slides.add_slide(deck.slide_layouts[6])
    box = page.shapes.add_textbox(*map(Inches, [1, 1, 7, 1]))
    box.text = "总量"
    group = ET.Element(MC+"AlternateContent", nsmap={
        "mc": MC[1:-1], "a14": "http://schemas.microsoft.com/office/drawing/2010/main"})
    box.element.addprevious(group)
    ET.SubElement(group, MC+"Choice", Requires="a14").append(box.element)
    fallback = ET.SubElement(group, MC+"Fallback")
    fallback.append(deepcopy(box.element))
    fallback.find(".//{*}t").text = "备用图"
    math = ET.SubElement(box.element.find(".//{*}p"), "{"+group.nsmap["a14"]+"}m")
    m = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
    formula = ET.SubElement(math, m+"oMath", nsmap={"m": m[1:-1]})
    ET.SubElement(ET.SubElement(formula, m+"r"), m+"t").text = "x+y"

    page = deck.slides.add_slide(deck.slide_layouts[6])
    frame = page.shapes.add_table(1, 1, *map(Inches, [1, 1, 7, 1])).element
    data = frame.find(".//{*}graphicData")
    data.clear()
    data.set("uri", DGM[1:-1])
    ids = ET.SubElement(data, DGM+"relIds")
    model = ET.Element(DGM+"dataModel")
    points = ET.SubElement(model, DGM+"ptLst")
    for i, text in enumerate(["报名", "复核", "录取"], 1):
        point = ET.SubElement(points, DGM+"pt", modelId=str(i))
        body = ET.SubElement(point, DGM+"t")
        ET.SubElement(body, qn("a:bodyPr"))
        run = ET.SubElement(ET.SubElement(body, qn("a:p")), qn("a:r"))
        ET.SubElement(run, qn("a:t")).text = text
    layout = ET.Element(DGM+"layoutDef")
    ET.SubElement(layout, DGM+"layoutNode")
    style = ET.Element(DGM+"styleDef")
    ET.SubElement(style, DGM+"styleLbl", name="node")
    for key, node, mime, kind in [
        ("dm", model, CT.DML_DIAGRAM_DATA, RT.DIAGRAM_DATA),
        ("lo", layout, CT.DML_DIAGRAM_LAYOUT, RT.DIAGRAM_LAYOUT),
        ("qs", style, CT.DML_DIAGRAM_STYLE, RT.DIAGRAM_QUICK_STYLE),
        ("cs", ET.Element(DGM+"colorsDef"), CT.DML_DIAGRAM_COLORS, RT.DIAGRAM_COLORS),
    ]:
        part = Part(PackURI(f"/ppt/diagrams/{key}7.xml"), mime, deck.part.package, ET.tostring(node))
        ids.set(qn("r:"+key), page.part.relate_to(part, kind))

    page = deck.slides.add_slide(deck.slide_layouts[6])
    page.shapes.add_ole_object(str(folder/"source.pptx"), PROG_ID.PPTX, Inches(1), Inches(1))
    deck.save(folder/"objects.pptx")
