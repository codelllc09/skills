# 建表和编辑

## 新建

```python
import xlsxwriter
with xlsxwriter.Workbook("draft.xlsx", {"strings_to_formulas": False, "strings_to_urls": False}) as wb:
    ws = wb.add_worksheet("明细")
    head = wb.add_format({"bold": True, "font_color": "#FFFFFF", "bg_color": "#164152"})
    money = wb.add_format({"num_format": "#,##0.00"})
    ws.write_row("A1", ["品名", "数量", "单价（元）", "金额（元）"], head)
    ws.write_row("A2", ["样品", 3])
    ws.write_number("C2", 14, money)
    ws.write_formula("D2", "=B2*C2", money, 3 * 14)
    ws.set_column("A:D", 18)
    ws.freeze_panes(1, 0)
    ws.autofilter("A1:D2")
```

用 `add_chart`、`add_series` 和 `insert_chart` 建原生图。公式引用用验算过的缓存值。`recalc` 支持直接引用本工作簿单行、单列的普通图表，结构化引用、分层类别、透视图另查。

## 修改和导入

可信 XLSX 改已有常量用 `"${book[@]}" edit input.xlsx changes.json draft.xlsx`。`changes.json` 如 `{"明细!B2":4,"明细!A2":"0012345678901234567"}`。按 JSON 类型写值，字符串不执行，`null` 清空。合并格改左上角。

- 简单单表无公式，或只改一处文字、公式缓存齐全且能排除依赖时，跳过重算。也查隐藏表及共享组内的相对引用。依赖不明时在 LibreOffice 副本重算。
- 富文本用 `cells.py` 看 `runs`，用 `edit` 传完整新文字。仅改一个格式段内的文字，保留各段字形及共用原文的邻格。跨段、交界插字、删整段或带注音时停止。
- 编号含 `_x0041_` 等片段时，直接传原文。编辑和导入会处理 Excel 转义，用 `cells.py` 回读。
- 多行文字仅在临时重算副本中用常量表达式保留换行。若有 `ISFORMULA`、`FORMULATEXT`、`CELL` 等依赖格类型的公式，改用原生引擎。文本结果含转义序列时才另用 FODS 核对。
- `validation=local` 只回读改动部件。`validation=charts` 另刷新并复核直接引用改动格的图表系列及名称。用 `cells.py` 看目标和邻格。无关缓存保持原状，定稿用 `check` 检查所有图表。
- 已设日期格式的格可用 `{"周转!B2":{"date":"2024-02-29"}}`，按工作簿的 1900 或 1904 基准换算。`trial` 的 `set`、`expect` 同样写。纯字符串仍是文本。只支持日期，带时分秒的结果另核。
- `cells.py` 的 `--width` 使用文件中的列宽值，保留相邻列、隐藏和分组设置。未显式设宽的列返回 `null`。显示宽度受字体影响。

下例仅用于已确认可往返的简单文件。

```python
from openpyxl import load_workbook
book = load_workbook("input.xlsx", data_only=False, rich_text=True)
sheet = book["明细"]
assert sheet["D2"].value == "=B2*C2"
sheet["B2"] = 4
book.save("draft.xlsx")
```

- openpyxl 回存可能丢失形状、清空缓存或展开共享公式。仅改字形或填充用 `cells.py`。
- 改值后按影响范围重算，重开 `data_only=True` 版本核对结果。公式空串在 XML 中为 `t="str"` 和 `<v/>`，缺少 `<v>` 表示无缓存。
- XLTX 用 `"${py[@]}" "$S/scripts/package_io.py" input.xltx input.xlsx` 转副本。XLSM 用 `keep_vba=True` 另存同类文件，核对控件、签名和图形。增删行列后核对名称、数据验证、公式和图表范围。

## 表格列名

用 `edit` 改表头，如 `{"收样!B3":"实收数量"}`。简单表同步列定义，涉及结构化引用时同步计算列模板、公式、定义名称等并重算。核对该列、合计行和跨表结果。普通文字和其他表的同名列保持原样。

限普通 Excel 表和无歧义的列引用。新名须非空且唯一，避免 `[]#'@` 等转义字符。间接寻址、切片器、外接表或复杂语法改用原生引擎。数量等输入仍用 `edit` 或 `trial`，仅在计算副本补全当前行引用。

合计行标签用字符串（如 `"15"`），用 `null` 同时清空标签和定义。改合计公式用原生引擎。

## 动态数组

- 改无关标题用 `edit`，保留原溢出区。改筛选条件要改源格，别覆盖结果格。
- `check` 查元数据、范围和缓存。`checked_spills` 是独立验算的首格数。`stale_spills` 报错值或范围变化，`unchecked_spills` 列未验首格，两者最多列 10 个。
- 单表且全部公式可独立验算时，`edit`、`trial` 支持 `FILTER`、单列整数排序去重（`SORT`、`UNIQUE`）、整数序列（`SEQUENCE`）及溢出区的 `SUM`、`COUNT`、`ROWS`、`COLUMNS`。限本表常量和直接引用，见[支持的表达式](../scripts/spill_values.py)。
- `FILTER` 可按整数或简短状态文字筛选，如 `=FILTER(A3:B8,C3:C8=$C$1,"")`。改 C1 后检查结果行和合计。文字限同类比较 `=`、`<>`，区分尾随空格，英文字母忽略大小写。混合类型交给 Excel。
- `validation=spills` 表示已回读验算，`resized` 列出变化的结果区。只在模板既有行和范围内伸缩。旧值可疑、有占位、混合公式或未验项时用 Excel 复核，勿用 LibreOffice 的 `recalc` 或 `verify` 代替。

## 导入清单

`"${py[@]}" "$S/scripts/import_data.py" intake.tsv output.xlsx --number 浓度 --sheet 收样`。适用等列数、有表头的 CSV / TSV。默认 UTF-8，可指定 `--encoding`。仅将 `--number` 点名的列转为数值，可重复指定。编号、时区、公式样式的文字和网址按原文保存。逐行回读，字段超长或数值超过 15 位时报错。

## 局部修公式

仅用于已审核的可信 XLSX。将 `{"校准!F2":"=SUM(D2:D4)"}` 写入 `formulas.json`，运行 `"${book[@]}" formula input.xlsx formulas.json fixed.xlsx`。自动移除失效计算链，在副本重算并回填，不必再跑 `recalc`。

- 默认只替换普通公式或填已有空格。模板省略了空格时加 `--fill-missing`，限已声明范围内的既有行。把常量改成公式才加 `--replace-values`。共享组和数组区内不写。
- 用本工作簿 A1 引用及[支持的函数](../scripts/formulas.py)。不接受名称、结构化引用或外部引用。核对依赖结果，关键公式再试算。外来文字始终用 `edit`。

## 修复共享公式

`check` 报 `incompatible_shared` 时，共享组内的 A1 引用显式写了表名，部分 Excel 版本可能打不开。普通跨表公式和字符串中的 `!` 不受影响。

仅在需要修复的可信副本上用 `"${book[@]}" repair-shared input.xlsx fixed.xlsx`。只展开受影响的组，按相对和绝对地址逐格生成普通公式，再用 LibreOffice 重算。限完整矩形组和上节支持的公式。复核首末格及改输入后的结果，面向 Excel 交付时用原生引擎复验。

## 输入试算

`"${book[@]}" trial model.xlsx cases.json` 在独立副本中逐组试改输入，重算后比对预期输出，失败返回 1。先按原始数据独立验算，至少选一组能让结果变化的输入，防止常数冒充公式。`expect` 区分空白 `null`、公式空串 `""`、零和布尔值。可加非负绝对误差 `tolerance`。只改样式时跳过。

```json
[
  {"set":{"明细!B2":4},"expect":{"明细!D2":56}},
  {"set":{"明细!B2":0},"expect":{"明细!D2":0}},
  {"set":{"明细!B2":null},"expect":{"明细!D2":0}}
]
```

## 跨文档核对

将清单与成品放在同一目录，用 `"${py[@]}" "$S/scripts/reconcile.py" checks.json`。源表须有已核实的数值，公式缓存可能过期时先验证。

```json
{"book":"final.xlsx","checks":[{"cell":"明细!D2","expected":42,"targets":[
  {"file":"report.docx","text":"金额{value}元"},
  {"file":"deck.pptx","page":2,"text":"金额{value}元"},
  {"file":"report.pdf","page":1,"text":"金额{value}元"}
]}]}
```

`expected` 为可选独立验算值。目标可加 `"scale":100,"places":1` 做百分比换算和四舍五入。限定唯一上下文，匹配 Word 正文最终稿、PPT 实际页序的段落或 PDF 文本行（需 pdftotext）。找不到、多次命中或数值不符会报错。图片、图表与扫描页另核。

## 结构检查

`"${py[@]}" "$S/scripts/validate.py" final.xlsx` 检查部件、内容类型、关系和 XML。加 `--original input.xlsx` 分列新增问题和原有问题，默认仅新增问题返回失败。定稿加 `--final` 同时检查原有问题。按标准验收时加 `--schemas "$XSD_ZIP"`，传本地 [ECMA-376 第 4 部分第 5 版](https://ecma-international.org/publications-and-standards/standards/ecma-376/) ZIP 或内含的 Transitional XSD 压缩包。仅检查基础标记，扩展、跳过项和实际渲染另验。
