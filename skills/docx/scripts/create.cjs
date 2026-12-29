// Copy into the build directory and replace the example content before delivery.
const { writeFileSync } = require("node:fs");
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, Footer, AlignmentType,
  PageNumber, Table, TableRow, TableCell, TableLayoutType, WidthType, BorderStyle,
} = require("docx");

const output = process.argv[2];
if (!output) throw Error("Usage: node create.cjs OUTPUT.docx");
const title = "季度服務回顧";
const font = { ascii: "Calibri", hAnsi: "Calibri", eastAsia: "Noto Sans CJK TC" };
const page = { width: 11906, height: 16838 }; // A4 in twips
const margin = { left: 1417, right: 1417, top: 1300, bottom: 1300 };
const width = page.width - margin.left - margin.right;
const columns = [3200, 2900, width - 6100];
// Word line widths are measured in eighths of a point.
const none = { style: BorderStyle.NIL };
const outer = { style: BorderStyle.SINGLE, size: 12, color: "000000" };
const divider = { style: BorderStyle.SINGLE, size: 6, color: "000000" };
const headerRows = 1;
const rows = [
  ["服務項目", "本季完成", "較上季"],
  ["初次諮詢", "240 件", "+12 件"],
  ["後續追蹤", "180 件", "+25 件"],
];

const table = new Table({
  width: { size: width, type: WidthType.DXA },
  layout: TableLayoutType.FIXED, columnWidths: columns,
  borders: { top: outer, bottom: outer, left: none, right: none,
    insideVertical: none, insideHorizontal: none },
  margins: { top: 115, bottom: 115, left: 140, right: 140 },
  rows: rows.map((row, i) => new TableRow({
    tableHeader: i < headerRows, cantSplit: true,
    children: row.map((text, j) => new TableCell({
      width: { type: WidthType.DXA, size: columns[j] },
      borders: i + 1 === headerRows && headerRows < rows.length ? { bottom: divider } : undefined,
      children: [new Paragraph({
        alignment: j ? AlignmentType.RIGHT : AlignmentType.LEFT,
        spacing: { after: 0 },
        children: [new TextRun({ text, color: "000000" })],
      })],
    })),
  })),
});
const doc = new Document({
  creator: "", title,
  styles: { default: {
    document: { run: { font, size: 23, color: "19343A" },
      paragraph: { spacing: { line: 340, after: 180 } } },
    title: { run: { font, size: 46, bold: true, color: "173B42" },
      paragraph: { spacing: { after: 360 } } },
    heading1: { run: { font, size: 31, bold: true, color: "076B60" },
      paragraph: { spacing: { before: 360, after: 160 }, keepNext: true } },
  } },
  sections: [{
    properties: { page: { size: page, margin } },
    footers: { default: new Footer({ children: [new Paragraph({
      alignment: AlignmentType.RIGHT,
      children: [new TextRun({ size: 18, color: "526D74", children: [
        PageNumber.CURRENT, " / ", PageNumber.TOTAL_PAGES,
      ] })],
    })] }) },
    children: [
      new Paragraph({ text: title, heading: HeadingLevel.TITLE }),
      new Paragraph("本季共完成 420 件服務，比上季增加 37 件，其中 25 件來自後續追蹤。"),
      new Paragraph({ text: "各項服務量", heading: HeadingLevel.HEADING_1 }),
      table,
    ],
  }],
});
Packer.toBuffer(doc).then(data => writeFileSync(output, data, { flag: "wx" }));
