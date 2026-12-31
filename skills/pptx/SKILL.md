---
name: pptx
description: 创建、读取、编辑和检查 PowerPoint 演示文稿（.pptx、.potx），沿用母版、重排幻灯片、更新原生图表、提取讲者备注和预览页面。
license: MIT
---

# PowerPoint

## 按影响验证

只要求检查或预览时不改稿。预览只出图。[检查排版](#页面检查)时看指定页，未指定则查全稿。

从最新确认版另存。用户指定的验收范围优先，否则按首个符合项执行。

1. **[完整验证](#完整验收)**。新建或改版整稿、增删或重排页面、改分节、母版、主题、共享版式或页码规则，以及定稿或一次性交付整稿。
2. **局部验证**。改图表、换图、绘图、移动对象或有溢出风险时，只检查受影响页，含共享对象的全部引用页。
3. **小改**。无排版风险的独立修改（如改字、备注、字色），分散在多页也算小改。`spot.py` 保存时已回读核对，成功即交付，供用户马上看。无需再回读、预览或比对。

## 定位与修改

Bash 中 `S`、`T` 分别为技能目录和新建临时目录的绝对路径。`脚本.py` 代表 `"${py[@]}" "$S/scripts/脚本.py"`。

```bash
py=(uv run --isolated --frozen --no-build --no-python-downloads --project "$S" python -X utf8)
deck=("${py[@]}" "$S/scripts/deck.py")
spot=("${py[@]}" "$S/scripts/spot.py")
```

连续用 `spot.py` 改字时沿用页码、页内 ID 和最新文字。换稿、重排或经其他编辑器重存后重新定位。

`deck.py` 默认全稿，页码从 1 起。`--slides 3,8,12-14` 按原序去重。首行 JSON 为文稿信息，随后每页一行。缺信息时[按需选字段](references/edit.md#对象字段)。

- 找文字用 `deck.py input.pptx --slide 2 --fields name,text --has text`。找空框去掉 `--has text`，查表格将字段和筛选换成 `--fields rows --has rows`。
- 单页加 `--objects top` 看顶层，或 `--objects 7,12 --fields type,text,xywh,style` 查位置和格式。坐标用英寸，组内相对父组。
- 选对象或字段会省略备注，保留整页提示。只读备注用 `spot.py input.pptx --slide 2 --notes`。

`spot.py` 用 `--slide N` 加 `--shape ID` 或 `--notes`。表格再加 `--cell 行,列`。普通标题用 ID，唯一标题占位符才用 `--title`。多处用 [`--batch`](references/edit.md#文字与链接) 一次写入。下例替换唯一短语。

```bash
"${spot[@]}" input.pptx --slide 2 --shape 3 --text '原文' --replace '新文' -o revised.pptx
```

[套用模板](references/edit.md#沿用模板或借鉴风格)用 `deck.py input.pptx --template`，加 `--slide N` 查固定内容和占位符。只借风格用 `--style`，事实取自新材料。

`compose.py input.pptx revised.pptx --slides 3,1-2,3` 按给定顺序组稿，重复页会复制。支持 POTX。副本图表、内嵌数据和备注独立，母版与媒体共享。保持分节连续。

[原生绘图](references/drawing.md)可加图形、绑定连线或移动标签。[更新图表](references/edit.md#改图表)时同步内嵌数据。

## 默认风格

用户指定的风格或模板优先，其次沿用原稿。其余默认沉稳简洁，同页少用彩色。**文字用黑、灰、白，特殊强调才用红**，含图表、表头和链接。深底可用白字。表格用学术三线表。

- 页面标题和正文。Windows 中文用微软雅黑，英文和数字用 Arial，其次 Helvetica。Linux 或相应字体缺失时分别用思源黑体和 Nimbus Sans。
- 图内标注和表格。中文用宋体，英文与数字用 Times New Roman，含流程图、框图和数据图表。

## 新建

用 Node 22 和 PptxGenJS 建可编辑对象。按[示例](references/design.md#脚本)写 `"$T/build.cjs"`，引用 `create.cjs` 并调用 `save`。直接运行 `create.cjs` 仅生成样稿。

```bash
cp "$S"/package*.json "$S/scripts/create.cjs" "$T/"
npm ci --prefix "$T" --ignore-scripts --no-audit --no-fund
node "$T/build.cjs"
```

按内容自由构图。默认 16:9，模板沿用原尺寸。重复元素放母版，图表标明单位、期间与来源。图片等比缩放或裁切。坐标用英寸，字号用 pt，颜色用六位十六进制。

## 页面检查

```bash
"${deck[@]}" revised.pptx --slides 3,8,13 --check --summary --preview "$T/pages"
```

用 LibreOffice 和 pdftoppm 预览可信文件，每次用新目录。整稿去掉选页参数，隐藏页按页码另选。

- 查逐页 `review`，整稿另查首行 `structural`。`partial` 表示读取不全，对照 `supplement` 和原页。`--summary` 只精简输出，与对象筛选互斥。
- 即使没有提示，也要逐页看 `slide-N.png`，查缺字、截断、越界、对齐和遮挡，留意连线及端点压字。

发现问题时标明页码和位置，区分原有与新增问题。说明未确认项。只修授权范围，修后复查。

## 完整验收

- 核对页序并检查所有页面，含隐藏页和未改页。
- [比对改稿](references/edit.md#修改比对)。仅用 `spot.py` 时，对原稿传入全部修改参数，将 `-o` 换成 `--verify`。其他同源稿用 `roundtrip.py 原稿.pptx 结果.pptx`。
- 手改 XML、含内嵌工作簿或复杂对象时用 `validate_pptx.py 结果.pptx --final` 做[结构检查](references/edit.md#结构检查)。指定合计见[表格验算](references/edit.md#表格验算)。
- 跨机或疑似缺字时查[字体](references/edit.md#字体检查)。要求 PowerPoint 兼容验收时做[原生重存检查](references/edit.md#原生重存检查)，另核内嵌表。日常小改不启动 Office。
