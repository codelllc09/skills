"""Replay public failure modes using only locally constructed presentations."""
from copy import deepcopy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
from pptx import Presentation

from edit import cli
from fixture import defense

MAIN = "ppt/presentation.xml"
RELS = "ppt/_rels/presentation.xml.rels"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def make(source, dest, edits):
    with ZipFile(source) as package, ZipFile(dest, "x") as out:
        for name in package.namelist():
            value = package.read(name)
            if name in edits:
                if edits[name] is None:
                    continue
                node = ET.fromstring(value)
                edits[name](node)
                value = ET.tostring(node)
            out.writestr(name, value)


def index_errors(source, tmp):
    def damage(root):
        if case == "repeat-rel":
            root.append(deepcopy(next(r for r in root if r.get("Type").endswith("/slide"))))
            return
        rows = root.find("{*}sldIdLst")
        if case == "one":
            rows[0].tag = "{urn:other}sldId"
        elif case == "all":
            for entry in rows:
                entry.tag = "{urn:other}sldId"
        elif case == "two-lists":
            root.append(ET.Element(rows.tag))
        elif case == "repeat-target":
            rows[1].set(RID, rows[0].get(RID))
        elif case == "unlisted":
            rows.remove(rows[-1])
        else:
            root.remove(rows)

    for case in ("one", "all", "two-lists", "repeat-target", "repeat-rel", "unlisted",
                 "missing-list", "missing-index", "missing-rels"):
        bad, dest = tmp/(case+".pptx"), tmp/"unsafe.pptx"
        part = RELS if case in ("repeat-rel", "missing-rels") else MAIN
        make(source, bad, {part: None if case in ("missing-index", "missing-rels") else damage})
        before = bad.read_bytes()
        cli("validate_pptx", bad, "--final", fails=True)
        cli("compose", bad, dest, fails=True)
        cli("spot", bad, "--slide", 1, "--shape", 2, "--size", 40, "-o", dest, fails=True)
        assert not dest.exists() and bad.read_bytes() == before


def prefixes(source, tmp, schemas):
    alt, selected = tmp/"alt.pptx", tmp/"selected.pptx"
    with ZipFile(source) as package, ZipFile(alt, "x") as out:
        for name in package.namelist():
            value = package.read(name)
            if name == MAIN or name.endswith(".rels"):
                root = ET.fromstring(value)
                ns = {"other": ET.QName(root).namespace, "link": RID[1:-3]}
                renamed = ET.Element(root.tag, root.attrib, nsmap=ns)
                renamed.extend(list(root))
                value = ET.tostring(renamed)
                assert b"<other:" in value
            out.writestr(name, value)
    before = alt.read_bytes()
    assert len(cli("deck", alt, "--slides", "1-3")) == 4
    cli("compose", alt, selected, "--slides", "2,2,1")
    cli("validate_pptx", selected, "--final", *schemas)
    deck = Presentation(selected)
    assert len(deck.slides) == 3
    first, second, last = deck.slides
    assert first.shapes[0].text == second.shapes[0].text == "实验结果"
    assert last.shapes[0].text != first.shapes[0].text
    assert first.notes_slide.part is not second.notes_slide.part
    assert first.notes_slide.notes_text_frame.text == second.notes_slide.notes_text_frame.text
    assert first.shapes[2].chart.part is not second.shapes[2].chart.part
    with ZipFile(selected) as z:
        for item in ET.fromstring(z.read("[Content_Types].xml")).findall("{*}Override"):
            assert item.get("PartName").lstrip("/") in z.namelist()
    assert alt.read_bytes() == before


def baseline(source, tmp):
    def duplicate(root):
        items = root.findall(".//{*}cNvPr")
        items[2].set("id", items[1].get("id"))

    a, b = tmp/"one-error.pptx", tmp/"two-errors.pptx"
    first, second = "ppt/slides/slide1.xml", "ppt/slides/slide2.xml"
    make(source, a, {first: duplicate})
    make(a, b, {second: duplicate})
    report = json.loads(cli("validate_pptx", b, "--original", a, fails=True))
    assert report["inherited"] == [[first, "duplicate shape ID", "2"]], report
    assert report["issues"] == [[second, "duplicate shape ID", "2"]], report
    assert "Transitional schemas" in cli("validate_pptx", source, "--schemas", source, fails=True)
    other = tmp/"unrelated.xlsx"
    with ZipFile(source) as pkg:
        other.write_bytes(pkg.read(next(n for n in pkg.namelist() if n.endswith(".xlsx"))))
    assert "PPTX or POTX" in cli("validate_pptx", source, "--original", other, fails=True)
    renamed = other.rename(tmp/"unrelated.pptx")
    assert "PPTX or POTX" in cli("validate_pptx", source, "--original", renamed, fails=True)


def anchors(tmp, schemas):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    table = slide.shapes.add_table(2, 5, 0, 0, 6000000, 1800000).table
    for col, anchor in enumerate(("t", "ctr", "b", "just", "dist")):
        table.cell(0, col)._tc.get_or_add_tcPr().set("anchor", anchor)
    first = table.cell(1, 0)._tc
    first.remove(first.get_or_add_tcPr())
    good, bad = tmp/"alignment.pptx", tmp/"misaligned.pptx"
    deck.save(good)
    cli("validate_pptx", good, "--final", *schemas)
    table.cell(1, 2)._tc.get_or_add_tcPr().set("anchor", "middle")
    deck.save(bad)
    finding = ["invalid table cell anchor", 2, 2, 3]
    assert json.loads(cli("validate_pptx", bad, fails=True))["issues"] == [["ppt/slides/slide1.xml", *finding]]
    info = cli("deck", bad, "--slide", 1, "--check", fails=True)
    assert finding in json.loads(info.splitlines()[-1])["review"]


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        source = tmp/"in.pptx"
        defense(source)
        index_errors(source, tmp)
        schemas = ["--schemas", os.environ["OFFICE_SCHEMAS"]] if os.getenv("OFFICE_SCHEMAS") else []
        prefixes(source, tmp, schemas)
        baseline(source, tmp)
        anchors(tmp, schemas)
