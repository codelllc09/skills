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
from samples import appendix_master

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


def main_types(source, tmp, schemas):
    manifest = "[Content_Types].xml"

    def change(root):
        main = root.find('*[@PartName="/ppt/presentation.xml"]')
        if case == "case":
            main.set("PartName", "/PPT/Presentation.xml")
            return
        fallback = root.find('*[@Extension="xml"]')
        mime = main.get("ContentType")
        template = mime.replace(".presentation.main", ".template.main")
        fallback.set("Extension", "XmL")
        fallback.set("ContentType", template if case == "template" else mime)
        if case == "override":
            main.set("ContentType", template)
        else:
            root.remove(main)
        if case == "ambiguous":
            root.append(deepcopy(fallback))

    for case in ("default", "template", "case", "override", "ambiguous"):
        path = tmp/("main-"+case+(".potx" if case == "template" else ".pptx"))
        make(source, path, {manifest: change})
        before = path.read_bytes()
        if case in ("override", "ambiguous"):
            report = json.loads(cli("validate_pptx", path, "--final", fails=True))
            assert [MAIN, "content type does not match extension"] in report["issues"]
            assert "matching PPTX or POTX" in cli("validate_pptx", source, "--original", path, fails=True)
        else:
            cli("validate_pptx", path, "--final", *schemas)
            assert not cli("deck", path, "--check")[0]["structural"]
            output = path.with_name(path.stem+"-copy.pptx")
            cli("compose", path, output)
            cli("validate_pptx", output, "--original", path, "--final", *schemas)
            assert len(Presentation(output).slides) == 3
            if case == "template":
                with ZipFile(output) as package:
                    types = ET.fromstring(package.read(manifest))
                    assert types.find('*[@Extension="XmL"]').get("ContentType").endswith(".template.main+xml")
                    assert types.find('*[@PartName="/ppt/presentation.xml"]').get("ContentType").endswith(
                        ".presentation.main+xml")
                changed = tmp/"from-template.pptx"
                edits = (path, "--slide", 1, "--shape", 2, "--size", 31)
                cli("spot", *edits, "-o", changed)
                cli("spot", *edits, "--verify", changed)
                cli("validate_pptx", changed, "--final")
        assert path.read_bytes() == before


def master_bindings(tmp, schemas):
    deck = Presentation()
    for _ in range(2):
        page = deck.slides.add_slide(deck.slide_layouts[6])
    appendix_master(deck, page)
    source = tmp/"masters.pptx"
    deck.save(source)
    first = "ppt/slideMasters/slideMaster1.xml"
    second = "ppt/slideMasters/slideMaster2.xml"
    back = "ppt/slideLayouts/_rels/slideLayout12.xml.rels"

    def master(r):
        return r.find("{*}sldMasterIdLst")[1]

    def layout(r):
        return r.find("{*}sldLayoutIdLst")[0]

    def loose(root):
        for item in root.find("{*}sldLayoutIdLst"):
            item.attrib.pop("id")
        # Unused relationship with no listed layout is harmless.
        root.find("{*}sldLayoutIdLst").remove(layout(root))

    ok = tmp/"optional.pptx"
    make(source, ok, {MAIN: lambda r: master(r).attrib.pop("id"), first: loose,
                      second: lambda r: layout(r).set("id", "+04294967295")})
    cli("validate_pptx", ok, "--final", *schemas)
    assert not cli("deck", ok, "--check")[0]["structural"]

    cases = [
        (MAIN, lambda r: master(r).set("id", "02147483648"), "duplicate master or layout ID"),
        (MAIN, lambda r: master(r).set("id", "1"), "invalid master ID"),
        (MAIN, lambda r: master(r).set(RID, r.find("{*}sldIdLst")[0].get(RID)), "invalid master reference"),
        (MAIN, lambda r: r.find("{*}sldMasterIdLst").remove(master(r)), "layout outside slide masters"),
        (MAIN, lambda r: r.find("{*}sldIdLst")[0].set("id", " 256"), "invalid slide ID"),
        (second, lambda r: layout(r).set("id", "2147483648"), "duplicate master or layout ID"),
        (second, lambda r: layout(r).set("id", "2147483649"), "duplicate master or layout ID"),
        (second, lambda r: layout(r).set("id", "4294967296"), "invalid layout ID"),
        (second, lambda r: layout(r).set("id", " 2147483661"), "invalid layout ID"),
        (second, lambda r: layout(r).attrib.pop(RID), "invalid layout reference"),
        (first, lambda r: layout(r).set(RID, r.find("{*}sldLayoutIdLst")[1].get(RID)), "invalid layout reference"),
        (second, lambda r: r.remove(r.find("{*}sldLayoutIdLst")), "layout outside slide masters"),
        (back, lambda r: r[0].set("Target", "../slideMasters/slideMaster1.xml"), "invalid layout backlink"),
        (back, lambda r: r.remove(r[0]), "invalid layout backlink"),
    ]
    for i, (part, change, reason) in enumerate(cases):
        bad = tmp/f"binding-{i}.pptx"
        make(source, bad, {part: change})
        report = json.loads(cli("validate_pptx", bad, "--final", fails=True))
        assert reason in [item[1] for item in report["issues"]], report
        if reason in ("invalid master reference", "invalid layout reference", "invalid layout backlink"):
            full = cli("deck", bad, "--check", fails=True)
            brief = cli("deck", bad, "--check", "--summary", fails=True)
            assert reason in brief
            assert json.loads(brief.splitlines()[0])["structural"] == json.loads(full.splitlines()[0])["structural"]
            result = cli("roundtrip", source, bad, fails=True)
            assert reason in result and "Traceback" not in result, result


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
    def repeat_notes(root):
        note, = (r for r in root if r.get("Type").endswith("/notesSlide"))
        extra = deepcopy(note)
        extra.set("Id", "rId555")
        root.append(extra)

    notes = tmp/"duplicate-notes.pptx"
    make(source, notes, {"ppt/slides/_rels/slide1.xml.rels": repeat_notes})
    for view in ([], ["--summary"], ["--objects", "top"]):
        failure = cli("deck", notes, "--slide", 1, "--check", *view, fails=True)
        assert "multiple relationships" in failure and "notesSlide" in failure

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
    assert "ambiguous IDs on this slide: [2]" in cli("deck", a, "--slide", 1, "--objects", "2", fails=True)
    _, page = cli("deck", a, "--slide", 2, "--objects", "2")
    assert [obj["id"] for obj in page["objects"]] == [2]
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


def package_schemas(source, tmp, bundle):
    """A legal ZIP structure can still contain invalid OPC attributes or properties."""
    from charts import replace_book, rewrite_part
    args = ["--final", "--schemas", bundle]
    good, = cli("validate_pptx", source, *args)
    assert good["schema_set"] == "part4+opc" and not good["schema_skipped"]
    assert "new schema directory" in cli("opc_schemas", bundle, fails=True)
    standard, = cli("validate_pptx", source, "--final", "--schemas", bundle/"part4.zip")
    assert standard["schema_set"] == "part4" and "docProps/core.xml" in standard["schema_skipped"]
    assert all(good[key] > standard[key] for key in ("schema_checked", "embedded_schema_checked"))
    core = "docProps/core.xml"
    broken, nested = tmp/"invalid-properties.pptx", tmp/"nested.pptx"
    def invalid(root):
        root.set("undeclared", "1")

    make(source, broken, {part: invalid for part in ("[Content_Types].xml", RELS, core)})
    def attribute(data):
        root = ET.fromstring(data)
        invalid(root)
        return ET.tostring(root)

    replace_book(broken, nested, lambda b: rewrite_part(rewrite_part(b, core, attribute), "_rels/.rels", attribute))
    cli("validate_pptx", nested, "--final", "--schemas", bundle/"part4.zip")
    report = json.loads(cli("validate_pptx", nested, *args, fails=True))
    errors = [item[0] for item in report["issues"] if item[1] == "schema"]
    assert len(errors) == 5 and set(errors) >= {core, "[Content_Types].xml", RELS}, report
    assert any(p.endswith("!"+core) for p in errors) and any(p.endswith("!_rels/.rels") for p in errors)
    bad = tmp/"substituted"
    bad.mkdir()
    for name in ("part2.zip", "part4.zip", "dc.xsd", "dcterms.xsd", "dcmitype.xsd", "xml.xsd"):
        (bad/name).write_bytes((bundle/name).read_bytes())
    (bad/"dc.xsd").write_bytes(b"<schema/>")
    assert "dc.xsd" in cli("validate_pptx", source, "--schemas", bad, fails=True)


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        source = tmp/"in.pptx"
        defense(source)
        schemas = ["--schemas", os.environ["OFFICE_SCHEMAS"]] if os.getenv("OFFICE_SCHEMAS") else []
        main_types(source, tmp, schemas)
        master_bindings(tmp, schemas)
        index_errors(source, tmp)
        prefixes(source, tmp, schemas)
        baseline(source, tmp)
        anchors(tmp, schemas)
        if os.getenv("PPTX_SCHEMAS"):
            package_schemas(source, tmp, Path(os.environ["PPTX_SCHEMAS"]))
