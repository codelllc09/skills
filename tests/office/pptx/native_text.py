"""Reproduce native text layout cases separately from the clean-deck suite."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from differences import compare, rewrite
from edit import cli
from samples import equations
from styles import install

CASES = """
const save = require('./create.cjs'), Deck = require('pptxgenjs');
const output = name => require('node:path').join(process.argv[1], name+'.pptx');
async function run() {
  for (const [lang, fontFace, message] of [
    ['ja-JP','MS Gothic','設計会議が終わり、結果を「調査報告」にまとめた。午前中は試作品を確認し、午後の会議で意見を聞いた。'],
    ['zh-CN','SimSun','完成本轮抽样之后，我们整理了《现场记录》。下一轮测试将增加样本，并核对各项数据。'],
    ['ko-KR','Malgun Gothic','이번 검토를 마친 뒤, 결과를 정리했습니다. 다음 주에는 두 번째 시험을 진행합니다.'],
  ]) {
    const {deck, page} = save.report({lang});
    for (const override of [{lang:'en-US'}, {}]) {
      const p = page();
      [14,15,16,17,19,20,21,22,23,24,25,26].forEach((n,i) => p.addText(message, {
        x:.35+6.25*Math.floor(i/6), y:.2+(i%6)*1.17, w:n/6+.005, h:1.13, fontSize:12, fontFace,
        wrap:true, margin:0, align:'left', valign:'top', objectName:'sample-'+i, ...override,
      }));
    }
    await save(deck, output(lang));
  }
  const bullets = new Deck(), visual = new Deck();
  for (const d of [bullets, visual]) {
    d.layout = 'LAYOUT_WIDE';
    d.author = d.company = '';
  }
  const slide = bullets.addSlide();
  for (let i=0; i<3; i++) slide.addText('Read the measurement', {
    x:1, y:1+i*1.68, w:9, h:1.1, margin:0, bullet:{indent:40}, color:'111111',
    fontFace:'Arial', fontSize:27, objectName:'bullet-'+i,
  });
  await save(bullets, output('bullets'));
  visual.addSlide().addText('تقرير نتائج الاختبار', {
    x:1, y:2, w:11, h:1.5, margin:0, rtlMode:true, align:'right', fontFace:'Arial',
    lang:'ar-SA', color:'252525', fontSize:44, objectName:'rtl',
  });
  const layer = visual.addSlide();
  for (let i=0; i<3; i++) layer.addShape(visual.ShapeType.roundRect, {
    x:3.9*i-.3, y:-.7, w:6.6, h:2.45, fill:{color:'274338'}, line:{transparency:100}, objectName:'band-'+i,
  });
  layer.addText('Research notes 2026', {x:1, y:.25, w:11, h:1, margin:0, align:'center',
    fontFace:'Arial', color:'FFFFFF', fontSize:38, objectName:'title'});
  const bounds = visual.addSlide();
  const style = {x:1, w:5.6, margin:0, valign:'top', fontSize:20, fontFace:'Arial'};
  for (let i=0; i<2; i++) bounds.addText('Long labels can silently spill into the next row when the line wraps.',
    {...style, y:1.3+3.5*i, h:i===0 ? .43 : 2.65, wrap:true, color:'141414', objectName:'bound-'+i});
  bounds.addText('Second row', {...style, y:1.83, h:.6, color:'9B1D20', objectName:'below'});
  await save(visual, output('visual'));
}
run().catch(e => { console.error(e); process.exitCode=1; });
"""


def prepare(folder):
    folder.mkdir()
    equations(folder/"equations.pptx")
    with TemporaryDirectory() as tmp:
        install(Path(tmp))
        subprocess.run(["node", "-e", CASES, folder.resolve()], cwd=tmp, check=True, timeout=60)
    for style in ("pc", "integer"):
        def resize(root):
            for size, pct in zip(root.iter("{*}buSzPct"), (75, 100, 150), strict=True):
                assert size.get("val") == "100%"
                size.set("val", f"{pct}%" if style == "pc" else str(pct*1000))
        rewrite(folder/"bullets.pptx", folder/f"bullets-{style}.pptx", "ppt/slides/slide1.xml", resize)


def verify_equations(source, results):
    """Check both export modes without asking another renderer to interpret the equation."""
    from PIL import Image
    digest = sha256(source.read_bytes()).digest()
    with TemporaryDirectory() as tmp:
        out = Path(tmp)/"pages"
        header, *pages = cli("deck", source, "--slides", "4,1-2,2", "--preview", out, "--powerpoint", results)
        assert header["preview_source"] == "PowerPoint"
        assert [(p["slide"], p["hidden"]) for p in pages] == [(1, False), (2, True), (4, False)]
        assert not (out/"slide-3.png").exists()
        for page in pages:
            assert any(p["kind"] == "equation" and "preview" not in p for p in page["partial"])
            image = out/f"slide-{page['slide']}.png"
            assert image.read_bytes() == (results/"equations.before"/image.name).read_bytes()
            with Image.open(image) as im:
                ink = im.convert("L").point(lambda v: 255 if v < 160 else 0)
                left, top, right, bottom = ink.getbbox()
                # Reject the one-line text fallback and the stretched full-width formula.
                assert 85 < bottom-top < 160 and 15 < right-left < 650
    assert sha256(source.read_bytes()).digest() == digest


def verify(folder, results):
    report = json.loads((results/"report.json").read_text(encoding="utf-8-sig"))
    assert report["application"] == "Microsoft PowerPoint" and report["preview"]
    rows = {Path(r["file"]).stem: r for r in report["results"]}
    assert len(rows) == len(report["results"])
    verify_equations(folder/"equations.pptx", results)
    if not report["roundTrip"]:
        assert not (results/"equations.pptx").exists()
        print("Native equation preview verified. No round trip requested.")
        return
    for name, count in {"zh-CN": 2, "ja-JP": 2, "ko-KR": 2, "visual": 3,
                        "bullets": 1, "bullets-pc": 1, "bullets-integer": 1, "equations": 4}.items():
        row = rows[name]
        assert row["file"] == name+".pptx"
        assert row["ok"] and row["sourceIntact"] and row["before"] == row["after"]
        assert len(row["before"]["pages"]) == count
        delta = compare(folder/row["file"], results/row["file"])
        if name == "equations":
            assert not delta["review_delta"]["only_after"] and not delta["review_delta"]["only_before"], delta
            assert all(n in (1, 2, 4) and field in ("object_parts", "alternate_content")
                       for n, field in delta["changes"]), delta
        else:
            assert not delta["changes"] and not delta["review"], delta
        for phase in ("before", "after"):
            for i, page in enumerate(row[phase]["pages"], 1):
                png = results/(name+"."+phase)/f"slide-{i}.png"
                assert sha256(png.read_bytes()).hexdigest().upper() == page["png"]
            if name == "visual":
                rtl, header, overflow = row["textBounds"][phase]
                assert not rtl["review"] and not header["review"] and overflow["checked"] == 3
                warning, = overflow["review"]
                assert warning["id"] == 2 and warning["excessPt"]["bottom"] > 2
    assert rows["bullets-pc"]["before"]["pages"][0]["png"] == rows["bullets-integer"]["before"]["pages"][0]["png"]
    print("8 native text cases verified. Inspect line breaks, RTL order and the layered title visually.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("--verify", type=Path, metavar="RESULTS")
    args = parser.parse_args()
    if args.verify:
        verify(args.inputs, args.verify)
    else:
        prepare(args.inputs)
