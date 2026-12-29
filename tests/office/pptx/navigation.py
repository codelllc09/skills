"""Cross-page navigation and changes that do not alter the visible text."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

from edit import cli
from samples import P, navigation


def verify_copy(source, output, schemas):
    cli("compose", source, output, "--slides", "3,1,2,2")
    for path in (source, output):
        cli("validate", path, "--final", *schemas)
        cli("deck", path, "--check")
    deck = Presentation(output)
    assert len(deck.slide_masters) == 2 and len(deck.slides) == 4
    assert [s.slide_layout.slide_master.name for s in deck.slides] == ["附录", "", "", ""]
    pages = {s.part: i for i, s in enumerate(deck.slides, 1)}
    assert [pages[s.shapes[-1].click_action.target_slide.part] for s in deck.slides] == [2, 3, 1, 1]
    for i in (2, 3):
        slide = deck.slides[i]
        assert slide.element.find(P+"transition").get("advTm") == "6000"
        assert slide.element.find(".//"+P+"animEffect").get("filter") == "fade"
        assert [int(t.get("spid")) for t in slide.element.iter(P+"spTgt")] == [3, 3]
        assert slide.shapes[1].shape_id == 3
    assert deck.slides[2].notes_slide.part != deck.slides[3].notes_slide.part
    refused = output.parent/"refused.pptx"
    assert "omitted slide" in cli("compose", source, refused, "--slides", "1,2", fails=True)
    assert not refused.exists()


def variants(source, dest, schemas):
    for case, field in [("target", "animations"), ("duration", "animations"), ("timing", "animations"),
                        ("transition", "transitions"), ("delay", "transitions"), ("design", "layout"),
                        ("jump", "links"), ("renumber", None), ("unlisted", None), ("missing", None)]:
        deck = Presentation(source)
        slide = deck.slides[1]
        root = slide.element
        if case == "target":
            next(root.iter(P+"spTgt")).set("spid", "2")
        elif case == "duration":
            root.find(".//"+P+"animEffect/"+P+"cBhvr/"+P+"cTn").set("dur", "750")
        elif case in ("timing", "transition"):
            root.remove(root.find(P+case))
        elif case == "delay":
            root.find(P+"transition").set("advTm", "4500")
        elif case == "design":
            part = deck.slides[2].part
            part.drop_rel(next(r.rId for r in part.rels.values() if r.reltype == RT.SLIDE_LAYOUT))
            part.relate_to(deck.slide_layouts[6].part, RT.SLIDE_LAYOUT)
        elif case == "jump":
            slide.shapes[-1].click_action.target_slide = deck.slides[0]
        elif case == "renumber":
            for node in root.iter(P+"cTn"):
                node.set("id", str(30+int(node.get("id"))))
        elif case == "unlisted":
            listing = deck._element.sldIdLst
            listing.remove(listing[-1])
        elif case == "missing":
            root.find(".//"+P+"bldP").set("spid", "777")
        deck.save(dest)
        if case in ("unlisted", "missing"):
            issue = "invalid slide jump" if case == "unlisted" else "missing animation target"
            assert issue in cli("validate", dest, "--final", fails=True)
            assert issue in cli("deck", dest, "--check", fails=True)
            continue
        cli("validate", dest, "--final", *schemas)
        if field:
            report = json.loads(cli("roundtrip", source, dest, fails=True))
            assert report["changes"] == [[3 if case == "design" else 2, field]], (case, report)
        else:
            cli("roundtrip", source, dest)


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        original = tmp/"original.pptx"
        navigation(original)
        schemas = ["--schemas", os.environ["OFFICE_SCHEMAS"]] if os.getenv("OFFICE_SCHEMAS") else []
        verify_copy(original, tmp/"copy.pptx", schemas)
        variants(original, tmp/"variant.pptx", schemas)
