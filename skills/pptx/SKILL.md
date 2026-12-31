---
name: pptx
description: 创建、读取、编辑和检查 PowerPoint 演示文稿（.pptx、.potx），沿用母版、重排幻灯片、更新原生图表、提取讲者备注和预览页面。
license: MIT
---

# PowerPoint

## 按影响验证

保留原件，另存新文件。按本轮要求验收，多页独立修改仍可算小改。

- **小改**。改短语、备注、颜色或字号，多处先定位再用 [`--batch`](references/edit.md#文字与链接) 一次写入。`spot.py` 保存时已回读并核对改动部件。无排版风险且本轮未要求另验，写入成功即交付，供用户马上看。无需再回读、预览或比对。
- **局部有风险**。文字变长、字号增大、空间紧张或换图，只查改动页，如 `deck.py revised.pptx --slides 3,8,13,19,26 --check --summary --preview "$T/pages"`。有遮挡、越界或共享资源才扩大检查。
- **完整验证**。新建整套、全稿改版、重排分节、改公共样式或页码规则、定稿及一次性交付，按文末验收。改母版、主题、公共版式要覆盖全部引用页。

## 定位与修改

Bash 中 `S` 为技能目录，`T` 为本次脚本和预览新建的临时目录。

```bash
py=(uv run --isolated --frozen --no-build --no-python-downloads --project "$S" python -X utf8)
deck=("${py[@]}" "$S/scripts/deck.py")
"${py[@]}" "$S/scripts/spot.py" input.pptx --slide 2 --shape 3 --size 24 --bold -o revised.pptx
```

同稿仅用 `spot.py` 连续改字，沿用已确认的页码、ID 和最新文字。缺信息时才用 `deck.py` [按需选字段](references/edit.md#对象字段)。

- 找标题、标签或跨组文字，用 `"${deck[@]}" input.pptx --slide 2 --fields name,text --has text`。保留 ID 和父组。找空框时去掉 `--has text`，表格文字用 `--fields rows --has rows`。
- 单页只看顶层加 `--objects top`。需查位置或直接格式时用 `--objects 7,12 --fields text,xywh,style`。选组展开全组。
- 需要完整对象和备注时，直接读整页。

`deck.py` 默认全稿，页码从 1 起。`--slides 3,8,12-14` 按原顺序去重，指定的隐藏页也会预览。首行 JSON 为文稿信息，随后每页一行。`xywh` 用英寸，组内为局部坐标。只看检查或预览结果用 `--summary`，与对象筛选互斥。精简输出省略备注，保留整页提示，检查仍需 `--check`。

`spot.py` 用 `--shape ID` 选单个对象，含普通标题文本框。仅确认唯一标题占位符（`placeholder_type` 为 `title` 或 `ctrTitle`）后用 `--title`。表格加 `--cell 2,3`，已有备注用 `--notes`。只读时省略修改参数和 `-o`。修改时用 `--text '原文'` 限定唯一短语，可跨 run，加 `--replace '新文'` 或 `--color 585858`。

按[现有模板组稿](references/edit.md#沿用模板或借鉴风格)，用 `"${deck[@]}" input.pptx --template` 查母版和版式，加 `--slide N` 看继承的固定内容和占位符。只借风格用 `--style`，事实取自新材料。

选页、换序、复制用 `"${py[@]}" "$S/scripts/compose.py" input.pptx revised.pptx --slides 3,1-2,3`。支持 POTX 输入。副本图表、内嵌数据和备注独立，母版与媒体共享。保持分节连续。

流程图和框图自由构图。用[原生绘图](references/drawing.md)加图形、绑定连线或移动标签。查压线时预览加 `--check`，按 `review` 的 ID 读 `connector` 核对去向。移动独立标签时把 `{"moves":[[8,4.2,3.1]]}`（对象 ID、新左上角 x、y）写入 `"$T/move.json"`，用 `"${py[@]}" "$S/scripts/draw.py" input.pptx "$T/move.json" --slide 2 -o revised.pptx`。

## 默认风格

保留原有样式。用户指定风格或模板时按要求设计。其余新稿和局部新增内容默认严肃、沉稳、简洁。**文字用黑、灰、白，特殊强调才用红**，包括图内标签、表头和链接。浅底用深字，深底可用白字。用填充、线条和留白区分类别，同页少用彩色。表格默认学术三线表。

页面标题和正文在 Windows 上中文首选微软雅黑，英文与数字首选 Arial，其次 Helvetica。Linux 或相应字体缺失时，中文用思源黑体，英文与数字用 Nimbus Sans。表格、结构图、流程图、框图和数据图表内，中文用宋体，英文与数字用 Times New Roman。

## 新建

用 Node 22 和 PptxGenJS 建可编辑对象。按内容自由构图，[示例](scripts/create.cjs)只演示用法。默认稿可用[默认版式](references/design.md#默认版式)的 `save.report()`，指定风格可自行建稿。两者都用 `await save(deck, "deck.pptx")` 保存。

```bash
cp "$S"/package*.json "$S/scripts/create.cjs" "$T/"
npm ci --prefix "$T" --ignore-scripts --no-audit --no-fund
node "$T/create.cjs" deck.pptx
```

新稿默认 16:9，模板沿用原尺寸。重复元素放母版，图表标明单位、期间与来源，保留可编辑数据。图片等比缩放或裁切。坐标用英寸，字号用 pt，颜色用六位十六进制。

## 完整验收

```bash
"${deck[@]}" deck.pptx --check --summary --preview "$T/preview"
```

- `--check` 查越界、遮挡、占位文字、图片几何、母版主题、分节、图表轴与标签、缓存和内嵌表。退出码 1 时查报错、`structural` 和 `review`。`partial` 列出未完整读取的对象，需看原页。`supplement` 提供兼容分支文字、公式片段、SmartArt 节点和嵌入类型。指定合计见[表格验算](references/edit.md#表格验算)。
- `--preview` 用 LibreOffice 和 pdftoppm 将可信文件渲染到新目录。公式等需原生保真时，可加 [`--powerpoint DIR`](references/edit.md#原生重存检查) 使用同稿原生导出。仅指定一页时直接看 `slide-N.png`。多页先看 `overview-*.png`，再逐页查缺字、溢出、遮挡、对齐和连线压字。隐藏页另查。
- 按计划[核对修改范围](references/edit.md#修改比对)，用原稿及全部修改参数，将 `-o 结果.pptx` 换成 `--verify 结果.pptx`。无计划或需差异明细时用 `roundtrip.py 原稿.pptx 结果.pptx`。
- 跨机播放或疑似缺字时用[字体检查](references/edit.md#字体检查)，可对照播放端字体清单或同稿导出的 PDF。
- 核对顺序和未修改页。单查已有备注用 `spot.py 文件.pptx --slide N --notes`，图表数值按需读相应对象。改 XML、交付含内嵌工作簿或复杂对象的文件时用 `validate_pptx.py --final` 做[结构检查](references/edit.md#结构检查)。修正后复核受影响范围，缺少渲染条件时说明局限。
- 指定 Microsoft PowerPoint 兼容验收时，对可信副本做[原生重存检查](references/edit.md#原生重存检查)，另核内嵌表。日常小改不启动 Office。
