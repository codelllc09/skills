---
name: pptx
description: 创建、读取、编辑和检查 PowerPoint 演示文稿（.pptx、.potx），沿用母版、重排幻灯片、更新原生图表、提取讲者备注和预览页面。
license: MIT
---

# PowerPoint

## 按影响选择验证范围

用户只要预览时，导出图片即可。只要求检查排版时，按“页面检查”查看指定页，未指定则查全稿。两种情况都不改稿。

改稿时，基于用户最近确认的版本另存新文件。用户未指定验收范围时，按顺序选第一条符合的做法。

1. **完整验证**。新建或改版整稿、增删或重排页面、修改分节、母版、主题、共享版式或页码规则时，按“完整验收”处理。定稿或一次性交付整稿也一样。
2. **局部验证**。改图表、换图、绘图、移动对象或文字可能溢出时，按“页面检查”只查受影响的页面。若改了共享对象，检查所有引用它的页面。
3. **小改**。改字、改备注或改字色，只要各处独立且没有排版风险，分散在多页也算小改。`spot.py` 保存时已回读核对，成功后即可交付，让用户马上看。无需再回读、预览或比对。

## 定位与修改

普通小改直接用下方命令。需要更多细节时，按任务选读。

- [编辑说明](references/edit.md)讲怎么选对象和字段、批量改字、加链接、套用模板或更新图表。
- [验证说明](references/validation.md)讲怎么比对版本、检查字体、验算表格、排查文件结构问题或用 PowerPoint 验收。

在 Bash 中，用绝对路径设置技能目录 `S` 和新建的临时目录 `T`。下文用 `脚本.py` 代指 `"${py[@]}" "$S/scripts/脚本.py"`。

```bash
py=(uv run --isolated --frozen --no-build --no-python-downloads --project "$S" python -X utf8)
deck=("${py[@]}" "$S/scripts/deck.py")
spot=("${py[@]}" "$S/scripts/spot.py")
```

连续用 `spot.py` 改字时，沿用已知页码和页内对象 ID，用最新文字匹配。换稿、重排或经其他编辑器另存后，重新定位。

`deck.py` 默认读取全稿。页码从 1 开始，包含隐藏页。`--slides 3,8,12-14` 按原序读取，重复页只读一次。首行 JSON 是文稿信息，随后每页一行。

- 找文字用 `deck.py input.pptx --slide 2 --fields name,text --has text`。找空框时去掉 `--has text`。查表格时改用 `--fields rows --has rows`。
- 只查一页时，加 `--objects top` 看顶层对象，或加 `--objects 7,12 --fields type,text,xywh,style` 查指定对象的位置和格式。坐标用英寸，组内坐标相对父组。
- 筛选对象或字段时会省略备注，但保留整页的检查提示。只读备注用 `spot.py input.pptx --slide 2 --notes`。

用 `spot.py` 改一处时，先用 `--slide N` 选页，再用 `--shape ID` 选对象或 `--notes` 选备注。表格加 `--cell 行,列`，行列从 1 开始。页面上只有一个顶层标题占位符时，才能用 `--title` 选它。用普通文本框做的标题仍按 ID 选。改多处时，把各处的参数写进 `edits.json`，用 `--batch edits.json` 一次修改。

下面把第 2 页对象 3 中唯一的“原文”替换为“新文”。

```bash
"${spot[@]}" input.pptx --slide 2 --shape 3 --text '原文' --replace '新文' -o revised.pptx
```

套用模板时用 `deck.py input.pptx --template`，加 `--slide N` 查固定内容和占位符。只借用风格时用 `--style`，事实和数据取自新材料。

`compose.py input.pptx revised.pptx --slides 2,1,2` 按第 2、1、2 页的顺序组稿。也支持 POTX。重复页的图表、内嵌数据和备注各自独立，母版和媒体仍共享。同一节的页面须保持连续。

添加图形、绑定连线或移动标签时，参考[原生绘图](references/drawing.md)。更新图表时同步更新内嵌数据。

## 风格

优先按用户指定的风格或模板设计。无特殊要求时，改稿和续页沿用原稿，仅新建时读取并采用[默认风格](references/default-design.md)。

## 新建

用 Node 22 和 PptxGenJS 在 `"$T/build.cjs"` 中创建可编辑对象。用 `const save = require("./create.cjs")` 引入保存函数，最后调用 `await save(deck, "report.pptx")`。直接运行 `create.cjs` 仅生成样稿。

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

用 LibreOffice 和 pdftoppm 预览可信文件。每次输出到新目录。预览整稿时去掉选页参数，隐藏页需另按页码指定。

- 看每页的 `review`，检查整稿时还要看首行的 `structural`。`partial` 表示有内容未完整读出，用 `supplement` 对照原页。`--summary` 只精简输出，不能与对象或字段筛选合用。
- 即使没有提示，也要逐页看 `slide-N.png`，检查缺字、截断、越界、对齐和遮挡，留意连线及端点是否压住文字。

报告问题时写明页码、位置，区分原有问题和新增问题。无法确认的地方要说明。只修用户授权的内容，修后复查。

## 完整验收

核对页序并检查所有页面，包括隐藏页和未改页。

- 有原稿时才比对版本。一般用 `roundtrip.py 原稿.pptx 结果.pptx`。若只用过 `spot.py` 且知道全部修改参数，则沿用原参数，把 `-o 结果.pptx` 换成 `--verify 结果.pptx` 即可。
- 手动改过 XML，或文件含内嵌工作簿、复杂对象时，运行 `validate_pptx.py 结果.pptx --final`。
- 换电脑播放或怀疑缺字时检查字体。用户要求用 PowerPoint 验收时，测试打开、另存和重开，并核对内嵌工作簿的数据。日常小改不启动 Office。
