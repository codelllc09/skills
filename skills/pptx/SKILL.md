---
name: pptx
description: 创建、读取、编辑和检查 PowerPoint 演示文稿（.pptx、.potx），沿用母版、重排幻灯片、更新原生图表、提取讲者备注和预览页面。
license: MIT
---

# PowerPoint

## 按影响验证

只点一两处、影响局部且未要求定稿，默认按小改处理，无需追问。保留原件。

- **小改，用户马上看**。改一页的字号、颜色、几处字或备注，保存后只回读该页目标和相邻对象。符合要求即返回，跳过整套渲染、缩略图总览和长报告。
- **局部可能溢出**。长标题、图片替换、图表标签变长，先看改动页。有遮挡、越界或共享资源才扩大检查。
- **完整验证**。全稿改版、批量任务、新建整套、定稿或一次性交付，按文末验收。改一个母版、主题、公共版式也要覆盖全部引用页。

## 定位与修改

Bash 中 `S` 是本技能目录，`T` 是本次新建的临时目录。自定义脚本和预览放 `T`。

```bash
py=(uv run --isolated --frozen --no-build --no-python-downloads --project "$S" python -X utf8)
deck=("${py[@]}" "$S/scripts/deck.py")
"${deck[@]}" input.pptx --slide 2
"${py[@]}" "$S/scripts/spot.py" input.pptx --slide 2 --shape 3 --size 24 --bold -o revised.pptx
```

按演示顺序从 1 编号。省略 `--slide` 列全部。JSON 包含尺寸、版式、隐藏状态、对象 ID、文字、表格、图表和备注。`xywh` 用英寸，组内为局部坐标。用 `placeholder_type` 区分标题和正文，不能只看索引。

`spot.py` 修改后回读直接格式，不传修改参数和 `-o` 则只读。用 `--title` 或 `--notes` 代替 `--shape` 选择标题或已有备注，表格加 `--cell 2,3`。用 `--text '原文'` 限定唯一短语，可跨 run，加 `--replace '新文'` 或 `--color 585858`。多处修改见[文字与链接](references/edit.md#文字与链接)。确需看单页时用 `"${deck[@]}" revised.pptx --slide 2 --preview "$T/page"`。

选页、换序、复制用 `"${py[@]}" "$S/scripts/compose.py" input.pptx revised.pptx --slides 3,1-2,3`。支持 POTX 输入。复制页的图表、内嵌数据与备注各自独立，母版与媒体共享。带分节的稿件须保持每节连续。

## 新建

未指定风格时，默认严肃、沉稳、简洁。文字只用黑、灰，特殊强调才用红，链接和图表标签也遵守。同页少用彩色。图形和图表按内容设计，文字配色不限制背景、填充和线条。表格默认用学术三线表。用户指定活泼、清新等风格时按其要求设计。指定模板按模板，修改旧稿沿用原稿。

页面标题和正文在 Windows 上中文首选微软雅黑，英文与数字首选 Arial，其次 Helvetica。Linux 或相应字体缺失时，中文用思源黑体，英文与数字用 Nimbus Sans。表格、结构图、流程图、框图和数据图表内，中文用宋体，英文与数字用 Times New Roman。

用 Node 22 和 PptxGenJS 建可编辑对象。将[示例](scripts/create.cjs)复制到空目录，替换数据、标题、注脚和备注。默认稿用[默认版式](references/design.md#默认版式)的 `save.report()`，指定风格可自行建稿。两者都用 `await save(deck, "deck.pptx")` 保存。

```bash
cp "$S"/package*.json "$S/scripts/create.cjs" "$T/"
npm ci --prefix "$T" --ignore-scripts --no-audit --no-fund
node "$T/create.cjs" deck.pptx
```

新稿默认 16:9，模板沿用原尺寸。重复元素放母版，图表标明单位、期间与来源，保留可编辑数据。图片等比缩放或裁切。坐标用英寸，字号用 pt，颜色用六位十六进制。

流程图和框图按内容自由设计。可用[原生绘图](references/drawing.md)按坐标加图形，也可只连接已有节点。需要拖动时绑定两端，用 `deck.py` 的 `connector` 核对。

## 完整验收

```bash
"${deck[@]}" deck.pptx --check --preview "$T/preview"
```

- `--check` 查越界、遮挡、占位文字、图片几何、母版主题、分节、图表轴与标签、缓存和内嵌表。`partial` 列出未完整读取的对象，需看原页。`supplement` 提供兼容分支文字、公式片段、SmartArt 节点和嵌入类型。核对指定合计用[表格验算](references/edit.md#表格验算)。
- `--preview` 用 LibreOffice 和 pdftoppm 渲染可信文件。先看 `overview-*.png`，再逐页看 `slide-*.png` 的缺字、溢出、遮挡、对齐和标签。隐藏页另查。
- 跨机播放或疑似缺字时用[字体检查](references/edit.md#字体检查)，可对照播放端字体清单或同稿导出的 PDF。
- 核对顺序、备注、图表数值和未修改页。改 XML 或交付复杂文件时做[结构检查](references/edit.md#结构检查)。修正后复核受影响范围，缺少渲染条件时说明局限。
- 指定 Microsoft PowerPoint 兼容验收时，对可信副本做[原生重存检查](references/edit.md#原生重存检查)，另核内嵌表。日常小改不启动 Office。
