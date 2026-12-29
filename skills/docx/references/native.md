# 原生对象

用 `native=("${py[@]}" "$S/scripts/native.py")`。段号与 `review.py inspect` 的正文段号相同。每次另存，新增段落后重新定位。

## 脚注和尾注

`"${native[@]}" note in.docx out.docx 2 '原文' '来源说明'` 在唯一匹配后插入脚注。尾注加 `--kind endnote`。优先沿用已有注释样式。只链接注释中的唯一短语用 `--link-text 来源 --url https://example.org/`。用 `--mark '※'` 自定义注号。加 `--after-ref` 时用该段已有自动注号的 XML ID 代替原文。

`note-format in.docx out.docx --number lowerLetter --restart eachSect` 修改文档默认值和各节编号。只改一节加 `--section 2`。中途插注会同步重排正文引用和注释 ID，继续插入前重新定位。用 `review.py check` 检查引用，再看注号、对应内容和分页。

## 列表和链接

`drop-cap in.docx out.docx 2 drop --expect '研究' --lines 3` 在第 2 段前插入原生首字下沉框。`margin` 放在页边距内。只选普通正文，核对首字、前缀和相邻行。可用 `--size` 指定放大字号、`--distance-pt` 设间距。操作后重新定位段号。

`"${native[@]}" list in.docx out.docx 2 outline --through 5 --levels 1,2,2,1` 为连续正文新建独立列表。`decimal` 为数字，`mixed` 为数字、字母、罗马数字，`disc` 为圆点，`article` 为 Article I.、Section 1.01、(a)。最多三级。只改已有直接编号的级别用 `review.py paragraph ... --list-level 2`。

```bash
links=("${py[@]}" "$S/scripts/links.py")
"${links[@]}" add in.docx out.docx 2 '资料' https://example.org/ --label '来源'
"${links[@]}" list out.docx
"${links[@]}" label out.docx named.docx 1 '数据来源' --expect '来源'
"${links[@]}" remove named.docx plain.docx --index 1 --expect '数据来源'
```

`add` 默认给选中文字加链接，`--after --label '新文字'` 在其后另插，加 `--space` 在链接前留一个普通空格。`image in.docx out.docx 1 URL` 按正文行内图片顺序添加。仅接受 HTTP(S) 或 `mailto:`。`list`、`label` 和 `remove --all` 仅处理正文外部文字链接，跳转书签、域、图片链接和页眉另查。

## 公式

```bash
eq=("${py[@]}" "$S/scripts/equations.py")
"${eq[@]}" list in.docx
"${eq[@]}" inline in.docx inline.docx 2 '公式占位' --tex 'x^2+y^2'
"${eq[@]}" insert in.docx display.docx 2 --tex 'y=\frac{a}{b}'
"${eq[@]}" append in.docx longer.docx 1 --expect 'y=' --tex '\sqrt{x}'
```

`inline` 替换文字，`insert` 在段后插独立公式，`placeholder` 在原文后插公式控件，可加 `--prompt '在此处键入公式。'`。用 `replace` 填入占位符。`append` 和 `replace` 用公式序号与 `list` 返回的 `text`，须核对段号和 `elements`。TeX 不加美元符号，可用 `--tex-file`。只将表达式交给 Pandoc 转为 OMML。单个分式可加 `--fraction skw`、`noBar` 或 `small`。检查函数名与参数、上下限和分子分母的嵌套。

`convert in.docx out.docx --index 1 --expect 'x^2' --to professional` 转简单上下标。`linear` 反向转换，`normal`、`math` 切换简单公式的普通文本格式。`--all` 代替序号和预期值，仅用于明确的整篇要求。复杂公式保留原件，按已确认的表达式逐个修改。

## 模板

```bash
"${native[@]}" control in.docx template.docx 2 '待填' AMOUNT
"${native[@]}" controls template.docx
"${native[@]}" fill template.docx filled.docx values.json
```

已有控件直接列出标签。`values.json` 如 `{"AMOUNT":"126 件"}`。只填正文内唯一、可写的单行文本控件，保留首段文字格式。绑定数据、锁定、嵌套和复杂控件交原生编辑器。

## 表格

```bash
"${native[@]}" table in.docx grid.docx 2 3 4 --data rows.json
"${native[@]}" cells grid.docx aligned.docx 1 1 1 2 4 --vertical middle --align center
"${native[@]}" layout aligned.docx sized.docx 1 --distribute columns --outside double
"${native[@]}" merge sized.docx merged.docx 1 1 1 2 --through-row 2
"${native[@]}" unmerge merged.docx out.docx 1 1 1
```

`table` 在段后插入指定行列数，`--data` 可传同尺寸的二维字符串数组。`cells` 依次为表号、上、左、下、右，均从 1 起。`--direction up|down|horizontal` 控制文字方向。`layout` 也可用 `--fit window` 或 `--fit contents`。

`table-styles in.docx` 列出模板表格样式。`layout in.docx out.docx 1 --style TableGrid` 按实际 ID 套用。`--clear-style` 去掉显式样式，保留直接格式。`--preset grid|plain|header|dark|colorful` 优先复用同名定义，缺少时添加可编辑样式，启用表头、首列和隔行底色选项。后三种可加 `--accent 2` 选主题色 1–6。检查直接底色和边框是否遮住样式。

`sort in.docx out.docx 1 2 --header-rows 1 --expect-header 分数 --numeric --descending` 保留首行，按第二列数值降序移动整行。同值顺序不变。默认文本按忽略大小写的 Unicode 顺序，中文无拼音排序。只接受简单表格和非空键。

`grid in.docx out.docx 1 insert-row --at 2 --after --expect 3x3` 在首表第 2 行后插入空行。`insert-column` 插空列，默认插在前面。`split --at 2` 从第 2 行拆表。`delete-row`、`delete-column` 指定 `--at`，`delete-table` 删整表。先核对表号、行列数和待删内容。仅处理规则网格。插列后检查总宽，必要时再调版心。

`merge` 依次为表号、起始行、首列、末列，默认合并一行。仅选普通固定宽度单元格。内容按行移入左上格，保留段落与链接。`unmerge` 按表号、行、列拆开，内容仍在左上格。核对批注、边框和分页。

## 图表和题注

`type` 支持 `column`、`bar`、`line` 和单系列非负值 `pie`。按需设置 `legend`、`labels`、`minor_horizontal` 或 `linear_trend`（系列名）。

```json
{"title":"交付量（件）","categories":["一月","二月"],"series":{"完成":[42,55]},"type":"column"}
```

```bash
"${native[@]}" chart in.docx chart.docx 1 series.json
"${native[@]}" caption chart.docx cap.docx 2 '交付量' --label 图 --bookmark fig_volume
"${native[@]}" reference cap.docx out.docx 4 '见图处' fig_volume
```

前两步各在指定正文段后插入一段。`caption --above-table` 改用表号，在表前插题注。最后一步替换指定文字，保留 `SEQ`、书签和 `REF` 域。已有文字用 `bookmark in.docx named.docx 3 '附录数据' appendix` 添加书签。`reference` 加 `--page` 插入 `PAGEREF`。移位或重排后[刷新并复核](pagination.md#刷新与验收)。

已有柱形图、条形图或折线图，先查部件与系列名称。示例只改图表显示，保留数据。

```bash
fmt=("${py[@]}" "$S/scripts/chart_format.py")
"${fmt[@]}" list in.docx
"${fmt[@]}" edit in.docx out.docx word/charts/chart1.xml --title '月交付量' --legend bottom --series '完成' --trend linear
```

`--labels center` 在各组显示数值。`--grid major-horizontal` 只改主轴。`--hide-axis right` 隐藏右轴，`--show-axis right` 恢复。`--table keys` 加带图例的数据表。折线图可加 `--drop-lines`、`--high-low-lines` 或 `--up-down-bars`。检查双轴刻度、标签遮挡和图例顺序。

`switch in.docx out.docx word/charts/chart1.xml` 互换类别与系列，重读单元格并更新引用和缓存，保留嵌入工作簿。只支持带文字行列标题、数值常量的连续矩形和统一的系列格式。核对图例、横轴和首末数据点。

改现有图表数值，用 `"${py[@]}" "$S/scripts/chart_edit.py" list in.docx` 查部件和数据范围，再用 `set in.docx out.docx word/charts/chart1.xml 'Data!B2' 48`。只改独立活页簿中的数值常量及对应缓存。另查标题、正文与单位。
