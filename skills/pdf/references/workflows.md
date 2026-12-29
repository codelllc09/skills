# 进阶处理

## 扫描件

先看方向、语言和文字层。仅提字时按需加载 OCR，`D` 指向本地语言数据目录，须含所选的 `.traineddata` 文件。

```bash
"${runner[@]}" --extra ocr python -X utf8 "$S/scripts/pages.py" ocr scan.pdf --pages 2 --lang chi_sim+eng --tessdata "$D"
```

- 默认 `--layout page`。单行用 `line`，整块正文用 `block`，零散标签用 `sparse`。小字或误识可调整 `--dpi`。逐项对照原图核实金额、日期和编号，置信度只作提示。
- 输出为逐页 JSON。要生成可搜索的副本，可另用 OCRmyPDF 17 及匹配的本地语言包，如 `ocrmypdf --jobs 1 --mode skip -l chi_sim+eng scan.pdf searchable.pdf`。已有文字的页面会跳过，图文混合页另查。

## 标框预览

```bash
"${pdf[@]}" preview form.pdf "$T/widgets" --pages 1 --dpi 144
"${pdf[@]}" preview sheet.pdf "$T/marks" --boxes "$T/boxes.json" --pages 2
```

- 输出到新目录。每页 PNG 的编号对应 JSON 中的 `id`。交互表单按 `field` 和 `options` 辨认控件，`skipped` 列出隐藏或被裁切的控件。
- 扫描页先用 `preview … --grid` 看空位，每格 10 pt。沿底线或相邻标签定行，估框后加 `--boxes` 复核。标尺在页外，换算像素要先减去 `origin_px`，再乘 `size / page_px`。
- 静态页可先只写 `[{"page":2,"box":[70,56,216,86]}]`，确认后再加 `text`。`preview --pages` 只校验所选页的框。`overlay` 检查所有待填框和文字尺寸。
- `layout --guides` 为矢量表格补充小方框 `squares` 和横线间的行 `rows`。按邻近标签核对候选位置，勿据此推断勾选状态。扫描图仍需看原图。
- 填后用 `--proof 新目录` 输出成品 PNG，默认 144 dpi，可用 `--dpi` 调整。只出改动页，跨页同一字段会出多张。`--final`、`--flatten` 或改变全表外观设置时出全部页。图片含填写内容，用后清理。

## 交互字段

- `signature_markers` 仅在发现标记时列出。`empty_field` 是空签名栏，`signature_value` 表示有签名值。`SigFlags` 和权限标记也会阻止重写。签名有效性与证书信任须另验。
- `widgets` 列出页码、PDF 原始坐标 `rect` 和可选状态。通常以左下角为原点，勿直接当作叠字坐标。单选按控件匹配状态。
- 下拉框和列表框按 `labels` 找显示名对应的导出值。`listbox=true` 会滚到选项并高亮。中文选项加 `--font`。
- `multi_select=true` 可给完整选项集，如 `{"course":["TS10","TS12"]}`。用非空数组，不重复。无法同时显示时草稿提示滚动，定稿和静态稿停止。
- `inspect` 和 `preview` 中的 `print_enabled=false` 表示控件未启用打印。小改保留原设置，`--final` 提示页码，`--flatten` 停止。核实打印范围后再用表单编辑器处理。
- `linked=false` 且 `recoverable=true` 表示独立控件缺少字段索引。`fill` 仅在副本重新关联。重名、父子关系冲突或页码不符时先核实，不覆盖原件。
- `fill` 先查全表重名和控件归属，再回读目标值、外观及同页邻项。父子控件和字段恢复扩大到全表回读。普通文字小改保留阅读器的外观设置。
- `--final` 还检查原有选项、索引、已填控件的位置和外观。核对单行文字、下拉框及列表可见行和矩形高亮。复杂列表样式可能无法确认，先核实再重填。静态稿或需关闭全表外观重建开关时自动执行。缺字、截断仍需看渲染。
- `--final` 和 `--flatten` 清理失去引用的对象。可编辑版保留默认值和选项。敏感信息须单独脱敏。
- 分格定稿核对字符，逐字定位时还核对格位。连写外观仍需目视检查。填好后渲染目标页，核对空格、选中状态和显示名。
- 复选框用 `/Off` 取消。若原表缺空框外观，仅补普通实线方框，保留勾选图案。
- 普通单行文字可按常用标准字体或简单字体的 ASCII 字宽缩小字号，低于 7 pt 时拒填。长编号核对末尾字符。栏位按自身方向排版，支持 90° 的整数倍。旋转栏位、特殊编码和多行文字需看渲染。
- `multiline=true` 的普通备注保留手动换行和空行，按字宽折行。7 pt 仍放不下时停止，勿自行删减。定稿核对旧备注的字符、行首和常规西文字体行宽。特殊字距、自定义字体需看 `--proof`，尤其检查行尾和末行。

## 创建和定位

ReportLab 用 pt，原点在左下。长文用 `SimpleDocTemplate`、`Paragraph` 和 `Table(repeatRows=1)`。中文用允许嵌入、有相应字形的 TrueType 字体，段落设 `wordWrap="CJK"`，先转义标记符号。

```python
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
pdfmetrics.registerFont(TTFont("Body", "body.ttf"))
c = canvas.Canvas("report.pdf", pagesize=A4)
c.setFont("Body", 14)
c.drawString(54, A4[1] - 72, "交付明细")
c.showPage()
c.save()
```

- `layout`、`preview` 和 `overlay` 均从裁切旋转后的可见页左上角量取 `[左,上,右,下]`。叠字保留原页方向。`align` 取 0 左、1 中、2 右，`size` 为磅值。框重叠、越界、字形缺失或文字放不下时调整定位。首次使用字体要看渲染。
- 静态叠字可重复指定 `--font`。逐字用第一个有字形的字体，如 `--font latin.ttf --font cjk.ttf --font symbols.ttf`。`--fit` 的 ASCII 后备字体用随 ReportLab 分发的 Vera。生僻字和特殊符号还要用 `text` 核对，显示正常也可能无法复制。
- 默认单行，预览和叠字均拒绝重叠框。`overlay --fit` 按字形估算占位，允许框相交，文字仍不可相撞。按输入顺序放置，保留手动换行，必要时缩字、折行或把字宽压至最窄 80%。字号最低 7 pt，指定 `size` 时固定字号。放不下就停止，按报错的页码和页内序号核实位置。
- 交互表单的 `--font` 重建普通单行字段的显示外观。继续编辑时字形取决于阅读器。`--flatten` 把当前外观写到页面并删除表单控件，保留可编辑原件。
- 无框表格先用 pdfplumber 裁区域，试 `extract_tables({"vertical_strategy":"text","horizontal_strategy":"text"})`，核对跨页和合计。
- 图片用 `PdfReader` 的 `page.images`，以页码和序号命名。水印按原页尺寸制作透明叠层，`page.merge_page(overlay)` 前核对旋转和裁切框。
- 元数据读 `reader.metadata`。裁边在副本中改 `page.cropbox.lower_left` 和 `upper_right`，用原页坐标。裁边不会删除内容。
- 通过安全输入取得授权密码，用 `PdfReader(path, password=password)` 打开。需要加密副本时，写入前用 `writer.encrypt(password, algorithm="AES-256")`，再用授权密码重开。
- 网页渐进加载用 `qpdf --linearize input.pdf web.pdf`，再用 `qpdf --check-linearization web.pdf` 检查。结构有误时保留原件，只对可恢复的静态页尝试另存，逐页核对。
