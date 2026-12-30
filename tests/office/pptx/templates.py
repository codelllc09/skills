"""Template discovery, content-free style references and inherited native objects."""
import json
import os
from io import BytesIO
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.opc.constants import CONTENT_TYPE as CT, RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from edit import SCRIPTS, cli
from samples import P, P14, appendix_master, sections, structured

sys.path.insert(0, str(SCRIPTS))
from compose import append_slide


def inspect(path, *args):
    data, = cli("deck", path, "--template", *args)
    return data


def layers(path, number):
    master, = inspect(path, "--slide", number)["masters"]
    layout, = master["layouts"]
    return master, layout


def fixed(page, owner, text, sid, *, group=False):
    shapes = page.shapes
    if group:
        group_shape = shapes.add_group_shape()
        shapes = group_shape.shapes
    shape = shapes.add_textbox(*map(Inches, (1, 6.5, 6, .5)))
    shape.text = text
    el = group_shape.element if group else shape.element
    for i, meta in enumerate(el.iter(P+"cNvPr"), sid):
        meta.set("id", str(i))
    owner.element.find(".//"+P+"spTree").append(el)
    return shape


def bindings(tmp, schema):
    source, reordered = tmp/"report.pptx", tmp/"selected.pptx"
    d = Presentation()
    a, b = [d.slides.add_slide(d.slide_layouts[6]) for _ in range(2)]
    appendix_master(d, b)
    for page, stamp in ((a, "内部审阅"), (b, "对外发布")):
        layout = page.slide_layout
        layout.name = "年度报告"
        layout.slide_master.name = "同名母版"
        fixed(page, layout, stamp, 50, group=True)
    d.save(source)
    before = source.read_bytes()
    for n in (1, 2):
        _, page = cli("deck", source, "--slide", n)
        assert page["layout"] == "年度报告" and page["objects"] == []
    result, = cli("compose", source, reordered, "--slides", "2,1,2")
    assert "review_unused_layouts" not in result
    for path, expected in [(source, [[1], [2]]), (reordered, [[2], [1, 3]])]:
        cli("validate", path, "--final", *schema)
        info = inspect(path)
        masters = info["masters"]
        rows = [l for m in masters for l in m["layouts"] if l["name"] == "年度报告"]
        assert len({m["part"] for m in masters}) == len({r["part"] for r in rows}) == 2
        assert {r["fixed"][0]["text"]: r["slides"] for r in rows} == dict(zip(("内部审阅", "对外发布"), expected))
        for r in rows:
            for n in r["slides"]:
                _, current = layers(path, n)
                assert current["part"] == r["part"] and current["fixed"] == r["fixed"]
    release = tmp/"release.pptx"
    result, = cli("compose", source, release, "--slides", "2,2")
    hidden, = result["review_unused_layouts"]
    retained = inspect(release, "--layout", hidden)["masters"][0]["layouts"][0]
    assert not retained["slides"] and retained["fixed"][0]["text"] == "内部审阅"
    assert layers(release, 1)[1]["fixed"][0]["text"] == "对外发布"
    single, = cli("compose", release, tmp/"one.pptx", "--slides", 1)
    assert "review_unused_layouts" not in single
    assert source.read_bytes() == before


def inheritance(tmp, schema):
    source, saved = tmp/"layers.pptx", tmp/"changed.pptx"
    d = Presentation()
    first, second = d.slide_layouts[6], d.slide_layouts[5]
    pages = [d.slides.add_slide(layout) for layout in (first, first, second, second)]
    second.element.set("showMasterSp", "0")
    pages[1].element.set("showMasterSp", "0")
    pages[3].element.set("showMasterSp", "false")
    banner = fixed(pages[0], d.slide_master, "研究中心", 71)
    for layout in (first, second):
        fixed(pages[0], layout, "页尾", 72)
        hidden = fixed(pages[0], layout, "不应出现", 73)
        hidden.element.find(".//"+P+"cNvPr").set("hidden", "1")
    d.save(source)
    cli("validate", source, "--final", *schema)
    assert inspect(source)["hide_background_graphics"] == [2, 4]
    for i, expected in enumerate([["研究中心", "页尾"], [], ["页尾"], []], 1):
        result = layers(source, i)
        assert [item["text"] for layer in result for item in layer.get("fixed", [])] == expected
    banner.element.find(".//"+P+"cNvPr").set("id", "97")
    d.save(saved)
    cli("roundtrip", source, saved)
    banner.text = "其他中心"
    d.save(saved)
    report = cli("roundtrip", source, saved, fails=True)
    assert json.loads(report)["changes"] == [[1, "inherited"]] and "中心" not in report


def placeholders(tmp):
    path = tmp/"slots.pptx"
    structured(path)
    _, layout = layers(path, 1)
    slots = {r["idx"]: r for r in layout["slots"]}
    assert slots[100]["type"] == "title" and len(slots[100]["xywh"]) == 4
    assert slots[0]["slide_ids"] != slots[100]["slide_ids"]
    d = Presentation(path)
    page = d.slides[0]
    title = page.placeholders[100]
    title.element.find(".//"+P+"ph").set("idx", "4294967295")
    d.save(path)
    _, layout = layers(path, 1)
    assert layout["slide_only"] == [dict(id=title.shape_id, idx=4294967295, type="title")]
    assert not next(s for s in layout["slots"] if s["idx"] == 100)["slide_ids"]
    title.element.find(".//"+P+"ph").set("idx", "0")
    d.save(path)
    _, layout = layers(path, 1)
    assert next(s for s in layout["slots"] if s["idx"] == 0)["ambiguous"]


def pictures(tmp, schema):
    """An SVG-only logo and a native background, not pictures on the slide."""
    source, saved = tmp/"pictures.pptx", tmp/"other.pptx"
    d = Presentation()
    layout = d.slide_layouts[6]
    a, b = [d.slides.add_slide(layout) for _ in range(2)]
    b.background.fill.solid()
    b.background.fill.fore_color.rgb = RGBColor.from_string("EEEEEE")
    data = BytesIO()
    Image.new("RGB", (4, 4), "#125832").save(data, format="PNG")
    pic = a.shapes.add_picture(data, 0, 0, Inches(.5), Inches(.5))
    blip = pic.element.find(".//"+qn("a:blip"))
    old = blip.attrib.pop(qn("r:embed"))
    image = a.part.related_part(old)
    a.part.drop_rel(old)
    common = layout.element.find(P+"cSld")
    bg = ET.Element(P+"bg")
    common.insert(0, bg)
    fill = ET.SubElement(ET.SubElement(bg, P+"bgPr"), qn("a:blipFill"))
    ET.SubElement(fill, qn("a:blip")).set(qn("r:embed"), layout.part.relate_to(image, RT.IMAGE))
    ET.SubElement(ET.SubElement(fill, qn("a:stretch")), qn("a:fillRect"))
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"><rect width="8" height="8" fill="#660000"/></svg>'
    mark = Part(PackURI("/ppt/media/logo.svg"), "image/svg+xml", d.part.package, svg)
    ext = ET.SubElement(ET.SubElement(blip, qn("a:extLst")), qn("a:ext"),
                        uri="{96DAC541-7B7A-43D3-8B79-37D633B846F1}")
    node = ET.SubElement(ext, "{http://schemas.microsoft.com/office/drawing/2016/SVG/main}svgBlip")
    node.set(qn("r:embed"), layout.part.relate_to(mark, RT.IMAGE))
    pic.element.find(".//"+P+"cNvPr").set("id", "81")
    common.find(P+"spTree").append(pic.element)
    d.save(source)
    cli("validate", source, "--final", *schema)
    summary = inspect(source)
    assert summary["background_images"] == [dict(slides=[1], image="ppt/media/image1.png", layer="layout")]
    assert layers(source, 1)[1]["fixed"] == [dict(id=81, image="ppt/media/logo.svg")]
    mark.blob = svg.replace(b"#660000", b"#774400")
    d.save(saved)
    assert json.loads(cli("roundtrip", source, saved, fails=True))["changes"] == [
        [1, "inherited"], [2, "inherited"]]
    mark.blob = svg
    common.remove(bg)
    d.save(saved)
    assert json.loads(cli("roundtrip", source, saved, fails=True))["changes"] == [[1, "inherited"]]


def linked(tmp, schema):
    source, saved = tmp/"linked.pptx", tmp/"copy.pptx"
    d = Presentation()
    layout = d.slide_layouts[6]
    layout.background.fill.solid()
    layout.background.fill.fore_color.rgb = RGBColor.from_string("224733")
    a, b, c = [d.slides.add_slide(layout) for _ in range(3)]
    b.background.fill.solid()
    b.background.fill.fore_color.rgb = RGBColor.from_string("303233")
    c.element.set("showMasterSp", "0")
    foot = fixed(a, layout, "固定标识", 58)
    fill = foot.element.find(P+"spPr/"+qn("a:noFill"))
    fill.tag = qn("a:blipFill")
    rel = layout.part.relate_to("https://example.invalid/logo.png", RT.IMAGE, is_external=True)
    ET.SubElement(fill, qn("a:blip")).set(qn("r:link"), rel)
    d.save(source)
    d.save(saved)
    cli("validate", source, "--final", *schema)
    result, = cli("deck", source, "--style")
    assert result["direct"]["background_rgb"] == {"224733": 1, "303233": 1}
    single, = cli("deck", source, "--style", "--slide", 2)
    assert single["direct"]["background_rgb"] == {"303233": 1}
    assert layers(source, 1)[1]["fixed"] == [dict(id=58, text="固定标识", image="linked or missing")]
    report = cli("roundtrip", source, saved, fails=True)
    assert "example.invalid" not in report and "固定标识" not in report
    assert json.loads(report)["review"] == [[n, "missing or linked inherited image"] for n in (1, 2)]


def reference(tmp):
    source = tmp/"reference.pptx"
    d = Presentation()
    layout = d.slide_layouts[6]
    for index, color in enumerate(["333333", "AC0033"]):
        page = d.slides.add_slide(layout)
        box = page.shapes.add_textbox(*map(Inches, [1, 3, 8, 1]))
        box.name = "旧稿对象名"
        box.fill.solid()
        box.fill.fore_color.rgb = RGBColor.from_string("E1E1E1")
        box.text = "旧稿销售额 987654 元"
        run = box.text_frame.paragraphs[0].runs[0]
        run.font.name, run.font.size = "Arial", Pt(24)
        run.font.color.rgb = RGBColor.from_string(color)
        page.notes_slide.notes_text_frame.text = "旧稿演讲人"
        if index:
            page.element.set("show", "0")
    layout.name = "旧稿版式名"
    foot = fixed(page, layout, "旧稿页尾", 52)
    d.save(source)
    info, = cli("deck", source, "--style")
    rendered = json.dumps(info, ensure_ascii=False)
    assert "旧稿" not in rendered and "987654" not in rendered
    assert info["themes"][0]["major"]["latin"] and info["themes"][0]["colors"]["accent1"]
    assert info["direct"]["text_rgb"] == {"333333": 1}
    assert info["direct"]["fill_rgb"] == {"E1E1E1": 1} and info["direct"]["fonts"]["Arial"] == 1
    hidden, = cli("deck", source, "--style", "--slide", 2)
    assert hidden["direct"]["text_rgb"] == {"AC0033": 1}
    foot.text = "新页尾"
    d.slides[0].shapes[0].text_frame.paragraphs[0].runs[0].text = "换掉整段"
    d.save(source)
    assert cli("deck", source, "--style") == [info]
    preview = tmp/"images"
    for args in (["--style", "--preview", preview], ["--style", "--template"], ["--template", "--check"]):
        r = subprocess.run([sys.executable, SCRIPTS/"deck.py", source, *args], capture_output=True, timeout=15)
        assert r.returncode == 2 and not r.stdout and not preview.exists()


def empty_template(tmp, schema):
    empty = Presentation()
    layout = empty.slide_layouts[1]
    layout.placeholders[0].element.find(".//"+P+"ph").set("idx", "100")
    default = empty.slide_master.element.find(".//"+P+"titleStyle/"+qn("a:lvl1pPr")+"/"+qn("a:defRPr"))
    default.set("sz", "4300")
    default.find(qn("a:latin")).set("typeface", "CampusFont")
    theme = empty.slide_master.part.part_related_by(RT.THEME)
    root = ET.fromstring(theme.blob)
    fills = root.find(".//"+qn("a:bgFillStyleLst"))
    data = BytesIO()
    Image.new("RGB", (4, 4), "#245530").save(data, format="PNG")
    photo = Part(PackURI("/ppt/media/background.png"), "image/png", empty.part.package, data.getvalue())
    fill = ET.Element(qn("a:blipFill"))
    ET.SubElement(fill, qn("a:blip")).set(qn("r:embed"), theme.relate_to(photo, RT.IMAGE))
    ET.SubElement(ET.SubElement(fill, qn("a:stretch")), qn("a:fillRect"))
    fills.replace(fills[0], fill)
    theme.blob = ET.tostring(root)
    path = tmp/"empty.potx"
    data = BytesIO()
    empty.save(data)
    with ZipFile(data) as original, ZipFile(path, "x") as out:
        for name in original.namelist():
            content = original.read(name)
            if name == "[Content_Types].xml":
                content = content.replace(CT.PML_PRESENTATION_MAIN.encode(), CT.PML_TEMPLATE_MAIN.encode())
            out.writestr(name, content)
    before = path.read_bytes()
    result = inspect(path)
    assert result["slides"] == 0 and len(result["masters"][0]["layouts"]) == len(empty.slide_layouts)
    assert all(not r["slides"] for r in result["masters"][0]["layouts"])
    palette, = cli("deck", path, "--style")
    assert palette["themes"] and not palette["direct"]
    title = palette["themes"][0]["defaults"]["title"]
    assert title["size_pt"] == 43 and title["latin"] == "CampusFont"
    part = result["masters"][0]["layouts"][1]["part"]
    detail = inspect(path, "--layout", part)
    current, = detail["masters"][0]["layouts"]
    slot, = [s for s in current["slots"] if s["type"] == "title"]
    assert slot["idx"] == 100 and len(slot["xywh"]) == 4 and not slot["slide_ids"]
    assert detail["background_images"] == [dict(layer="master", image="ppt/media/background.png", slides=[])]
    assert "unique layout" in cli("deck", path, "--template", "--layout", "unknown", fails=True)
    base, draft, changed = tmp/"base.pptx", tmp/"draft.pptx", tmp/"other.pptx"
    cli("package_io", path, base)
    deck = Presentation(base)
    page = append_slide(deck, part)
    page.placeholders[slot["idx"]].text = "研究计划"
    deck.save(draft)
    cli("validate", draft, "--final", *schema)
    assert inspect(draft)["background_images"][0]["slides"] == [1]
    assert Presentation(draft).slides[0].placeholders[100].text == "研究计划"
    assert path.read_bytes() == before
    new_data = BytesIO()
    Image.new("RGB", (4, 4), "#314530").save(new_data, format="PNG")
    deck.slide_master.part.part_related_by(RT.THEME).part_related_by(RT.IMAGE).blob = new_data.getvalue()
    deck.save(changed)
    assert json.loads(cli("roundtrip", draft, changed, fails=True))["changes"] == [[1, "inherited"]]


def append_near_limit(tmp, schema):
    deck = Presentation()
    layout = deck.slide_layouts[6]
    deck.slides.add_slide(layout)
    deck._element.sldIdLst[0].set("id", "2147483644")
    part = str(layout.part.partname).lstrip("/")
    for _ in range(6):
        append_slide(deck, part)
    saved = tmp/"near-limit.pptx"
    deck.save(saved)
    ids = [s.slide_id for s in Presentation(saved).slides]
    assert ids[0] == 2147483644 and len(set(ids)) == 7 and all(256 <= i < 2**31 for i in ids)
    cli("validate", saved, "--final", *schema)


def append_section(tmp, schema):
    sections(tmp)
    source, saved = tmp/"sections.pptx", tmp/"appended.pptx"
    before = source.read_bytes()
    deck = Presentation(source)
    part = str(deck.slide_layouts[1].part.partname).lstrip("/")
    ids = [page.slide_id for page in deck.slides]
    for _ in range(2):
        ids.append(append_slide(deck, part).slide_id)
    assert len(set(ids)) == len(ids)
    deck.save(saved)
    cli("validate", saved, "--final", *schema)
    result = Presentation(saved)
    groups = result._element.findall(".//"+P14+"section")
    assert [g.get("name") for g in groups] == ["引言", "研究"]
    assert [[int(n.get("id")) for n in g.iter(P14+"sldId")] for g in groups] == [ids[:1], ids[1:]]
    assert [s.slide_id for s in result.slides] == ids and source.read_bytes() == before
    stale = Presentation(tmp/"stale.pptx")
    count = len(stale.slides)
    try:
        append_slide(stale, part)
    except ValueError as exc:
        assert "section slide IDs" in str(exc) and len(stale.slides) == count
    else:
        raise AssertionError("added a page despite broken section membership")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        schema = ["--schemas", os.environ["OFFICE_SCHEMAS"]] if os.getenv("OFFICE_SCHEMAS") else []
        bindings(tmp, schema)
        inheritance(tmp, schema)
        placeholders(tmp)
        pictures(tmp, schema)
        linked(tmp, schema)
        reference(tmp)
        empty_template(tmp, schema)
        append_near_limit(tmp, schema)
        append_section(tmp, schema)
