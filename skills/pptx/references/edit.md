# 模板与图表

页码按当前文件顺序从 1 起，含隐藏页，与页脚显示的编号无关。查内容用 `deck.py`，`--slides 2,1,2` 只读第 1、2 页各一次。组稿用 `compose.py input.potx output.pptx`，默认保留所有页面和原尺寸。加 `--slides 2,1,2` 会依次输出第 2、1、2 页，未选页不进入新稿。普通分节随页移动，副本留在原节，整节删页时移除该节。拆散同一节、空节重排、自定义放映、批注、签名或指向删页的链接交给原生编辑器。

遇到重复页清单、无法识别的页条目或不唯一的页关系，停止按序号编辑，保留原件。母版或版式引用报错时，用 `validate_pptx.py` 核对编号、版式所属母版及反向关系，不要靠删除部件强行通过。

## 沿用模板或借鉴风格

- 沿用原稿。用 `deck.py input.pptx --template` 按母版和版式部件 `part` 找示例页，勿只看同名版式。`slides: []` 表示该版式没有示例页。按内容选页、复制、填入新材料，保留原有标识和版心。确认旧日期、署名、数据和备注是否应当保留。
- 另有来源表时，用模板定版式，按来源表核对 `objects[].rows` 的表头、列序、单位和数值。保留上下限及零值，未经要求不合列、不加计算列。后续只改文案时沿用已确认的表格和口径。
- 删页会保留模板。`compose.py` 的 `review_unused_layouts` 列出本次失去全部示例页但仍保留的版式。对外发布前复查整稿 `--template`、备注和嵌入材料。需隔离旧内容时只借风格另建新稿。
- 加 `--slide N` 查该页固定文字和图片 `fixed`、背景图 `background_images`、版式占位符 `slots`。按 `idx` 对应页内 `slide_ids`，`xywh` 是版式位置。`slide_only` 是未匹配版式的页内占位符。遇到 `ambiguous` 不猜对应关系。用普通 `--slide N` 核对位置与内容。母版和版式的 ID 不能直接交给 `spot.py`。仅改一页时不要改共享部件。
- 仅借风格。用 `--style` 查主题和母版一级默认样式 `defaults`，不带文案和备注。可加 `--slide N`，默认略过隐藏页。`direct` 按声明统计字体、字号及纯色 RGB，每层只计一次，每类最多八项。版式占位符和原生图表内部样式另核。
- `--template` 与 `--style` 二选一，均不与 `--slides`、检查或预览合用。单页按隐藏标记过滤固定对象。占位提示、图片里的字、最终配色和遮挡需看实际页面。

所选版式没有示例页时，从 `--template` 输出复制该版式的 `part` 到 shell 变量 `part`。用 `--layout` 查该版式，勿加 `--slide`。下例从 POTX 建副本。若用 PPTX，第一行换成实际文件名，第二行改为 `cp input.pptx "$T/base.pptx"`。

```bash
"${deck[@]}" input.potx --template --layout "$part" > "$T/layout.json"
"${py[@]}" "$S/scripts/package_io.py" input.potx "$T/base.pptx"
```

下例要求版式有唯一且无歧义的标题占位符，否则先按 `slots` 选择实际可用的占位符并调整代码。另存为 `"$T/build.py"`，用 `(cd "$T" && PYTHONPATH="$S/scripts" "${py[@]}" build.py)` 运行。新页追加到末尾，有分节时归入末节。

```python
import json
from pathlib import Path
from pptx import Presentation
from compose import append_slide

deck = Presentation("base.pptx")
info = json.loads(Path("layout.json").read_text(encoding="utf-8"))
row, = info["masters"][0]["layouts"]
title, = (s for s in row["slots"] if s["type"] in ("title", "ctrTitle") and not s.get("ambiguous"))
page = append_slide(deck, row["part"])
page.placeholders[title["idx"]].text = "研究计划"
with open("draft.pptx", "xb") as output:
    deck.save(output)
```

## 对象字段

`deck.py` 先按 `--objects` 选范围，再用 `--has` 筛对象，最后用 `--fields` 选列。三项均可省略，均与 `--summary`、`--template`、`--style` 互斥。只有 `--objects` 必须配 `--slide N`。`top` 不展开组，选组 ID 展开全组，选子项保留父组。

```bash
"${deck[@]}" input.pptx --slides 2,5 --has text --fields name,text,xywh
"${deck[@]}" input.pptx --slide 2 --objects 7,12 --fields text,style
"${deck[@]}" input.pptx --has plots --fields plots,series,categories
```

- `--has` 可筛非空文字 `text`、替代文字 `alt`、表格 `rows`、图表 `plots`、连线 `connector` 或占位符 `placeholder`。`--has text` 会略过空框和表格，即便同时选了 `rows`。查对象类型用 `type`。其余字段见 `deck.py --help`。
- `id`、已有的隐藏标记和父组路径保留。部分展开时 `child_count` 为原直接子项数。`object_count` 为整页对象数。页面级 `partial`、`supplement` 和检查结果不随对象筛选裁减。
- `--fields style` 读对象填充、线条、段落及表格单元格的直接声明，字号和线宽用 pt。段落和单元格从 1 起，混排用 `[[字符偏移,值],…]`，偏移从 0 起。未声明的属性留空，实际显示看预览。只借整稿风格用独立的 `--style`。

## 文字与链接

- 每次选择都带 `--slide N`。`--shape ID`、`--title`、`--notes` 三选一。表格用形状 ID 加 `--cell 行,列`，从 1 起，合并区选左上角。`--notes` 只选已有的讲者备注。只读时不传修改参数、`-o` 或 `--verify`。
- 普通标题框用 `--shape ID`。仅当 `deck.py input.potx --slide 1 --fields text,placeholder_type` 确认唯一顶层标题占位符（`title` 或 `ctrTitle`）时，才用 `spot.py input.potx --slide 1 --title --bold -o revised.pptx`。
- `--text 原文` 在选区内须唯一，可跨 run，不跨段或换行。`--level 0` 只选顶层段落。省略 `--text` 会对所选普通文字整体设格式，如 `--size 24 --color 585858`。
- `--replace 新文` 和 `--link https://example.org/` 都要带 `--text`。等长替换保留各段格式，不等长替换须格式和链接一致。已有点击动作不覆盖。
- 多处已定位的修改用 `spot.py input.pptx --batch edits.json -o revised.pptx`。依次执行，全部成功才写一次。每行是一项操作，文件名与 `-o` 只写在外层。例中第 2 页已有唯一标题占位符和讲者备注。`checked_slides` 为已回读改动部件的页码，`parts` 为部件名。

```json
[
  ["--slide", "2", "--title", "--size", "32"],
  ["--slide", "2", "--notes", "--text", "样本", "--replace", "样本来源"]
]
```

## 修改比对

仅在需比对时执行。已知完整的 `spot.py` 修改计划时，保留原参数，将 `-o` 换成 `--verify`。下列命令按单改或批次二选一。连续改稿从原稿按顺序合并历次参数。只验最后一批时用上一步的结果作输入。漏列的改动（如备注）会被报为计划外差异。

```bash
"${py[@]}" "$S/scripts/spot.py" input.pptx --slide 1 --shape 2 --size 36 --verify revised.pptx
"${py[@]}" "$S/scripts/spot.py" input.pptx --batch edits.json --verify revised.pptx
```

- `verified: true` 表示文件符合所给参数，目标是否选对仍需对照用户要求。按修改要求重算目标部件，容许同样式文字拆并。其余部件只比 ZIP 目录中的大小和 CRC，限可信文件。
- `details` 标出符合 `expected`、漏改 `missing`、值不对 `wrong` 和额外修改 `unexpected`。不回显正文或网址。核对失败时看 `mismatched_parts` 和计划外的 `other_parts`。按 `review_slides` 复查指定页，出现 `review_deck` 则查整稿。
- 没有完整计划、经过其他编辑器重存或需要差异明细时，同源两版用 `"${py[@]}" "$S/scripts/roundtrip.py" input.pptx revised.pptx`。有 `changes` 或 `review` 时返回 1，逐项区分预期修改和意外变动。若没有 JSON 报告，先看错误信息。支持 POTX 原稿。按页 ID 配对，`moves` 列原页码和新页码，删除按原页码，其余按新页码。重建 ID 的文稿需人工配对。空模板、未用版式另用 `deck.py --template` 核对。
- `notes_master` 按母版报告备注占位符增删、位置、可见性及主题共用变化。对应 `locations` 的 `slide` 为 `deck`。备注纸张变化见 `notes_size`，单页备注及母版关联变化见 `notes`。
- 物件 ID 重复时，`page_only` 列出无法逐项配对的页。两版都重号时按页及关联部件比对，变化记为 `page_parts`。仅一版重号时只标 `shape_ids`，该页须另查。其余页照常定位。页 ID 重复仍停止。
- `locations` 定位原生表格、页内和备注图片、图表缓存及内嵌 XLSX。表格按行列定位文字，`table_grid` 查行高、列宽和合并范围。图表按对象、子图、系列、字段和点编号，均从 1 起。工作簿按内部路径和单元格定位，含共享字符串引用。重打包 `repacked` 表示各文件内容未变，`binding` 表示绑定变化，`unreadable` 需另查。定位不回显数值或标签，不推算公式。
- `object_parts` 区分公式标记、嵌入对象及 SmartArt 的数据、版式、样式、颜色和备用绘图。节点 ID 唯一且顺序一致时，`node` 按 `supplement.labels` 从 1 起定位文字变化。公式标记或部件字节变化不一定改变含义，保留 `review`。不激活嵌入对象或访问外链。
- `chart_labels` 按实际采用的标签块检查开关、数字格式、位置和文字。系列自设标签后不再合并子图的开关。`point: null` 表示整组设置。`chart_rewrites` 提示格式写法变动。加 `--raw-formats` 查原声明与空字符串的空格保留标记。此时 `series: null` 表示子图级声明。
- `formats` 核对字体、字号、字色、语言、段落方向与对齐、项目符号及填充等声明，覆盖组内文字、表格、图表、备注及可见的母版和版式固定对象。`theme` 提示主题色或字体变化。实际显示仍看预览。段落、表格行列和固定对象序号 `ordinal` 从 1 起，字符偏移 `offset` 从 0 起。每类明细最多 50 条，局部核对优先保留异常，`omitted` 为省略总数。
- `formats` 中固定对象的 `x`、`y`、`width`、`height` 用英寸，组内为局部值。`child_*` 表示组内坐标原点和范围。外框不变也核对轮廓、翻转、旋转和形状参数。`adjustments` 的 `indices` 从 1 起。

## 字体检查

按需只读检查。无 `--target` 时查本机。播放端可用 `--inventory` 导出清单，或提供 JSON 字体名数组。

```bash
fonts=("${py[@]}" "$S/scripts/fonts.py")
"${fonts[@]}" input.pptx --slide 2
"${fonts[@]}" --inventory playback.json
"${fonts[@]}" input.pptx --target playback.json --pdf input.pdf
```

- 按页和对象定位 `missing_family`（缺字体）、`missing_glyphs`（缺字码位）及 `unresolved_font`（未能解析字体）。Linux 用 fontconfig 核对字族覆盖；仅有名称时列入 `coverage_unknown`，不推断字形齐全。
- `--pdf` 用 pdftohtml 核对同稿可见页。配合 `--slide` 可传该页单独导出的 PDF。只比较能唯一对应的文字片段，`rendered_font` 记录实际字体名差异。看 `matched` 与 `candidates`，未匹配的片段、图像文字、嵌入字体与复杂对象仍需目视核对。发现问题时退出 1，不改稿。

## 改图表

只改数值时先运行 `list`。按 `owners` 的实际页码和形状 ID 选定 `chart`，再从 `ranges` 确认工作表及目标数值单元格。部件编号不代表页码。下例的部件、单元格和值均按实际替换。

```bash
chart=("${py[@]}" "$S/scripts/chart_edit.py")
"${chart[@]}" list input.pptx
"${chart[@]}" set input.pptx revised.pptx ppt/charts/chart1.xml 'Sheet1!B5' 2.4
```

限独立内嵌 XLSX 的数值常量及单行或单列引用。共享部件、公式、外链交给原生编辑器。`replace_data` 会重建内嵌工作簿，可能丢失其他表。仅在确认原数据可完全重建、需要替换整个系列时用下例。

```python
from pptx import Presentation
from pptx.chart.data import CategoryChartData

deck = Presentation("input.pptx")
slide = deck.slides[0]
shape, = [s for s in slide.shapes if s.has_chart and s.shape_id == 5]
data = CategoryChartData()
data.categories = ["一月", "二月", "三月"]
data.add_series("配送单数", (31, 48, 45))
shape.chart.replace_data(data)
with open("revised.pptx", "xb") as output:
    deck.save(output)
```

- `set` 同步工作簿和缓存。用 `deck.py revised.pptx --slide N --check --fields series,categories --has plots` 对照目标值和来源，按改图表的要求预览该页。核对引用该值的标题、替代文字、旁注及备注，只改授权项。
- `--check` 核对内嵌表的单行或单列区域与缓存，含类别、系列名、散点坐标和气泡大小。兼容分支中的标准图表按关系 ID 报错，仍需复核 `partial`。外链、组合或多层类别另核。
- 散点图用 `XyChartData`，气泡图用 `BubbleChartData`。轴 ID 用 1–2147483647。负值不符合基础标记，超上限可能导致 PowerPoint 拒绝打开。用 `compose.py revised.pptx fixed.pptx --repair-axes` 同步修复轴和交叉引用。单独修轴只写涉及的图表。
- 修改文字只改命中 run，整体覆盖 `shape.text` 会丢失格式。组内沿 `shape.shapes` 递归。修改共享媒体前检查全部引用。
- 先判断 `slide.has_notes_slide` 再读 `slide.notes_slide.notes_text_frame`，以免新增备注页。新增页按[模板示例](#沿用模板或借鉴风格)调用 `append_slide`，按 `placeholder_format.idx` 填充。

## 表格验算

`"${deck[@]}" final.pptx --slide 1 --totals sums.json --summary` 只验指定的原生表格合计。将下例保存为 `sums.json`，核对第 1 页形状 5 的第 2 列，第 2、3 行之和应等于第 4 行。行列从 1 起，含标题。只比较同单位的明确数字或百分数，四舍五入差异另核。

```json
[{"slide":1,"shape":5,"rows":[2,3],"total":4,"columns":[2]}]
```

## 结构检查

`deck.py --check` 返回 1 时，先看错误信息。若已生成报告，逐页排查 `review` 并查看预览。指定页码只检查所选页，`structural` 为空不代表已查整稿。不选页时另查母版、主题、分节和 JPEG 类型。

`partial` 标出兼容分支、公式、SmartArt 和嵌入对象。`supplement` 只补充能读出的片段或类型。遇到 `unsupported plot data`，对照原图和数据源，不把未读出的值当零。

`incompatible shape adjustments` 表示形状参数可能导致 PowerPoint 拒开。按提示顺序提供完整参数。确实要用默认形状时才清空参数列表。

`incompatible connector geometry` 按部件和对象 ID 定位连线。保留端点绑定和箭头，按起止点重算 `a:xfrm`，用[预设几何](drawing.md)重画并核对折点。

`invalid label position` 表示标签位置与图表类型不兼容。先查系列和单点。系列未自设标签时查子图。簇状条形图的条外标签用 `outEnd`，堆积条形图不支持该位置。

非默认起始页码另查 `firstSlideNum` 与幻灯片、备注的动态字段。LibreOffice 预览可能从 1 起算，最终显示以 PowerPoint 为准。

共用主题的母版用 `"${py[@]}" "$S/scripts/compose.py" in.pptx out.pptx --repair-themes` 分离主题并恢复备注母版顺序。检查备注页缩略图、正文和页码。

`"${py[@]}" "$S/scripts/validate_pptx.py" final.pptx --final` 检查演示文稿及内嵌 XLSX 的部件、内容类型、关系和 XML，另查表引用和列数。`!` 分隔工作簿与内部路径。主部件类型先看覆盖项，再看默认扩展名。通用 `validate.py` 只查外层包，可能误报默认类型。比较同源稿加 `--original input.pptx`，默认只对新增问题报错，定稿保留 `--final` 同时检查已有问题。

`--original` 比对内嵌表时同时核对工作簿摘要。跨文件名匹配还要求页 ID、页内图表顺序和位置尺寸一致，仅限归属明确的顶层图表。`renamed_workbooks` 统计带原有问题的改名工作簿，`workbook_locations` 用当前页码和图表序号定位可确认的新增问题。不确定的改名留作新增复核。

按标准验收时加 `--schemas`。已有 [ECMA-376 第 4 部分第 5 版](https://ecma-international.org/publications-and-standards/ecma-376/) ZIP 或其中的 Transitional XSD 包可直接传入。要一并检查关系、内容类型和核心属性，传入下列目录。

```bash
XSD="$T/schemas"
"${py[@]}" "$S/scripts/opc_schemas.py" "$XSD"
"${py[@]}" "$S/scripts/validate_pptx.py" final.pptx --final --schemas "$XSD"
```

仅显式运行 `opc_schemas.py` 时联网，从 Ecma、[DCMI](https://www.dublincore.org/schemas/xmls/) 和 [W3C](https://www.w3.org/2001/03/xml.xsd) 获取标准文件，核对摘要后写入新目录。复用时跳过准备步骤。校验本身离线。

`schema_set` 分为未启用 `none`、基础 `part4` 和含包结构的 `part4+opc`。`schema_checked` 和 `embedded_schema_checked` 分别计外层及工作簿内已校验的 XML。`schema_skipped` 列出未匹配的 XML。基础模式下关系和类型清单只做结构检查。扩展、其他嵌入格式及实际显示另验。

## 原生重存检查

仅在已登录的 Windows 桌面、PowerPoint 未运行时使用。限可信本地 PPTX。无需切换桌面，勿关闭用户的进程。用 PowerShell 7.2+ 和新目录，`$S` 为技能目录。

```powershell
pwsh -NoProfile -STA -File "$S/scripts/powerpoint.ps1" -Source deck.pptx -OutputDirectory checked -Preview
```

`-Preview` 执行完整重存检查并导出图片。只读、无窗口打开原稿，禁用宏，不请求修复。另存、关闭、重开，检查 `report.json` 中的母版数、分节、页码、隐藏状态及对象数。`-Preview` 含隐藏页，重复导出不一致会保留首张并标记 `unstable`。不据此断言软件未做内部修正。

长标签可能溢出时加 `-CheckText`。查 `textBounds.before` 和 `after` 的 `checked` 数及 `review`，按页和对象 ID 复核超出框边 2 磅以上的文字。限顶层可见、未旋转的横排文本框。标点悬挂也可能触发，不影响读写结果 `ok`。

LibreOffice 可能把公式换成备用文字或拉伸。需确认原生显示时，用 `-PreviewOnly` 仅导出原稿。它不另存、不重开，不能作为重存验收。只有此模式能指定 `-Slides`，不能同时用 `-CheckText` 或 `-CheckConnectors`。

```powershell
pwsh -NoProfile -STA -File "$S/scripts/powerpoint.ps1" -Source deck.pptx -OutputDirectory exported -PreviewOnly -Slides '1-2,4'
```

保留整个结果目录。在本机运行 `deck.py deck.pptx --slides 1-2,4 --preview pages --powerpoint exported`。也可用完整验收的 `checked`。仅接受同名同内容的原稿、可信报告及对应的原生 PNG。按演示顺序核对页 ID 和图片摘要。缺页、旧稿或导出不稳定时拒绝，重新导出所需页。首行 `preview_source` 标明渲染来源。只导出时报告的 `roundTrip` 为假。

项目符号的 `75%` 与 `75000` 在 PowerPoint 中等价。严格校验按给定 XSD 报告，预览只在未签名的临时副本里转换百分比写法。

若另测编辑图表数据，只用测试副本。写入后先重读内嵌表、刷新并核对系列，再另存。重开先查缓存再读表，访问工作簿可能刷新旧值。最后对磁盘文件运行 `deck.py --check`，仅查 XML 结构无法发现数值不同步。

要实测拖动可加 `-CheckConnectors`。在重开的只读副本里逐端移动，检查线条跟随及原节点绑定，丢弃移动。核对 `unbound` 中两端自由的线是否为分隔线等。仅一端绑定或没有可测连线会报错。不测试组内拖动，独立标注另看位置。

完整重存后回到 Bash，用 `"${py[@]}" "$S/scripts/roundtrip.py" deck.pptx checked/deck.pptx` 做[修改比对](#修改比对)。另核对文字、表格及显式边线、备注和缩图占位符、图片、母版与版式归属、链接、图表标题、引用区域及内嵌工作簿。`inherited` 核对固定文字、链接和图片内容，含背景图。固定对象位置见 `formats`。外链图片和缺图需复查。`connectors` 比对两端对象、连接点、线型和箭头。页内动画和换页只比标记，播放效果仍需放映确认。

`roundtrip.py` 的 `changes` 列出差异，`review` 标出未覆盖或可疑对象。`review_delta` 按页和原因区分共有提示数及单边提示。同一提示下的内容仍可能变化，`alternate_content` 提示兼容分支标记有改动。工作簿字节变化需复查，不能直接判作数据丢失。再对重存稿做结构检查。

若重存稿的 XSD 报错定位到图表数据标签下的空 `c:ext`，可另存修复副本。仅移除已知的空[标签扩展](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-odrawxml/80e97775-804a-4f7e-90a1-8e87e1734d83)，保留有内容的扩展。重新检查副本。

```bash
"${py[@]}" "$S/scripts/compose.py" saved.pptx fixed.pptx --repair-label-extensions
"${py[@]}" "$S/scripts/validate_pptx.py" fixed.pptx --schemas "$XSD" --final
"${py[@]}" "$S/scripts/roundtrip.py" saved.pptx fixed.pptx
```
