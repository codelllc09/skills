---
name: pptx
description: 创建、读取、编辑和检查 PowerPoint 演示文稿（.pptx、.potx），沿用母版、重排幻灯片、更新原生图表、提取讲者备注和预览页面。
license: MIT
---

# PowerPoint

## 按影响验证

按影响范围分级，保留原件。明确指定的独立修改即使分散在多页，未要求定稿也按小改处理。

- **小改，用户马上看**。改字号、颜色、短语或备注，只核对目标和相邻对象。用 `spot.py` 单改或 `--batch` 一次写入并回读改动部件。无溢出风险就返回，不再解包、预览或整稿检查。
- **局部可能溢出**。长标题、图片替换、图表标签变长，只查改动页，如 `deck.py revised.pptx --slides 3,8,13,19,26 --check --preview "$T/pages"`。有遮挡、越界或共享资源才扩大检查。
- **完整验证**。新建整套、全稿改版、重排分节、改公共样式或页码规则、定稿及一次性交付，按文末验收。改母版、主题、公共版式要覆盖全部引用页。

## 定位与修改

Bash 中 `S` 是本技能目录，`T` 是本次新建的临时目录。自定义脚本和预览放 `T`。

```bash
py=(uv run --isolated --frozen --no-build --no-python-downloads --project "$S" python -X utf8)
deck=("${py[@]}" "$S/scripts/deck.py")
"${deck[@]}" input.pptx --slide 2
"${py[@]}" "$S/scripts/spot.py" input.pptx --slide 2 --shape 3 --size 24 --bold -o revised.pptx
```

按演示顺序从 1 编号，默认列全部。`--slide 2` 查单页，`--slides 3,8,12-14` 按原顺序去重，指定的隐藏页也会预览。首行 JSON 是文稿信息，之后每页一行，含对象 ID、文字、表格、图表和备注。`xywh` 用英寸，组内为局部坐标。用 `placeholder_type` 区分标题和正文。

`spot.py` 修改后回读直接格式，不传修改参数和 `-o` 则只读。用 `--title` 或 `--notes` 代替 `--shape` 选择标题或已有备注，表格加 `--cell 2,3`。用 `--text '原文'` 限定唯一短语，可跨 run，加 `--replace '新文'` 或 `--color 585858`。多处修改见[文字与链接](references/edit.md#文字与链接)。确需看单页时用 `"${deck[@]}" revised.pptx --slide 2 --preview "$T/page"`。

用户要确认“只改了这些”时，重用原参数，把 `-o` 换成 `--verify` [核对修改范围](references/edit.md#修改比对)。比较同稿两个版本用 `roundtrip.py`。

按[现有模板组稿](references/edit.md#沿用模板或借鉴风格)，用 `"${deck[@]}" input.pptx --template` 查母版和版式，加 `--slide N` 看继承的固定内容和占位符。只借风格用 `--style`，事实取自新材料。

选页、换序、复制用 `"${py[@]}" "$S/scripts/compose.py" input.pptx revised.pptx --slides 3,1-2,3`。支持 POTX 输入。副本图表、内嵌数据和备注独立，母版与媒体共享。保持分节连续。

查压线用 `"${deck[@]}" input.pptx --slide 2 --check --preview "$T/before"`。预览目录由命令新建。有提示时退出码为 1，读 `review` 中的连线和对象 ID，看改动页，用 `connector` 核对去向。

流程图和框图按内容自由设计。用[原生绘图](references/drawing.md)加图形、绑定两端或挪开独立标签。新建或改稿时，选定区域内的对齐、等距和换行可交给[局部排布](references/drawing.md#局部排布)。只移位时把 `{"moves":[[8,4.2,3.1]]}`（对象 ID、新左上角 x、y）写入 `"$T/move.json"`，用 `"${py[@]}" "$S/scripts/draw.py" input.pptx "$T/move.json" --slide 2 -o revised.pptx`。

## 默认风格

保留原有样式。用户指定风格或模板时按要求设计。其余新稿和局部新增内容默认严肃、沉稳、简洁。**文字用黑、灰、白，特殊强调才用红**，包括图内标签、表头和链接。浅底用深字，深底可用白字。用填充、线条和留白区分类别，同页少用彩色。表格默认学术三线表。

页面标题和正文在 Windows 上中文首选微软雅黑，英文与数字首选 Arial，其次 Helvetica。Linux 或相应字体缺失时，中文用思源黑体，英文与数字用 Nimbus Sans。表格、结构图、流程图、框图和数据图表内，中文用宋体，英文与数字用 Times New Roman。

## 新建

用 Node 22 和 PptxGenJS 建可编辑对象。按内容自由构图，[示例](scripts/create.cjs)只演示用法。默认稿可用[默认版式](references/design.md#默认版式)的 `save.report()`，指定风格可自行建稿。两者都用 `await save(deck, "deck.pptx")` 保存。

```bash
cp "$S"/package*.json "$S/scripts/create.cjs" "$S/scripts/layout.mjs" "$T/"
npm ci --prefix "$T" --ignore-scripts --no-audit --no-fund
node "$T/create.cjs" deck.pptx
```

新稿默认 16:9，模板沿用原尺寸。重复元素放母版，图表标明单位、期间与来源，保留可编辑数据。图片等比缩放或裁切。坐标用英寸，字号用 pt，颜色用六位十六进制。

## 完整验收

```bash
"${deck[@]}" deck.pptx --check --preview "$T/preview"
```

- `--check` 查越界、遮挡、占位文字、图片几何、母版主题、分节、图表轴与标签、缓存和内嵌表。`partial` 列出未完整读取的对象，需看原页。`supplement` 提供兼容分支文字、公式片段、SmartArt 节点和嵌入类型。核对指定合计用[表格验算](references/edit.md#表格验算)。
- `--preview` 用 LibreOffice 和 pdftoppm 渲染可信文件。公式等需原生保真时，可加 [`--powerpoint DIR`](references/edit.md#原生重存检查) 使用同稿原生导出。先看 `overview-*.png`，再逐页看 `slide-*.png` 的缺字、溢出、遮挡、对齐和标签。隐藏页另查。
- 跨机播放或疑似缺字时用[字体检查](references/edit.md#字体检查)，可对照播放端字体清单或同稿导出的 PDF。
- 核对顺序、备注、图表数值和未修改页。改 XML、交付含内嵌工作簿或复杂对象的文件时用 `validate_pptx.py --final` 做[结构检查](references/edit.md#结构检查)。修正后复核受影响范围，缺少渲染条件时说明局限。
- 指定 Microsoft PowerPoint 兼容验收时，对可信副本做[原生重存检查](references/edit.md#原生重存检查)，另核内嵌表。日常小改不启动 Office。
