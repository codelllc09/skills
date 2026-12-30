"""Opt-in replay. Fetch each pinned input, then its grading file."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import urlopen
from zipfile import ZipFile

from lxml import etree as ET
from pptx import Presentation

from edit import arena, cli

BASE = "https://huggingface.co/datasets/mofengenden/PPTArena/resolve/d583499733511679cba591d333dda3092a751320/"
FILES = {
    10: (("ItalicizeSubheadingsTestA_Career_Banding_Job_Description_Training",
          "53b505433a922afb40316a2cae2e6abc4b72b92cf10e88ea1494d8e9667558e7"),
         ("ItalicizeSubheadingsGroundTruthA", "97256464c0d02ee4cab40fbaf3c196821cf3c88d4175e97f4835faf148a1f704")),
    59: (("ConvertHyperLink_Test", "33132900f1422268aec0a20ba9e6ba0c2be1e6b9a4baeb9f0887c371506792f5"),
         ("ConvertHyperLink_GroundTruth", "8438f624ef58a86a9062e1e50e6d6c1ba12d03a95579795cf0dd4af6d3ba6d0f")),
    86: (("DashMinusNormalization_TestEasy", "aaca1a52fef232730895bfb1be160335d05d7fde8ef82d56655f068d32fee3ad"),
         ("DashMinusNormalization_GroundTruthEasy", "ff81eefb1bdea5db10daf29bcd96fa85200c6b26d89280e32795de4964c69e8a")),
    14: (("BoldTitleTestA_Game_theory_4", "a8f00f2d2c814e5ef9c81a7757a72588ee911af67c7d120c5ca078d3a29395c1"),
         ("Bolded_BoldTitleTestA", "d2547d52b8237a46f41fad8c13a1e5b10322443def2f9c52d7611bee106c1947")),
}


def fetch(folder, number, reference=False):
    group = "GroundTruth" if reference else "Original"
    name, digest = FILES[number][reference]
    path = folder/group/f"{number}.pptx"
    for attempt in range(3):
        try:
            with urlopen(BASE+group+"/"+name+".pptx", timeout=60) as response:
                data = response.read(2_000_000)
            break
        except (URLError, TimeoutError, ConnectionError) as exc:
            if attempt == 2 or isinstance(exc, HTTPError) and exc.code < 500:
                raise
            sleep(1+attempt)
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"{group} {number}: unexpected file")
    path.write_bytes(data)
    return path


def check_links(source, result, reference):
    def runs(path):
        page = Presentation(path).slides[0]
        box, = [s for s in page.shapes if s.has_text_frame and s.text.startswith("Visit ")]
        return [(r.text, r.hyperlink.address, r.font.size, r.font.name)
                for p in box.text_frame.paragraphs for r in p.runs]
    actual = runs(result)
    assert [(v, url) for v, url, *_ in actual] == [(v, url) for v, url, *_ in runs(reference)]
    assert len(actual) == 5 and sum(bool(r[1]) for r in actual) == 2
    original_style = runs(source)[0][2:]
    assert all(r[2:] == original_style for r in actual)
    with ZipFile(source) as a, ZipFile(result) as b:
        part = "ppt/slides/slide1.xml"
        rels = "ppt/slides/_rels/slide1.xml.rels"
        assert set(a.namelist()) == set(b.namelist())
        assert {n for n in a.namelist() if a.read(n) != b.read(n)} == {part, rels}
        x, y = (ET.fromstring(z.read(part)) for z in (a, b))
        for tree in (x, y):
            body, = [t for t in tree.findall(".//{*}sp/{*}txBody") if t.findtext("{*}p/{*}r/{*}t", "").startswith("Visit ")]
            body.getparent().remove(body)
        assert ET.tostring(x) == ET.tostring(y)
        old, new = (ET.fromstring(z.read(rels)) for z in (a, b))
        assert len(new) == len(old)+2 and all(u.attrib == v.attrib for u, v in zip(old, new))
        assert all(r.get("TargetMode") == "External" and r.get("Type").endswith("/hyperlink") for r in new[-2:])


def check(number, source, result, reference):
    if number == 59:
        return check_links(source, result, reference)
    ref = Presentation(reference)
    with ZipFile(source) as before, ZipFile(result) as after:
        assert set(before.namelist()) == set(after.namelist())
        targets = {}
        if number == 10:
            assert len(ref.slides) == 65
        elif number == 86:
            targets["ppt/slides/slide1.xml"] = ref.slides[0].shapes[1]
        else:
            assert len(ref.slides) == 34
            for i, slide in enumerate(ref.slides, 1):
                if i > 1:
                    targets[f"ppt/slides/slide{i}.xml"] = slide.shapes.title
        for name in before.namelist():
            page = re.fullmatch(r"ppt/slides/slide(\d+)\.xml", name)
            if number == 10 and page:
                expected = ET.fromstring(before.read(name))
                shapes = {s.shape_id: s for s in ref.slides[int(page[1])-1].shapes}
                for shape in expected.findall(".//{*}sp"):
                    target = shapes[int(shape.find("{*}nvSpPr/{*}cNvPr").get("id"))]
                    runs = shape.findall("{*}txBody/{*}p/{*}r")
                    desired = [r for p in target.text_frame.paragraphs for r in p.runs]
                    for run, style in zip(runs, desired, strict=True):
                        if style.font.italic:
                            prop = run.find("{*}rPr")
                            if prop is None:
                                prop = ET.Element(run.tag+"Pr")
                                run.insert(0, prop)
                            prop.set("i", "1")
                assert ET.tostring(expected, method="c14n") == ET.tostring(ET.fromstring(after.read(name)), method="c14n"), name
                continue
            if name not in targets:
                assert before.read(name) == after.read(name), name
                continue
            expected = ET.fromstring(before.read(name))
            target = targets[name]
            if number == 86:
                runs = expected.findall(".//{*}spTree/{*}sp")[1].findall("{*}txBody/{*}p/{*}r/{*}t")
                for text, para in zip(runs, target.text_frame.paragraphs, strict=True):
                    text.text = para.text
            else:
                title, = [s for s in expected.findall(".//{*}sp") if s.find('.//{*}ph[@type="title"]') is not None]
                runs = title.findall("{*}txBody/{*}p/{*}r")
                assert runs and all(r.font.bold for p in target.text_frame.paragraphs for r in p.runs)
                for run in runs:
                    prop = run.find("{*}rPr")
                    if prop is None:
                        prop = ET.Element(run.tag+"Pr")
                        run.insert(0, prop)
                    prop.set("b", "1")
            assert ET.tostring(expected, method="c14n") == ET.tostring(ET.fromstring(after.read(name)), method="c14n"), name
    if number in (10, 14):
        def review(path):
            rows = cli("deck", path, "--check", fails=True)
            return [(s["slide"], s["review"]) for s in map(json.loads, rows.splitlines()) if "slide" in s]
        assert review(result) == review(source)
        schemas = ["--schemas", os.environ["OFFICE_SCHEMAS"]] if os.getenv("OFFICE_SCHEMAS") else []
        cli("validate_pptx", result, "--original", source, *schemas)


if __name__ == "__main__":
    for number in FILES:
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for sub in ("Original", "GroundTruth"):
                (folder/sub).mkdir()
            source = fetch(folder, number)
            result = folder/f"{number}.pptx"
            arena(number, source, result)
            plan = result.with_suffix(".json")
            report, = cli("spot", source, "--batch", plan, "--verify", result)
            assert report["verified"] and report["details"]
            assert all(d["status"] == "expected" for d in report["details"])
            check(number, source, result, fetch(folder, number, reference=True))
            print(f"PPTArena {number} OK", flush=True)
