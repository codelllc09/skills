---
name: pptx
description: 创建、读取、编辑和检查 PowerPoint 演示文稿（.pptx、.potx），沿用母版、重排幻灯片、更新原生图表、提取讲者备注和预览页面。
license: MIT
---

# PowerPoint

## 按影响验证

只要求检查时不改稿。只要预览就出图。要求检查排版时按[页面检查](#页面检查)复核指定页，未指定页时查全稿。

编辑时基于最新确认版另存。用户指定的验收范围优先，否则按以下首个符合项执行。

1. **完整验证**。新建整稿、全稿改版、增删或重排页面、调整分节、改母版、主题、共享版式或页码规则，按文末验收。用户要求定稿或一次性交付整稿时也适用。
2. **局部验证**。改图表、换图、绘图、移动对象或有溢出风险（如标题变长、字号增大）时，只对受影响页做[页面检查](#页面检查)。共享对象要覆盖全部引用页。
3. **小改**。无排版风险的独立修改（如等长改字、改备注或字色），分散在多页也算小改。`spot.py` 保存时已回读核对改动部件。成功即交付，供用户马上看。未要求另验时不追加回读、预览或比对。

## 定位与修改

Bash 中 `S` 为技能目录，`T` 为新建的临时目录，均用绝对路径。`脚本.py` 代表 `"${py[@]}" "$S/scripts/脚本.py"`。示例文件名、页码和 ID 按实际替换。

```bash
py=(uv run --isolated --frozen --no-build --no-python-downloads --project "$S" python -X utf8)
deck=("${py[@]}" "$S/scripts/deck.py")
spot=("${py[@]}" "$S/scripts/spot.py")
```

仅用 `spot.py` 连续改字时沿用页码、页内 ID 和最新文字。换稿、重排或经其他编辑器重存后重新定位。缺信息时[按需选字段](references/edit.md#对象字段)。

- 查标题、标签或组内文字用 `"${deck[@]}" input.pptx --slide 2 --fields name,text --has text`。找空框去掉 `--has text`，查表格把字段和筛选改为 `--fields rows --has rows`。
- 只看顶层用 `--slide 2 --objects top`。需要位置或格式才用 `--slide 2 --objects 7,12 --fields type,text,xywh,style`。坐标单位为英寸，组内相对父组。
- 只读已有备注用 `"${spot[@]}" input.pptx --slide 2 --notes`。整页对象和备注一起读用 `"${deck[@]}" input.pptx --slide 2`。

`deck.py` 默认全稿，页码从 1 起。首行 JSON 为文稿信息，随后每页一行。`--slides 3,8,12-14` 按原稿顺序去重。选对象或字段会省略备注，保留整页提示。

`spot.py` 用 `--slide N` 加 `--shape ID`（表格再加 `--cell 行,列`）或 `--notes`。普通标题用 ID。确认本页只有一个标题占位符，才可用 `--title` 选它。多处先找齐，用 [`--batch`](references/edit.md#文字与链接) 一次写入。下例替换对象内的唯一短语。

```bash
"${spot[@]}" input.pptx --slide 2 --shape 3 --text '原文' --replace '新文' -o revised.pptx
```

按[现有模板组稿](references/edit.md#沿用模板或借鉴风格)，用 `deck.py input.pptx --template` 查母版和版式，加 `--slide N` 看固定内容和占位符。只借风格用 `--style`，事实取自新材料。

选页、换序、复制用 `compose.py input.pptx revised.pptx --slides 3,1-2,3`，按给定顺序输出，重复页会复制。支持 POTX 输入。副本图表、内嵌数据和备注独立，母版与媒体共享。保持分节连续。

流程图和框图自由构图。用[原生绘图](references/drawing.md)加图形、绑定连线或移动标签。改图表数值见[改图表](references/edit.md#改图表)。

## 默认风格

用户指定的风格或模板优先，其次沿用原稿。两者都没有时才用下列默认值。

严肃、沉稳、简洁。**文字用黑、灰、白，特殊强调才用红**，包括图内标签、表头和链接。浅底用深字，深底可用白字。用填充、线条和留白区分类别，同页少用彩色。表格默认学术三线表。

页面标题和正文在 Windows 上中文首选微软雅黑，英文与数字首选 Arial，其次 Helvetica。Linux 或相应字体缺失时，中文用思源黑体，英文与数字用 Nimbus Sans。表格、结构图、流程图、框图和数据图表内，中文用宋体，英文与数字用 Times New Roman。

## 新建

用 Node 22 和 PptxGenJS 建可编辑对象。把成稿脚本写为 `"$T/build.cjs"`，按[示例](references/design.md#脚本)引用 `create.cjs`，用 `await save(deck, "report.pptx")` 保存。直接运行 `create.cjs` 仅生成样稿。

```bash
cp "$S"/package*.json "$S/scripts/create.cjs" "$T/"
npm ci --prefix "$T" --ignore-scripts --no-audit --no-fund
node "$T/build.cjs"
```

按内容自由构图。新稿默认 16:9，模板沿用原尺寸。重复元素放母版，图表标明单位、期间与来源，保留可编辑数据。图片等比缩放或裁切。坐标用英寸，字号用 pt，颜色用六位十六进制。

## 页面检查

局部检查选受影响页，如 `"${deck[@]}" revised.pptx --slides 3,8,13 --check --summary --preview "$T/pages"`。整稿不加选页参数，默认只渲染可见页，隐藏页按页码另选。预览用 LibreOffice 和 pdftoppm，仅处理可信文件，每次指定新目录。

1. 用 `--check` 查逐页 `review`，整稿另查首行 `structural`。`partial` 标明读取不全的对象，结合 `supplement` 核对原页。`--summary` 只精简输出，与对象筛选互斥。
2. **单页和多页都要逐张打开 `slide-N.png`**，查缺字、截断、越界、遮挡和对齐。多页可先看总览 `overview-*.png`。只指定一页时无总览。
3. **有连线就逐条从起点看到终点**。即使 `review` 为空，也要查线段、折点和箭头是否压住文字或符号，尤其看两端节点内部和圆内单字。看不清时放大局部。

整页验收也查未改区域。报告问题时注明页码和位置。对照原稿区分已有与新增，无法判断就注明。只查局部、渲染失败或证据不足时说明范围和未确认项。只修授权范围内的问题，修后复查。

## 完整验收

```bash
"${deck[@]}" report.pptx --check --summary --preview "$T/preview"
```

- 核对页序，按上方步骤检查每页，含未改页和隐藏页。整稿 `--check` 另查母版、主题和分节。
- 改稿时[核对修改范围](references/edit.md#修改比对)。仅用 `spot.py` 时，原稿加全部修改参数，用 `--verify 结果.pptx` 替代 `-o 结果.pptx`。其他同源版本或需差异明细时用 `roundtrip.py 原稿.pptx 结果.pptx`。
- 手改 XML、含内嵌工作簿或复杂对象时用 `validate_pptx.py 结果.pptx --final` 做[结构检查](references/edit.md#结构检查)。指定合计见[表格验算](references/edit.md#表格验算)。
- 跨机播放或疑似缺字时做[字体检查](references/edit.md#字体检查)。确认公式等的原生显示可用 `--powerpoint DIR`。要求 PowerPoint 兼容验收时做[原生重存检查](references/edit.md#原生重存检查)，另核内嵌表。日常小改不启动 Office。
