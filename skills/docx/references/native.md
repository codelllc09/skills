# 原生对象

用 `native=("${py[@]}" "$S/scripts/native.py")`。段号与 `review.py inspect` 的正文段号相同。每次另存，新增段落后重新定位。

## 脚注和尾注

`"${native[@]}" note in.docx out.docx 2 '原文' '来源说明'` 在唯一匹配后插入脚注。尾注加 `--kind endnote`。优先沿用已有注释样式。只链接注释中的唯一短语用 `--link-text 来源 --url https://example.org/`。用 `--mark '※'` 自定义注号。加 `--after-ref` 时用该段已有自动注号的 XML ID 代替原文。

`note-format in.docx out.docx --number lowerLetter --restart eachSect` 修改文档默认值和各节编号。只改一节加 `--section 2`。中途插注会同步重排正文引用和注释 ID，继续插入前重新定位。用 `review.py check` 检查引用，再看注号、对应内容和分页。

## 列表和链接

`drop-cap in.docx out.docx 2 drop --expect '研究' --lines 3` 在第 2 段前插入原生首字下沉框。`margin` 放在页边距内。只选普通正文，核对首字、前缀和相邻行。可用 `--size` 指定放大字号、`--distance-pt` 设间距。操作后重新定位段号。

`"${native[@]}" list in.docx out.docx 2 outline --through 5 --levels 1,2,2,1` 为连续正文新建独立列表。纯正文可用 `--from-indents` 按直接左缩进分级，最多三级。`decimal` 为数字，`mixed` 为数字、字母、罗马数字，`disc` 为圆点，`article` 为 Article I.、Section 1.01、(a)。只改已有直接编号的级别用 `review.py paragraph ... --list-level 2`。

```bash
links=("${py[@]}" "$S/scripts/links.py")
"${links[@]}" add in.docx out.docx 2 '资料' https://example.org/ --label '来源'
"${links[@]}" list out.docx
"${links[@]}" label out.docx named.docx 1 '数据来源' --expect '来源'
"${links[@]}" remove named.docx plain.docx --index 1 --expect '数据来源'
```

沿用第 1 段编号继续排第 4 至 5 段用 `list in.docx out.docx 4 --through 5 --continue-from 1`。同样式另起一组用 `--like 1 --start 17` 取代 `--continue-from 1`。检查前后编号及缩进。

`add` 默认给选中文字加链接，`--after --label '新文字'` 在其后另插，加 `--space` 在链接前留一个普通空格。`image in.docx out.docx 1 URL` 按正文行内图片顺序添加。仅接受 HTTP(S) 或 `mailto:`。`list`、`label` 和 `remove --all` 仅处理正文外部文字链接，跳转书签、域、图片链接和页眉另查。

## 公式

```bash
eq=("${py[@]}" "$S/scripts/equations.py")
"${eq[@]}" list in.docx
"${eq[@]}" inline in.docx inline.docx 2 '公式占位' --tex 'x^2+y^2'
"${eq[@]}" insert in.docx display.docx 2 --tex 'y=\frac{a}{b}'
"${eq[@]}" append in.docx longer.docx 1 --expect 'y=' --tex '\sqrt{x}'
"${eq[@]}" number in.docx numbered.docx 1 --expect 'E=mc2' --bookmark eqEnergy
"${native[@]}" reference numbered.docx cited.docx 2 '式号' eqEnergy
"${eq[@]}" renumber cited.docx updated.docx --realign
```

`inline` 替换文字，`insert` 在段后插独立公式，`placeholder` 在原文后插公式控件，可加 `--prompt '在此处键入公式。'`。用 `replace` 填入占位符。`append` 和 `replace` 用公式序号与 `list` 返回的 `text`，须核对段号和 `elements`。TeX 不加美元符号，可用 `--tex-file`。只将表达式交给 Pandoc 转为 OMML。单个分式可加 `--fraction skw`、`noBar` 或 `small`。检查函数名与参数、上下限和分子分母的嵌套。

`convert in.docx out.docx --index 1 --expect 'x^2' --to professional` 转简单上下标。`linear` 反向转换，`normal`、`math` 切换简单公式的普通文本格式。`--all` 代替序号和预期值，仅用于明确的整篇要求。复杂公式保留原件，按已确认的表达式逐个修改。

`number` 为独占正文段的公式加右对齐的括号编号。新插公式可直接给 `insert` 加 `--bookmark eqEnergy`。前插时同步更新后续序号和正文 `REF`。删除或移动后用 `renumber`，改栏宽加 `--realign`。复查长公式是否挤到编号。投稿副本可加 `--freeze` 固定式号和引用，保留公式可编辑。单独定号用 `--fixed-number 1`，引用加 `--plain`。同一序列不混用动态和固定编号。

## 模板

```bash
"${native[@]}" control in.docx template.docx 2 '待填' AMOUNT
"${native[@]}" controls template.docx
"${native[@]}" fill template.docx filled.docx values.json
```

`values.json` 如 `{"AMOUNT":"126 件"}`。默认按唯一标签填正文单行文本控件，保留原格式。列出或填充页眉页脚加 `--running`。确认所有同名位置都要改才加 `--all-matches`。绑定、锁定、嵌套控件交原生编辑器。

## 表格

新建默认三线表，顶底各 1.5 磅，表头下 0.75 磅，无竖线和行间线。表头跨页重复。python-docx 创建表后，将 `scripts` 加入模块搜索路径，用 `from table_style import three_line` 和 `three_line(table._tbl)`。不要给已有表批量套默认值。

```bash
"${native[@]}" table in.docx data.docx 2 3 4 --data rows.json
"${native[@]}" cells data.docx aligned.docx 1 1 1 2 4 --vertical middle --align center
"${native[@]}" layout aligned.docx sized.docx 1 --distribute columns
"${native[@]}" merge sized.docx merged.docx 1 1 1 2
"${native[@]}" unmerge merged.docx out.docx 1 1 1
```

`table` 在段后插入指定行列数，`--data` 传同尺寸的二维字符串数组。默认用当前节最窄栏的宽度。`--width-mm 89` 指定栏内宽度，跨栏表另设单栏节。`--preset inherit` 沿用文档默认格式，`--style ID` 套用模板。

明确要求改旧表时用 `layout in.docx out.docx 1 --preset three-line`。替换该表样式和直接边框，保留手工底色、文字和嵌套表。要求无底纹时加 `--clear-shading`。默认沿用连续重复表头，否则首行为表头，单行表只画顶底线。新建或转换均可加 `--header-rows 2 --outer-pt 1 --inner-pt 0.5`。无表头用 `--header-rows 0`。纵向合并勿跨表头与数据区。

`cells` 依次为表号、上、左、下、右，均从 1 起。`--direction up|down|horizontal` 控制文字方向。`layout` 也可用 `--fit window`、`--fit contents` 或 `--outside double`。

`table-styles in.docx` 列出可用样式。`layout in.docx out.docx 1 --style TableGrid` 按 ID 套用。`--preset grid|plain|header|dark|colorful` 优先复用同名定义，后三种可加 `--accent 2` 选主题色 1–6。

- 仅移除显式样式用 `--clear-style`，保留手工格式。单独清边框或底纹用 `--reset-borders` 或 `--clear-shading`。
- 按 Word 的“清除表格样式”操作用 `--clear-formatting`。同时清除直接边框、底纹、单元格边距、表格对齐和单元格垂直对齐，取消重复表头与禁止跨页断行。保留段落对齐、文字格式、行高、列宽和嵌套表。长表复查分页。

`sort in.docx out.docx 1 2 --header-rows 1 --expect-header 分数 --numeric --descending` 保留首行，按第二列数值降序移动整行。同值顺序不变。默认文本按忽略大小写的 Unicode 顺序，中文无拼音排序。只接受简单表格和非空键。

`grid in.docx out.docx 1 insert-row --at 2 --after --expect 3x3` 在首表第 2 行后插入空行。`insert-column` 插空列，默认插在前面。`split --at 2` 从第 2 行拆表。`delete-row`、`delete-column` 指定 `--at`，`delete-table` 删整表。先核对表号、行列数和待删内容。仅处理规则网格。`layout ... 1 --width-mm 89` 按比例缩放列宽，固定总宽后增删列保持表宽。自动宽度表插列后复查版心。

`merge` 依次为表号、起始行、首列、末列，默认合并一行。仅选普通固定宽度单元格。内容按行移入左上格，保留段落与链接。`unmerge` 按表号、行、列拆开，内容仍在左上格。核对批注、边框和分页。

### 题注与表注

`caption in.docx out.docx 1 'Run times' --above-table --label TABLE --number upperRoman --align center --title-below --bookmark tab_time` 在表上分两行放表号和标题。默认阿拉伯数字。`--number-only` 只把编号写入书签，正文可另写标签。若投稿明确禁用域，用 `--fixed-number 1` 写定表号，`reference` 加 `--plain`，交稿前复核全文顺序。

前插题注用 `caption ... --renumber`。图表移动后用 `renumber in.docx out.docx --label TABLE --label Fig. --require-order`，按各自顺序更新题注和正文 `REF`。`--require-order` 要求每项有引用且首引顺序与题注一致。`--freeze` 在副本中固定所选编号和引用。只处理有配对书签的普通序列。手写引用、其他部件和图文件名另查。章节重置或自定义域交给 Word。

`table-note in.docx out.docx 1 '三次测量的中位数' --cell 2 2 --expect 1.20 --mark a` 在单元格末和表下注明上标。也可用星号或剑号。连续标注按顺序追加。整表说明最后加，省略后三项。核对表注、单位、正文首次引用和续页表头。

## 图表和题注

`type` 支持 `column`、`bar`、`line` 和单系列非负值 `pie`。按需设置 `legend`、`labels`、`minor_horizontal`、`linear_trend`（系列名）或 `font`。`category_header` 和 `source` 写入内嵌工作表首列的表头和数据区下方。

新图表默认宽 127 mm，窄栏自动缩小。可加 `--width-mm 89 --height-mm 55 --align center`。复查缩放后的字号、刻度与图例。

```json
{"title":"交付量（件）","categories":["一月","二月"],"series":{"完成":[42,55]},"type":"column"}
```

```bash
"${native[@]}" chart in.docx chart.docx 1 series.json
"${native[@]}" caption chart.docx cap.docx 2 '交付量' --label 图 --bookmark fig_volume
"${native[@]}" reference cap.docx out.docx 4 '见图处' fig_volume
```

前两步各在指定正文段后插入一段。图下题注 `Fig. 1. …` 用 `--label Fig. --separator '. '`。`caption --above-table` 改用表号，在表前插题注。最后一步替换指定文字，保留 `SEQ`、书签和 `REF` 域。已有文字用 `bookmark in.docx named.docx 3 '附录数据' appendix` 添加书签。`reference` 加 `--page` 插入 `PAGEREF`。移位或重排后[刷新并复核](pagination.md#刷新与验收)。

已有柱形图、条形图或折线图，先查部件与系列名称。示例只改图表显示，保留数据。

```bash
fmt=("${py[@]}" "$S/scripts/chart_format.py")
"${fmt[@]}" list in.docx
"${fmt[@]}" edit in.docx out.docx word/charts/chart1.xml --title '月交付量' --legend bottom --series '完成' --trend linear
```

`--labels center` 在各组显示数值。`--grid major-horizontal` 只改主轴。`--hide-axis right` 隐藏右轴，`--show-axis right` 恢复。`--table keys` 加带图例的数据表。折线图可加 `--drop-lines`、`--high-low-lines` 或 `--up-down-bars`。检查双轴刻度、标签遮挡和图例顺序。

`--monochrome accent5` 以文档主题色 5 生成由深到浅的系列色，可选 `accent1` 至 `accent6` 或 `dk1`。黑白稿再用 `--series '目标值' --dash dash --line-pt 1.5` 区分线型。浅色主网格用 `--grid major-horizontal --grid-color DFE7E8`。

`switch in.docx out.docx word/charts/chart1.xml` 互换类别与系列，重读单元格并更新引用和缓存，保留嵌入工作簿。只支持带文字行列标题、数值常量的连续矩形和统一的系列格式。核对图例、横轴和首末数据点。

改现有图表数值，用 `"${py[@]}" "$S/scripts/chart_format.py" list in.docx` 查部件和数据范围，再用同一脚本的 `set in.docx out.docx word/charts/chart1.xml 'Data!B2' 48`。只改独立工作簿中的数值常量及对应缓存，自动核对工作簿。另查标题、正文与单位。其他工具改过的数据可单独做[工作簿检查](edit.md#结构检查)。
