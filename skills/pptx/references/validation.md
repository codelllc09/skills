# 验证演示文稿

只做本次需要的检查。命令沿用主说明的 Bash 变量。普通小改由 `spot.py` 在保存时回读，无需重复验证。

## 修改比对

### 只用过 `spot.py`，还保留着全部修改参数

用原稿和当时的修改参数重新计算预期结果。把 `-o` 换成 `--verify`，后面跟已经保存的文件。这个命令只读，不会再改一次。

下面两条命令任选一条。第一条假设只把第 1 页对象 2 的字号改为 36 磅。第二条按批量修改时用的 `edits.json` 核对。

```bash
"${py[@]}" "$S/scripts/spot.py" input.pptx --slide 1 --shape 2 --size 36 --verify revised.pptx
"${py[@]}" "$S/scripts/spot.py" input.pptx --batch edits.json --verify revised.pptx
```

连续改过几轮时，核对终稿要从最初的原稿出发，把每轮修改按顺序列入同一个批次。如果只想核对最后一轮，就用上一轮的结果作输入。比如既改了标题又改了备注，验证时只列标题，备注就会被标为计划外改动。

- `verified: true` 表示结果符合所给参数。对象和文字是否选对，仍要对照用户要求确认。工具允许格式相同的文字片段拆开或合并。对修改计划未涉及的文件部件，只比较 ZIP 目录记录的大小和 CRC。因此只用它检查可信文件。
- `details` 中的 `status` 区分改对了（`expected`）、漏改（`missing`）、改错（`wrong`）和多改（`unexpected`）。报告不显示正文和网址。
- `verified: false` 时命令返回 1。`mismatched_parts` 列出计划内但结果不符的部件，`other_parts` 列出计划外发生变化的部件。按 `review_slides` 复查对应页面。出现 `review_deck: true` 时检查整稿。

### 想知道两个版本具体差在哪里

没有完整修改记录、文件经其他编辑器另存，或需要详细差异时，用 `roundtrip.py input.pptx revised.pptx` 比较同一份稿件的两个版本。原稿也可以是 POTX。

若没有 JSON 报告，先看报错。若有报告，`changes` 列出差异，`review` 列出需要人工核对的内容。任一列表非空都会返回 1，即使全部差异都在预期内。按用户要求逐项判断。

工具用幻灯片 ID 配对。`moves` 给出重排前后的页码。报告用原页码标出删除的页面，用新页码标出其他变化。如果编辑器重建了 ID，需要人工配对。空模板和未使用的版式用 `deck.py input.pptx --template` 另查。

### 怎样读差异报告

`roundtrip.py` 的常见字段如下。每类定位明细最多列出 50 条，`omitted` 是省略的总数。`spot.py --verify` 的明细超限时优先保留异常。

- **无法逐个配对的对象**。若同页有重复对象 ID，`page_only` 会列出该页。两版都重号时改比整页和关联部件，变化记为 `page_parts`。若只有一版重号，报告只标 `shape_ids`，需人工核对该页。幻灯片 ID 重复则停止比对。
- **表格和图片**。`locations` 标出单元格的行列、幻灯片或备注中的图片位置。`table_grid` 表示行高、列宽或合并范围有变化。
- **图表与内嵌工作簿**。`locations` 用对象 ID、子图、系列、字段和数据点定位缓存差异，子图、系列和数据点从 1 编号。工作簿按内部路径和单元格定位，含共享字符串引用。`repacked` 表示重新打包但内部文件内容没变，`binding` 表示关联改变，`unreadable` 表示未能读出。报告不列实际数值或标签，也不重算公式。
- **数据标签**。`chart_labels` 比较生效的显示开关、数字格式、位置和文字。系列单独设置标签后，不再合并子图的开关。`point: null` 表示整组设置。`chart_rewrites` 提示底层写法有变化。加 `--raw-formats` 可查原始格式声明和空字符串的空格保留标记。`series: null` 表示设置来自子图。
- **文字和外观**。`formats` 比较字体、字号、字色、语言、段落方向、对齐、项目符号和填充，含组内文字、表格、图表、备注及可见的母版和版式固定对象。`theme` 提示主题色或字体变化。实际显示看预览。段落、表格行列和固定对象序号 `ordinal` 从 1 开始，字符偏移 `offset` 从 0 开始。
- **固定对象**。`inherited` 比较固定文字、链接、图片和背景图。`formats` 中的 `x`、`y`、`width`、`height` 用英寸，组内坐标相对父组，`child_*` 给出组内坐标原点和范围。外框相同也可能有轮廓、翻转、旋转或形状参数变化。`adjustments` 的 `indices` 从 1 编号。
- **备注**。`notes` 查单页备注及其母版关联，`notes_size` 查备注纸张尺寸。`notes_master` 查备注占位符的增删、位置、可见性和母版共用主题的变化。此时 `locations` 中的 `slide` 为 `deck`，表示变化涉及整份稿件。
- **复杂对象**。`object_parts` 区分公式标记、嵌入对象及 SmartArt 的数据、版式、样式、颜色和备用绘图。节点 ID 唯一且顺序一致时，`node` 对应 `supplement.labels` 中从 1 开始的序号。字节变化不一定改变内容，需看原页。不要激活嵌入对象或访问外链。
- **仍需复核的内容**。`review_delta` 的 `both` 是两版共有提示数，`only_before` 和 `only_after` 分别列出只在某一版出现的提示。相同提示下的内容仍可能变化。`alternate_content` 指 Office 兼容性分支的标记发生变化。

## 字体检查

在制作电脑上运行 `fonts.py input.pptx --slide 2` 检查本机字体。要检查另一台播放电脑，先在那台电脑运行 `fonts.py --inventory playback.json`，再把清单带回制作电脑。

```bash
"${py[@]}" "$S/scripts/fonts.py" input.pptx --target playback.json --pdf input.pdf
```

没有同稿导出的 PDF 时省略 `--pdf input.pdf`。也可用只含字体名的 JSON 数组作清单。

- 按页码和对象 ID 查 `issues`。`missing_family` 表示缺字体，`missing_glyphs` 列出缺失字符的码位，`unresolved_font` 表示无法确定用的是哪种字体。Linux 用 fontconfig 检查字符覆盖情况。只有字体名时，`coverage_unknown` 表示无法确认每个字都能显示。
- `--pdf` 用 pdftohtml 核对可见页。指定 `--slide` 时可提供单独导出的该页 PDF。只有能唯一对应的文字才会比较，`rendered_font` 表示实际使用的字体与声明不同。对照 `pdf.matched` 和 `pdf.candidates` 了解匹配了多少片段。未匹配的文字、图片里的字、嵌入字体及复杂对象还要看预览。发现问题时返回 1，不改稿。

## 表格验算

把下例存为 `sums.json`。它只检查第 1 页 ID 为 5 的原生表格。第 2 列中，第 2 行与第 3 行的和应等于第 4 行。行列从 1 开始，表头也算一行。

```json
[{"slide":1,"shape":5,"rows":[2,3],"total":4,"columns":[2]}]
```

运行 `deck.py final.pptx --slide 1 --totals sums.json --summary`。例如 `["total mismatch",5,4,2,"18","17"]` 表示表格 5 的第 4 行第 2 列应为 18，表中写的是 17。只比较单位相同的数字或百分数。遇到尾数差异，先核对舍入规则。

## 结构检查

### 检查页面和图表

运行 `deck.py revised.pptx --check --summary`。返回 1 时，若没有 JSON 报告，先看报错。若有报告，按各页的 `review` 提示对照预览。未指定页码时，还要看首行的 `structural`，其中包括母版、主题、分节和 JPEG 类型的问题。指定页码后只查所选页，不能据此判断整稿是否通过。

| 提示 | 如何处理 |
|---|---|
| `partial` | 对兼容性分支、公式、SmartArt 和嵌入对象，`supplement` 只列出能读出的片段或类型。对照原页确认内容。 |
| `unsupported plot data` | 对照图表和数据源。未能读取的数据不能当作零。 |
| `incompatible shape adjustments` | 形状参数可能导致 PowerPoint 拒绝打开文件。按提示顺序补全参数。只有确定要恢复默认形状时才清空参数列表。 |
| `incompatible connector geometry` | 按文件内路径和对象 ID 找到连线。保留端点绑定和箭头，根据起止点重算 `a:xfrm`，用[预设几何](drawing.md)重画并核对折点。 |
| `invalid label position` | 数据标签的位置与图表类型不兼容。先查系列和单个数据点。若系列没有单独设置标签，再查它所在的子图。簇状条形图可用 `outEnd` 把标签放在条外，堆积条形图不支持这个位置。 |

若起始页码不是 1，核对 `firstSlideNum` 和幻灯片、备注中的动态页码。LibreOffice 预览有时从 1 起算，以 PowerPoint 显示为准。

若幻灯片母版与备注母版共用主题，运行 `compose.py input.pptx fixed.pptx --repair-themes` 分离主题并恢复备注母版的顺序。再检查备注页的缩略图、正文和页码。

### 检查 PPTX 文件和内嵌工作簿

定稿时运行 `validate_pptx.py revised.pptx --final`。它检查 PPTX 及内嵌 XLSX 的文件部件、内容类型、关系和 XML，还检查工作簿中的表格范围和列数。报错路径中的 `!` 左侧是工作簿，右侧是工作簿内部的文件。

- 想区分新旧问题时，用 `validate_pptx.py revised.pptx --original input.pptx`。此时 `issues` 列出新增问题，`inherited` 列出原有问题，`preexisting` 是原有问题数。默认只因新增问题返回 1。定稿时加上 `--final`，原有问题也会让检查失败。
- 判断工作簿是否相同时，工具会核对内容摘要。工作簿改名后，还要求幻灯片 ID、图表顺序、位置和尺寸一致，且能明确对应到顶层图表。`renamed_workbooks` 统计带有原有问题的改名工作簿。`workbook_locations` 按当前页码和图表序号指出能定位的新增问题。无法确认的改名按新增问题处理。
- 通用的 `validate.py` 只查最外层文件，可能误报主部件类型。`validate_pptx.py` 先查专门为该部件指定的类型，没有时再查扩展名对应的默认类型。

### 按 XML 标准验收

需要 XSD 校验时才加 `--schemas`。已有 [ECMA-376 第 4 部分第 5 版](https://ecma-international.org/publications-and-standards/ecma-376/) ZIP 或其中的 Transitional XSD 包时，可直接把文件路径传给它。若还需按标准校验关系、内容类型和核心属性，用下面的命令准备并使用扩展目录。

```bash
XSD="$T/schemas"
"${py[@]}" "$S/scripts/opc_schemas.py" "$XSD"
"${py[@]}" "$S/scripts/validate_pptx.py" final.pptx --final --schemas "$XSD"
```

准备标准文件时，只有 `opc_schemas.py` 需要联网。它从 Ecma、[DCMI](https://www.dublincore.org/schemas/xmls/) 和 [W3C](https://www.w3.org/2001/03/xml.xsd) 下载标准文件，核对摘要后写入新目录。已有目录时把 `XSD` 设为该目录，直接运行最后一行。校验本身离线。

看 `schema_set` 确认范围。`none` 表示未启用，`part4` 使用基础标准，`part4+opc` 还校验包结构。基础模式对关系和内容类型清单只做结构检查。`schema_checked` 和 `embedded_schema_checked` 分别统计演示文稿和内嵌工作簿中已校验的 XML 数量。`schema_skipped` 列出未匹配的 XML。扩展、其他格式的嵌入对象和实际显示效果需另查。

## 用 PowerPoint 验收

仅测试可信的本地 PPTX。在已登录的 Windows 桌面使用 PowerShell 7.2 或更新版本。将 `$S` 设为技能目录，输出目录用新路径。若 PowerPoint 正在运行，先跳过，不要关闭用户的进程或切换桌面。

### 确认能否打开、另存并重新打开

```powershell
pwsh -NoProfile -STA -File "$S/scripts/powerpoint.ps1" -Source deck.pptx -OutputDirectory checked -Preview
```

脚本禁用宏，以只读、无窗口方式打开原稿，不请求修复。它另存为 `checked/deck.pptx`，关闭后重新打开副本。`-Preview` 还会导出另存前后的图片，包括隐藏页。

打开 `checked/report.json`，确认 `roundTrip` 为真。在 `results` 中找到对应文件，核对 `sourceIntact`（原文件未变）和 `ok`（本次检查通过）。对照 `before` 和 `after` 查看母版数、分节、页码、隐藏状态和对象数。同一页连续两次导出的图片不一致时，脚本会保留两张并标记 `unstable`。即使通过，也不能断言 PowerPoint 没有自行修正文件。

按需在上面的命令中加以下选项。

- **检查长文字是否溢出**。加 `-CheckText`，查看 `textBounds.before` 和 `textBounds.after` 各页的 `checked` 数量和 `review`。按对象 ID 复查文字溢出边框超过 2 磅的情况。只查顶层可见、未旋转的横排文本框。标点悬挂也可能触发提示。即使 `ok` 为真，仍需核对这些提示。
- **检查拖动节点时连线是否跟随**。加 `-CheckConnectors`。脚本在重开的副本中依次移动两端节点，确认连线跟随且仍绑定原节点，随后丢弃移动。仅一端绑定或没有可测连线会报错。核对 `unbound` 中两端都没有绑定的线是否为分隔线等。组内拖动和独立标注的位置需另查。

回到 Bash，运行 `roundtrip.py deck.pptx checked/deck.pptx`，按上文的修改比对方法查差异。核对文字、表格及边线、备注和缩略图占位符、图片、母版与版式归属、链接、图表标题、引用范围和内嵌工作簿。`connectors` 比较两端对象、连接点、线型和箭头。动画和切换只比较标记，效果要放映确认。再对副本做结构检查。

### 只想看指定页在 PowerPoint 里的样子

例如 LibreOffice 把公式拉伸或显示成备用文字时，可直接导出原稿。

```powershell
pwsh -NoProfile -STA -File "$S/scripts/powerpoint.ps1" -Source deck.pptx -OutputDirectory exported -PreviewOnly -Slides '1-2,4'
```

`-PreviewOnly` 不另存、不重开，报告中 `roundTrip` 为假。只有此模式可以选页，不能加 `-CheckText` 或 `-CheckConnectors`。

保留整个输出目录。回到 Bash，运行 `deck.py deck.pptx --slides 1-2,4 --preview pages --powerpoint exported`。也可把 `exported` 换成完整检查的 `checked`。只使用可信报告、配套的原生 PNG 和同名同内容的原稿。工具按演示顺序核对页 ID 和图片摘要。缺页、版本不符或导出不稳定时，重新导出所需页。首行 `preview_source` 标明图片来源。

### 需要单独确认的情况

- **图表数据**。若还要测试编辑数据，只在测试副本上操作。写入后重读内嵌工作簿，刷新并核对系列，再另存。重开后先查图表缓存，再访问工作簿，因为打开工作簿可能刷新缓存。最后对已保存的文件运行 `deck.py saved.pptx --check`。只查 XML 结构发现不了数值不同步。
- **项目符号大小**。PowerPoint 将 `75%` 和 `75000` 视为等价。XSD 校验仍按给定标准报告。预览时只在未签名的临时副本里转换百分比写法。
- **空的标签扩展**。若另存后 XSD 报错指向图表数据标签下的空 `c:ext`，可另存一份修复后的副本。下面以 `saved.pptx` 代表另存稿，只移除已知的空[标签扩展](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-odrawxml/80e97775-804a-4f7e-90a1-8e87e1734d83)，保留有内容的扩展。用前面准备的 `XSD` 目录复查。

```bash
"${py[@]}" "$S/scripts/compose.py" saved.pptx fixed.pptx --repair-label-extensions
"${py[@]}" "$S/scripts/validate_pptx.py" fixed.pptx --schemas "$XSD" --final
"${py[@]}" "$S/scripts/roundtrip.py" saved.pptx fixed.pptx
```
