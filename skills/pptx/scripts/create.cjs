// Copy into the build directory and replace the example content before delivery.
const { writeFileSync } = require("node:fs");
const { execFileSync } = require("node:child_process");
const { join } = require("node:path");
const { DOMParser, XMLSerializer } = require("@xmldom/xmldom");
const JSZip = require("jszip");
const PptxGenJS = require("pptxgenjs");

const reports = new WeakMap();
const colors = Object.freeze({
  paper: "FFFFFF", ink: "171717", muted: "585858", faint: "BDBDBD", emphasis: "AF2323",
});
const series = ["333333", "868686", colors.faint, colors.muted, "A4A4A4", "D4D4D4"];

// Probe only when creating a default report. A substituted match is not proof of installation.
let inventory;
function installedFonts() {
  if (inventory !== undefined) return inventory;
  try {
    const options = { encoding: "utf8", windowsHide: true, timeout: 4000, stdio: ["ignore", "pipe", "ignore"] };
    const names = process.platform === "win32"
      ? execFileSync(join(process.env.SystemRoot, "System32/WindowsPowerShell/v1.0/powershell.exe"),
          ["-NoProfile", "-NonInteractive", "-Command", "Add-Type -AssemblyName System.Drawing; " +
           "[System.Drawing.FontFamily]::Families | ForEach-Object { $_.GetName(1033) }"], options)
      : execFileSync("fc-list", ["-f", "%{family}\\n"], options);
    inventory = names.trim() ? names.trim().split(/[,\r\n]+/) : null;
  } catch {
    inventory = null;
  }
  return inventory;
}

function bodyFonts(lang, { platform = process.platform, families = platform === process.platform ? installedFonts() : null } = {}) {
  const available = families && new Set(families.map(name => name.trim().toLowerCase()));
  const has = name => available?.has(name.toLowerCase()) ?? (platform === "win32");
  const traditional = /^zh-(TW|HK|MO|Hant)/i.test(lang);
  const regions = traditional ? ["TC", "TW", "HC", "HK", "SC", "CN"] : ["SC", "CN", "TC", "TW", "HC", "HK"];
  const han = [...regions.map(region => "Source Han Sans " + region), "Source Han Sans"];
  const east = platform !== "linux" && has("Microsoft YaHei") ? "Microsoft YaHei" : han.find(has) || han[0];
  const latin = platform !== "linux" && ["Arial", "Helvetica"].find(has) || "Nimbus Sans";
  return { east, latin };
}

// PptxGenJS writes one face for every script. Mark the defaults until save() splits them.
const BODY = "+mn-lt", FIGURE = "+mj-lt";

function academicTable(rows, options) {
  const none = { type: "none", pt: 0 };
  const rule = pt => ({ type: "solid", pt, color: colors.ink });
  const cells = rows.map(row => row.map(item => {
    const cell = item && typeof item === "object" ? item : { text: item };
    // PptxGenJS discards numeric zero inside a formatted cell.
    return { ...cell, text: typeof cell.text === "number" ? String(cell.text) : cell.text ?? "" };
  }));
  const numeric = cells[0]?.map((_, col) => {
    const values = cells.slice(1).map(row => row[col]?.text).filter(v => v !== "" && v !== "—");
    return values.length && values.every(v => typeof v === "string" && /^[+−-]?(?:0|[1-9]\d*)(?:\.\d+)?%?$/.test(v));
  });
  return cells.map((row, i) => row.map((cell, col) => {
    const top = i === 0 ? rule(1.5) : none;
    const bottom = i === rows.length-1 ? rule(1.5) : i === 0 ? rule(.75) : none;
    return { ...cell, options: {
      lang: options.lang,
      border: options.border ?? [top, none, bottom, none],
      align: options.align ?? (numeric[col] ? "right" : "left"),
      fontSize: options.fontSize ?? (i === 0 ? 16 : 19),
      bold: options.bold ?? i === 0,
      color: options.color ?? (i === 0 ? colors.muted : colors.ink),
      ...cell.options,
    } };
  }));
}

// Only the default builder opts into the neutral theme. Preserve caller-supplied decks.
function report({ title = "", lang = "zh-CN", fontFace, target } = {}) {
  const deck = new PptxGenJS();
  deck.layout = "LAYOUT_WIDE";
  deck.title = title;
  deck.author = "";
  deck.company = "";
  const body = fontFace ? { east: fontFace, latin: fontFace } : bodyFonts(lang, target);
  const figure = fontFace ? body : { east: "SimSun", latin: "Times New Roman" };
  const { paper, ink, muted } = colors;
  deck.theme = { headFontFace: body.latin, bodyFontFace: body.latin };
  reports.set(deck, { body, figure });
  deck.defineSlideMaster({
    title: "REPORT", background: { color: paper },
    slideNumber: { x: 12, y: 6.88, w: 0.6, h: 0.32, align: "right", fontFace: BODY, fontSize: 12, color: muted },
  });

  function text(slide, content, x, y, w, h, fontSize, options = {}) {
    slide.addText(content, {
      x, y, w, h, isTextBox: !options.shape, lang, fontFace: options.shape ? FIGURE : BODY,
      fontSize, margin: 0, color: ink, valign: "middle",
      paraSpaceAfter: 0, ...options,
    });
  }
  function figureText(slide, content, x, y, w, h, fontSize, options = {}) {
    text(slide, content, x, y, w, h, fontSize, { fontFace: FIGURE, ...options });
  }
  function page() {
    const slide = deck.addSlide({ masterName: "REPORT" });
    const addText = slide.addText.bind(slide);
    slide.addText = (content, options = {}) => addText(content, { lang, ...options });
    const addTable = slide.addTable.bind(slide);
    slide.addTable = (rows, options = {}) => addTable(academicTable(rows, {lang, ...options}), {
      autoPage: false, fontFace: FIGURE, margin: [.06, .09, .06, .09],
      valign: "middle", fill: {color: paper}, ...options,
    });
    // PptxGenJS uses its own chart colors even when the theme is neutral.
    const add = slide.addChart.bind(slide);
    slide.addChart = (type, data, options) => {
      const combo = Array.isArray(type);
      const slices = type === deck.ChartType.pie || type === deck.ChartType.doughnut;
      const count = combo ? type.reduce((n, group) => n + group.data.length, 0)
        : slices ? data[0].values.length : data.length;
      const defaults = {
        lang,
        chartColors: Array.from({length: count}, (_, i) => series[i % series.length]),
        catAxisLabelFontFace: FIGURE, valAxisLabelFontFace: FIGURE, serAxisLabelFontFace: FIGURE,
        catAxisTitleFontFace: FIGURE, valAxisTitleFontFace: FIGURE, serAxisTitleFontFace: FIGURE,
        titleFontFace: FIGURE, legendFontFace: FIGURE, dataLabelFontFace: FIGURE,
      };
      return combo ? add(type, { ...defaults, ...(data || options) }) : add(type, data, { ...defaults, ...options });
    };
    return slide;
  }
  return { deck, page, text, figureText, font: body.east, latinFont: body.latin, colors };
}

function example() {
  const { deck, page, text: label } = report({ title: "配送時效", lang: "zh-TW" });
  const { ink, muted, faint, emphasis } = colors;

  const slide = page();
  label(slide, "營運月報　／　配送時效", 0.75, 0.42, 10, 0.4, 14, { color: muted });
  label(slide, "四月平均配送時間比一月短一天", 0.75, 1, 11.9, 0.8, 32, { bold: true, objectName: "Title" });
  label(slide, "每月平均配送天數", 0.75, 2.15, 6.8, 0.4, 16, { color: muted });
  slide.addChart(deck.ChartType.bar, [{
    name: "平均配送天數", labels: ["一月", "二月", "三月", "四月"], values: [3.5, 3.3, 2.8, 2.5],
  }], {
    x: 0.65, y: 2.72, w: 7.15, h: 3.6, barDir: "col", showLegend: false,
    altText: "平均配送時間從一月的 3.5 天縮短至四月的 2.5 天。",
    chartColors: [faint, faint, faint, emphasis],
    catAxisLabelFontSize: 15, catAxisLabelColor: ink,
    valGridLine: { style: "none" }, valAxisMinVal: 0, valAxisMaxVal: 4, valAxisMajorUnit: 1,
    valAxisLabelFontSize: 12, valAxisLabelColor: muted, valAxisLineShow: false, valAxisMajorTickMark: "none",
    catAxisLineColor: muted, catAxisMajorTickMark: "none",
    showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.0",
    dataLabelColor: ink, dataLabelFontBold: true, dataLabelFontSize: 15,
  });
  label(slide, "2.5 天", 8.55, 2.88, 4, 1.15, 52, { bold: true });
  label(slide, "四月平均配送時間", 8.6, 4.1, 4, 0.48, 20, { bold: true });
  label(slide, "比三月再縮短 0.3 天，相當於 7.2 小時。", 8.6, 4.73, 3.93, 1.1, 17, { color: muted });
  label(slide, "模擬資料，按簽收月份統計。", 0.75, 6.85, 10, 0.35, 12, { color: muted });
  slide.addNotes("比較一月至四月。這些數字只描述時間上的變化，不能單獨證明因果。");
  return deck;
}

async function chartStream(deck) {
  // PptxGenJS 4.0.1 treats numeric 0 as missing in several worksheet writers
  // and in the bubble-size cache. The writer emits these as numeric XML values.
  const originals = new Map();
  try {
    for (const slide of deck.slides) for (const rel of slide._relsChart) {
      if (!rel.data.some(s => s.values?.includes(0) || s.sizes?.includes(0))) continue;
      originals.set(rel, rel.data);
      rel.data = rel.data.map(series => {
        const copy = { ...series };
        for (const field of ["values", "sizes"]) {
          if (copy[field]?.includes(0)) copy[field] = copy[field].map(v => v === 0 ? "0" : v);
        }
        return copy;
      });
    }
    return await deck.stream();
  } finally {
    for (const [rel, data] of originals) rel.data = data;
  }
}

async function save(deck, output) {
  const zip = await JSZip.loadAsync(await chartStream(deck));
  const parser = new DOMParser();
  const serializer = new XMLSerializer();
  const children = (node, name) => Array.from(node.childNodes).filter(c => c.nodeName === name);
  const all = (doc, name) => Array.from(doc.getElementsByTagName(name));
  const styleXml = node => serializer.serializeToString(node).replace(/>\s+</g, "><");
  const read = async path => parser.parseFromString(await zip.file(path).async("string"), "application/xml");
  const put = (path, doc) => zip.file(path, serializer.serializeToString(doc));
  const types = await read("[Content_Types].xml");
  const fonts = reports.get(deck);
  // PptxGenJS 4.0.1 leaves an unused table in its chart workbooks. Its
  // range ends in an apostrophe, or uses the column count as the last bubble row.
  for (const file of zip.file(/^ppt\/embeddings\/Microsoft_Excel_Worksheet\d+\.xlsx$/)) {
    const book = await JSZip.loadAsync(await file.async("nodebuffer"));
    const table = book.file("xl/tables/table1.xml"), sheet = book.file("xl/worksheets/sheet1.xml");
    if (!table || !sheet || book.file(/^xl\/(worksheets|tables)\/[^/]+\.xml$/).length !== 2) continue;
    const data = parser.parseFromString(await sheet.async("string"), "application/xml");
    if (data.getElementsByTagNameNS("*", "tableParts").length) continue;
    const def = parser.parseFromString(await table.async("string"), "application/xml");
    const ref = def.documentElement.getAttribute("ref");
    const match = /^A1:([A-Z]+)([1-9]\d*)'?$/.exec(ref);
    if (!match || def.documentElement.getAttribute("name") !== "Table1") continue;
    const rows = all(data, "row");
    const last = rows.at(-1)?.getAttribute("r");
    if (!last || !all(rows[0], "c").some(c => c.getAttribute("r") === match[1] + "1")) continue;
    const expected = "A1:" + match[1] + last;
    if (ref === expected) continue;
    def.documentElement.setAttribute("ref", expected);
    book.file(table.name, serializer.serializeToString(def));
    zip.file(file.name, await book.generateAsync({ type: "nodebuffer", compression: "DEFLATE" }));
  }
  function splitFonts(doc, chart = false) {
    if (!fonts) return false;
    // The shared pie/ring label style ignores dataLabelFontFace even when each point uses it.
    if (chart) for (const tag of ["c:pieChart", "c:doughnutChart"]) {
      for (const labels of all(doc, tag).flatMap(plot => all(plot, "c:dLbls"))) {
        const point = children(labels, "c:dLbl")[0], common = children(labels, "c:txPr")[0];
        if (common && point && all(point, "a:latin")[0]?.getAttribute("typeface") === FIGURE)
          for (const face of all(common, "a:latin")) face.setAttribute("typeface", FIGURE);
      }
    }
    let changed = false;
    for (const latin of all(doc, "a:latin")) {
      const marker = latin.getAttribute("typeface");
      if (marker !== BODY && marker !== FIGURE) continue;
      const props = latin.parentNode;
      let east = children(props, "a:ea")[0];
      // Keep real theme references (+mn-ea, +mj-ea) and explicit run overrides.
      if (east ? east.getAttribute("typeface") !== marker : !chart) continue;
      const pair = marker === BODY ? fonts.body : fonts.figure;
      if (!east) {
        east = doc.createElementNS(latin.namespaceURI, "a:ea");
        props.insertBefore(east, latin.nextSibling);
      }
      latin.setAttribute("typeface", pair.latin);
      east.setAttribute("typeface", pair.east);
      const complex = children(props, "a:cs")[0];
      if (complex?.getAttribute("typeface") === marker) complex.setAttribute("typeface", "+mn-cs");
      changed = true;
    }
    return changed;
  }
  if (fonts) {
    // New text and charts inserted later in PowerPoint also use the report palette.
    const path = "ppt/theme/theme1.xml";
    const theme = await read(path);
    const scheme = all(theme, "a:clrScheme")[0];
    scheme.setAttribute("name", "Report");
    const { ink, paper, muted } = colors;
    const palette = { dk1: ink, lt1: paper, dk2: muted, lt2: "F4F4F4", hlink: ink, folHlink: muted };
    series.forEach((color, i) => { palette["accent" + (i+1)] = color; });
    for (const [role, value] of Object.entries(palette)) {
      const slot = children(scheme, "a:" + role)[0];
      const color = theme.createElementNS(scheme.namespaceURI, "a:srgbClr");
      color.setAttribute("val", value);
      slot.replaceChild(color, slot.firstChild);
    }
    for (const tag of ["a:majorFont", "a:minorFont"]) {
      const family = all(theme, tag)[0];
      children(family, "a:ea")[0].setAttribute("typeface", fonts.body.east);
      for (const face of children(family, "a:font")) {
        if (["Hans", "Hant"].includes(face.getAttribute("script"))) face.setAttribute("typeface", fonts.body.east);
      }
    }
    put(path, theme);
  }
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
  for (const file of zip.file(/^ppt\/slide(?:Layout|Master)?s\/slide(?:Layout|Master)?\d+\.xml$/)) {
    const doc = await read(file.name);
    let changed = splitFonts(doc);
    // The generator's default 100000 and 100% render alike in PowerPoint.
    // Use the percentage spelling accepted by the transitional XSD.
    for (const size of all(doc, "a:buSzPct")) {
      if (size.getAttribute("val") !== "100000") continue;
      size.setAttribute("val", "100%");
      changed = true;
    }
    if (!file.name.startsWith("ppt/slides/")) {
      if (changed) put(file.name, doc);
      continue;
    }
    const seen = new Set();
    const props = all(doc, "p:cNvPr");
    const targets = new Set([
      ...all(doc, "p:spTgt").map(n => n.getAttribute("spid")),
      ...["a:stCxn", "a:endCxn"].flatMap(k => all(doc, k).map(n => n.getAttribute("id"))),
    ]);
    let id = props.reduce((max, n) => Math.max(max, Number(n.getAttribute("id"))), 0);
    // PptxGenJS can repeat paragraph properties before each formatted run.
    for (const paragraph of all(doc, "a:p")) {
      const [first, ...repeated] = children(paragraph, "a:pPr");
      for (const repeat of repeated) {
        if (styleXml(first) !== styleXml(repeat)) throw Error("conflicting paragraph properties in " + file.name);
        paragraph.removeChild(repeat);
        changed = true;
      }
    }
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
    if (file.name.startsWith("ppt/charts/")) {
      splitFonts(doc, true);
      // A missing value has no cached point. Keep its slot in ptCount.
      for (const cache of all(doc, "c:numCache")) {
        for (const point of children(cache, "c:pt")) {
          if (children(point, "c:v")[0]?.textContent === "") cache.removeChild(point);
        }
      }
    }
    const notes = all(doc, "p:notesMasterIdLst")[0];
    const slides = all(doc, "p:sldIdLst")[0];
    if (notes && slides) slides.parentNode.insertBefore(notes, slides);
    // PptxGenJS 4.0.1 shares a writer across plot types with different schemas.
    for (const axis of all(doc, "c:valAx")) {
      // An XY or bubble chart's horizontal axis is numeric, not categorical.
      for (const tag of ["c:auto", "c:lblAlgn", "c:lblOffset", "c:noMultiLvlLbl"])
        for (const item of children(axis, tag)) axis.removeChild(item);
    }
    const kinds = ["c:barChart", "c:bar3DChart", "c:lineChart", "c:areaChart", "c:radarChart"];
    for (const plot of kinds.flatMap(kind => all(doc, kind))) {
      const bar = plot.nodeName === "c:barChart" || plot.nodeName === "c:bar3DChart";
      if (["c:lineChart", "c:areaChart"].includes(plot.nodeName) && !children(plot, "c:grouping").length) {
        const grouping = doc.createElementNS(plot.namespaceURI, "c:grouping");
        grouping.setAttribute("val", "standard");
        plot.insertBefore(grouping, plot.firstChild);
      }
      for (const series of children(plot, "c:ser")) {
        const labels = children(series, "c:dLbls")[0];
        if (!bar) {
          for (const flag of children(series, "c:invertIfNegative")) series.removeChild(flag);
          const marker = children(series, "c:marker")[0];
          if (marker && labels) series.insertBefore(marker, labels);
          continue;
        }
        const style = children(series, "c:spPr")[0];
        const uniform = children(plot, "c:varyColors")[0]?.getAttribute("val") === "0";
        for (const point of children(series, "c:dPt")) {
          if (labels) series.insertBefore(point, labels);
          // PowerPoint drops identical overrides on save, changing the rendering of bar edges.
          const override = children(point, "c:spPr")[0];
          if (uniform && style && override && styleXml(style) === styleXml(override)) {
            point.removeChild(override);
          }
        }
      }
      if (plot.nodeName === "c:bar3DChart") continue; // Keep the real series axis.
      const ids = children(plot, "c:axId");
      const defined = new Set(["c:valAx", "c:catAx", "c:dateAx"].flatMap(kind =>
        children(plot.parentNode, kind).flatMap(axis => children(axis, "c:axId").map(id => id.getAttribute("val")))));
      const dangling = ids.filter(id => !defined.has(id.getAttribute("val")));
      if (ids.length === 3 && dangling.length === 1) plot.removeChild(dangling[0]);
    }
    put(file.name, doc);
  }
  // Package entries are files. JSZip's remove() would also remove their contents.
  for (const path of Object.keys(zip.files)) if (zip.files[path].dir) delete zip.files[path];
  writeFileSync(output, await zip.generateAsync({type: "nodebuffer", compression: "DEFLATE"}), { flag: "wx" });
}

module.exports = save;
module.exports.report = report;
if (require.main === module) {
  const output = process.argv[2];
  if (!output) throw Error("Usage: node create.cjs OUTPUT.pptx");
  save(example(), output).catch(error => { console.error(error.message); process.exitCode = 1; });
}
