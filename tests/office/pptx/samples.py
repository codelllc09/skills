"""Original editing and inspection fixtures. No answer key or downloaded material."""
from copy import deepcopy
from io import BytesIO
from uuid import UUID

from lxml import etree as ET
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import PROG_ID
from pptx.opc.constants import CONTENT_TYPE as CT, RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from fixture import defense

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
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


def equations(path):
    """Three editable fractions, including a hidden slide, and one text control."""
    math = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
    a14 = "{http://schemas.microsoft.com/office/drawing/2010/main}"
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(40/3), Inches(7.5)

    def term(parent, text):
        run = ET.SubElement(parent, math+"r")
        ET.SubElement(run, qn("a:rPr"), sz="4000", lang="en-US")
        ET.SubElement(run, math+"t").text = text

    for i, text in enumerate(("(x₁ + x₂) / n = 12", "x / n", "Control", "E(C,1) / h = 200 MHz"), 1):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        box = slide.shapes.add_textbox(*map(Inches, [1.1, 2, 11, 3]))
        box.text = text
        para = box.text_frame.paragraphs[0]
        para.font.name, para.font.size = "Cambria Math", Pt(40)
        if i == 3:
            continue
        if i == 2:
            slide.element.set("show", "0")
        group = ET.Element(MC+"AlternateContent", nsmap={"mc": MC[1:-1], "a14": a14[1:-1]})
        box.element.addprevious(group)
        ET.SubElement(group, MC+"Choice", Requires="a14").append(box.element)
        ET.SubElement(group, MC+"Fallback").append(deepcopy(box.element))
        para.clear()
        obj = ET.SubElement(para._p, a14+"m", nsmap={"m": math[1:-1], "a14": a14[1:-1]})
        expr = ET.SubElement(obj, math+"oMath")
        fraction = ET.SubElement(expr, math+"f")
        num = ET.SubElement(fraction, math+"num")
        if i == 2:
            term(num, "x")
        else:
            for index in (("1", "2") if i == 1 else ("C,1",)):
                if index == "2":
                    term(num, "+")
                sub = ET.SubElement(num, math+"sSub")
                term(ET.SubElement(sub, math+"e"), "x" if i == 1 else "E")
                term(ET.SubElement(sub, math+"sub"), index)
        term(ET.SubElement(fraction, math+"den"), "h" if i == 4 else "n")
        if i != 2:
            term(expr, "=12" if i == 1 else "=200 MHz")
    deck.save(path)


def objects(folder, *, drawing=False):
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
    if drawing:
        # Office references the fallback drawing from the slide's relationship list.
        dsp = "http://schemas.microsoft.com/office/drawing/2008/diagram"
        fallback = ET.Element("{"+dsp+"}drawing")
        ET.SubElement(fallback, qn("a:t")).text = "报名"
        part = Part(PackURI("/ppt/diagrams/drawing7.xml"), "application/vnd.ms-office.drawingml.diagramDrawing+xml",
                    deck.part.package, ET.tostring(fallback))
        rid = page.part.relate_to(part, "http://schemas.microsoft.com/office/2007/relationships/diagramDrawing")
        ext = ET.SubElement(ET.SubElement(model, DGM+"extLst"), qn("a:ext"), uri=dsp)
        ET.SubElement(ext, "{"+dsp+"}dataModelExt", relId=rid)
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


def appendix_master(deck, slide):
    """Use a second master containing just a blank layout and a separate theme."""
    master = deck.slide_master.part
    layout = deck.slide_layouts[6].part
    theme = master.part_related_by(RT.THEME)

    def copy(part, dest):
        return type(part).load(PackURI("/ppt/"+dest), part.content_type, part.package, part.blob)

    second = copy(master, "slideMasters/slideMaster2.xml")
    blank = copy(layout, "slideLayouts/slideLayout12.xml")
    second._element.find(P+"cSld").set("name", "附录")
    blank._element.find(P+"cSld").set("name", "附录空白页")
    second.relate_to(copy(theme, "theme/theme3.xml"), RT.THEME)
    blank.relate_to(second, RT.SLIDE_MASTER)
    refs = second._element.sldLayoutIdLst
    refs.clear()
    ET.SubElement(refs, P+"sldLayoutId", id="2147483661").set(qn("r:id"), second.relate_to(blank, RT.SLIDE_LAYOUT))
    ref = ET.SubElement(deck._element.sldMasterIdLst, P+"sldMasterId", id="2147483660")
    ref.set(qn("r:id"), deck.part.relate_to(second, RT.SLIDE_MASTER))
    slide.part.drop_rel(next(r.rId for r in slide.part.rels.values() if r.reltype == RT.SLIDE_LAYOUT))
    slide.part.relate_to(blank, RT.SLIDE_LAYOUT)


def fade(slide, target):
    """On click, fade in the text box. The slide also advances after six seconds."""
    xml = f"""<p:timing xmlns:p="{P[1:-1]}">
    <p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot">
      <p:childTnLst><p:seq concurrent="1" nextAc="seek">
        <p:cTn id="2" dur="indefinite" nodeType="mainSeq">
          <p:childTnLst><p:par><p:cTn id="3" fill="hold">
            <p:stCondLst><p:cond delay="indefinite"/></p:stCondLst>
            <p:childTnLst><p:par><p:cTn id="4" fill="hold">
              <p:stCondLst><p:cond delay="0"/></p:stCondLst>
              <p:childTnLst><p:par><p:cTn id="5" presetID="10" presetClass="entr" presetSubtype="0" fill="hold" grpId="0" nodeType="clickEffect">
                <p:stCondLst><p:cond delay="0"/></p:stCondLst>
                <p:childTnLst>
                  <p:set><p:cBhvr><p:cTn id="6" dur="1" fill="hold">
                    <p:stCondLst><p:cond delay="0"/></p:stCondLst></p:cTn>
                    <p:tgtEl><p:spTgt spid="{target}"/></p:tgtEl>
                    <p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst>
                  </p:cBhvr><p:to><p:strVal val="visible"/></p:to></p:set>
                  <p:animEffect transition="in" filter="fade"><p:cBhvr>
                    <p:cTn id="7" dur="500"/><p:tgtEl><p:spTgt spid="{target}"/></p:tgtEl>
                  </p:cBhvr></p:animEffect>
                </p:childTnLst>
              </p:cTn></p:par></p:childTnLst>
            </p:cTn></p:par></p:childTnLst>
          </p:cTn></p:par></p:childTnLst>
        </p:cTn>
        <p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>
        <p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst>
      </p:seq></p:childTnLst>
    </p:cTn></p:par></p:tnLst>
    <p:bldLst><p:bldP spid="{target}" grpId="0"/></p:bldLst></p:timing>"""
    advance = ET.SubElement(slide.element, P+"transition", spd="med", advTm="6000")
    ET.SubElement(advance, P+"fade")
    slide.element.append(ET.fromstring(xml))


def navigation(path):
    deck = Presentation()
    pages = [deck.slides.add_slide(deck.slide_layouts[6]) for _ in range(3)]
    for i, (slide, heading, body, link) in enumerate(zip(pages,
            ("配送时间", "四月比三月快了 7.2 小时", "统计口径"),
            ("三月至四月", "平均配送时间从 2.8 天降至 2.5 天。", "按签收月份汇总，使用模拟数据。"),
            ("查看结果", "查看统计口径", "返回首页"), strict=True)):
        for j, (line, size, y) in enumerate(((heading, 33, 1), (body, 21, 2.4), (link, 16, 5.5))):
            box = slide.shapes.add_textbox(Inches(.75), Inches(y), Inches(8.5), Inches(.85))
            run = box.text_frame.paragraphs[0].add_run()
            run.text = line
            run.font.name = "Microsoft YaHei"
            run.font.size = Pt(size)
            run.font.bold = j == 0
            run.font.underline = j == 2
            run.font.color.rgb = RGBColor.from_string("171717" if not j else "585858")
            if j == 2:
                box.click_action.target_slide = pages[(i+1) % 3]
        slide.notes_slide.notes_text_frame.text = heading
    fade(pages[1], pages[1].shapes[1].shape_id)
    appendix_master(deck, pages[2])
    deck.save(path)
