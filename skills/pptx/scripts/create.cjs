// Copy into the build directory and replace the example content before delivery.
const { writeFileSync } = require("node:fs");
const { DOMParser, XMLSerializer } = require("@xmldom/xmldom");
const JSZip = require("jszip");
const PptxGenJS = require("pptxgenjs");

function example() {
  const deck = new PptxGenJS();
  deck.layout = "LAYOUT_WIDE";
  deck.title = "配送時效";
  deck.author = "";
  deck.company = "";
  const font = "Noto Sans CJK TC";
  const ink = "152F38", muted = "465C66", accent = "007367";
  deck.theme = { headFontFace: font, bodyFontFace: font, lang: "zh-TW" };
  deck.defineSlideMaster({
    title: "REPORT", background: { color: "FCFBF6" },
    slideNumber: { x: 12, y: 6.88, w: 0.6, h: 0.32, align: "right", fontFace: font, fontSize: 12, color: muted },
  });

  function label(slide, text, x, y, w, h, fontSize, options = {}) {
    slide.addText(text, {
      x, y, w, h, isTextBox: true, lang: "zh-TW", fontFace: font, fontSize, margin: 0, color: ink, valign: "middle",
      paraSpaceAfter: 0, ...options,
    });
  }

  const slide = deck.addSlide({ masterName: "REPORT" });
  label(slide, "營運月報     /     配送時效", 0.75, 0.42, 10, 0.4, 15, { color: accent, bold: true });
  label(slide, "改用分區派件後，平均配送時間縮短一天", 0.75, 1, 11.9, 0.8, 32, { bold: true });
  label(slide, "平均配送天數", 0.75, 2.15, 6.8, 0.4, 16, { color: muted });
  slide.addChart(deck.ChartType.bar, [{
    name: "平均配送天數", labels: ["一月", "二月", "三月", "四月"], values: [3.5, 3.3, 2.8, 2.5],
  }], {
    x: 0.65, y: 2.72, w: 7.15, h: 3.6, barDir: "col", showLegend: false,
    altText: "平均配送天數由一月的 3.5 天下滑至四月的 2.5 天。",
    chartColors: ["96BAB8", "96BAB8", "96BAB8", accent],
    catAxisLabelFontFace: "Microsoft YaHei", catAxisLabelFontSize: 15, catAxisLabelColor: ink,
    valGridLine: { style: "none" }, valAxisMinVal: 0, valAxisMaxVal: 4, valAxisMajorUnit: 1, valAxisLabelFontSize: 12,
    showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.0",
    dataLabelColor: ink, dataLabelFontBold: true, dataLabelFontSize: 15,
  });
  label(slide, "2.5 天", 8.55, 2.88, 4, 1.15, 52, { bold: true, color: accent });
  label(slide, "四月平均配送時間", 8.6, 4.1, 4, 0.48, 20, { bold: true });
  label(slide, "三月開始按區域派件，四月較三月再縮短 0.3 天。", 8.6, 4.83, 3.93, 1.1, 17, { color: muted });
  label(slide, "示例資料，按簽收月份統計。", 0.75, 6.85, 10, 0.35, 12, { color: muted });
  slide.addNotes("比較一月至四月。這些數字只描述時間上的變化，不能單獨證明因果。");
  return deck;
}

// PptxGenJS 4.0.1 emits several children out of order for a bar chart with point colors.
async function save(deck, output) {
  const zip = await JSZip.loadAsync(await deck.stream());
  const parser = new DOMParser();
  const serializer = new XMLSerializer();
  const children = (node, name) => Array.from(node.childNodes).filter(c => c.nodeName === name);
  const all = (doc, name) => Array.from(doc.getElementsByTagName(name));
  const styleXml = node => serializer.serializeToString(node).replace(/>\s+</g, "><");
  const read = async path => parser.parseFromString(await zip.file(path).async("string"), "application/xml");
  const put = (path, doc) => zip.file(path, serializer.serializeToString(doc));
  const types = await read("[Content_Types].xml");
  // The generator writes an extra master declaration for every additional slide.
  for (const item of all(types, "Override")) {
    const path = item.getAttribute("PartName").slice(1);
    if (/^ppt\/slideMasters\/slideMaster\d+\.xml$/.test(path) && !zip.file(path))
      item.parentNode.removeChild(item);
  }
  for (const item of all(types, "Default")) {
    if (item.getAttribute("Extension").toLowerCase() === "jpg" && item.getAttribute("ContentType") === "image/jpg")
      item.setAttribute("ContentType", "image/jpeg");
  }
  for (const file of zip.file(/^ppt\/slides\/slide\d+\.xml$/)) {
    const doc = await read(file.name);
    const seen = new Set();
    const props = all(doc, "p:cNvPr");
    const targets = new Set([
      ...all(doc, "p:spTgt").map(n => n.getAttribute("spid")),
      ...["a:stCxn", "a:endCxn"].flatMap(k => all(doc, k).map(n => n.getAttribute("id"))),
    ]);
    let id = props.reduce((max, n) => Math.max(max, Number(n.getAttribute("id"))), 0);
    let changed = false;
    for (const prop of props) {
      const old = prop.getAttribute("id");
      if (seen.has(old)) {
        if (targets.has(old) || id >= 0xffffffff) throw Error("ambiguous shape ID in " + file.name);
        prop.setAttribute("id", String(++id));
        changed = true;
      }
      seen.add(old);
    }
    if (changed) put(file.name, doc);
  }
  // PptxGenJS 4.0.1 attaches both masters to theme1. Give notes their own part
  // before moving the notes master list into schema order.
  const relPath = "ppt/notesMasters/_rels/notesMaster1.xml.rels";
  if (zip.file(relPath)) {
    const rels = await read(relPath);
    const theme = all(rels, "Relationship").find(r => r.getAttribute("Type").endsWith("/theme"));
    if (theme?.getAttribute("Target") === "../theme/theme1.xml") {
      const entry = all(types, "Override").find(t => t.getAttribute("PartName") === "/ppt/theme/theme1.xml");
      if (!entry || zip.file("ppt/theme/theme2.xml")) throw Error("unexpected generated theme layout");
      zip.file("ppt/theme/theme2.xml", await zip.file("ppt/theme/theme1.xml").async("nodebuffer"));
      theme.setAttribute("Target", "../theme/theme2.xml");
      types.documentElement.appendChild(entry.cloneNode(true)).setAttribute("PartName", "/ppt/theme/theme2.xml");
      put(relPath, rels);
    }
    // These placeholders otherwise name different indices from the generated master.
    const master = await read("ppt/notesMasters/notesMaster1.xml");
    const shapes = new Map(all(master, "p:sp").map(s => [all(s, "p:ph")[0]?.getAttribute("type"), s]));
    for (const file of zip.file(/^ppt\/notesSlides\/notesSlide\d+\.xml$/)) {
      const notes = await read(file.name);
      for (const shape of all(notes, "p:sp")) {
        const ph = all(shape, "p:ph")[0];
        const parent = shapes.get(ph?.getAttribute("type"));
        if (!parent || !ph) continue;
        const idx = all(parent, "p:ph")[0].getAttribute("idx");
        const transform = all(parent, "a:xfrm")[0];
        const props = children(shape, "p:spPr")[0];
        if (idx) ph.setAttribute("idx", idx);
        if (props && transform && !children(props, "a:xfrm").length)
          props.insertBefore(notes.importNode(transform, true), props.firstChild);
      }
      put(file.name, notes);
    }
  }
  put("[Content_Types].xml", types);
  for (const file of zip.file(/^ppt\/(presentation|charts\/chart\d+)\.xml$/)) {
    const doc = await read(file.name);
    const notes = all(doc, "p:notesMasterIdLst")[0];
    const slides = all(doc, "p:sldIdLst")[0];
    if (notes && slides) slides.parentNode.insertBefore(notes, slides);
    for (const bar of all(doc, "c:barChart")) {
      for (const series of children(bar, "c:ser")) {
        const labels = children(series, "c:dLbls")[0];
        const style = children(series, "c:spPr")[0];
        const uniform = children(bar, "c:varyColors")[0]?.getAttribute("val") === "0";
        for (const point of children(series, "c:dPt")) {
          if (labels) series.insertBefore(point, labels);
          // PowerPoint drops identical overrides on save, changing the rendering of bar edges.
          const override = children(point, "c:spPr")[0];
          if (uniform && style && override && styleXml(style) === styleXml(override)) {
            point.removeChild(override);
          }
        }
      }
      const ids = children(bar, "c:axId");
      const defined = new Set(["c:valAx", "c:catAx", "c:dateAx"].flatMap(kind =>
        children(bar.parentNode, kind).flatMap(axis => children(axis, "c:axId").map(id => id.getAttribute("val")))));
      const dangling = ids.filter(id => !defined.has(id.getAttribute("val")));
      if (ids.length === 3 && dangling.length === 1) bar.removeChild(dangling[0]);
    }
    put(file.name, doc);
  }
  writeFileSync(output, await zip.generateAsync({type: "nodebuffer", compression: "DEFLATE"}), { flag: "wx" });
}

module.exports = save;
if (require.main === module) {
  const output = process.argv[2];
  if (!output) throw Error("Usage: node create.cjs OUTPUT.pptx");
  save(example(), output).catch(error => { console.error(error.message); process.exitCode = 1; });
}
