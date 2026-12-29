---
name: xlsx
description: 创建、读取、编辑或修复 Excel 工作簿（.xlsx、.xlsm、.xltx），处理公式、图表、数据清洗、CSV/TSV 导入、重算和跨文档数字核对。
license: MIT
---

# Excel

## 按影响验证

先看用户要马上看局部效果，还是要直接交付。再看改动会影响哪些结果。保留原件，另存副本。

- **小改**。只说“加粗这列”“把 C 列调宽”“改个错字”，影响局部就直接改。回读目标和邻格或邻列，确认值和格式。无关公式保留原缓存，跳过整表检查、重算和渲染，简短回复。
- **有依赖**。改读数、数量或单价，核对类型、单位和受影响的公式、合计、图表。依赖不明时先查引用。只改一个全局税率也要扩大验证。
- **完整验证**。批量转换、跨表重排、关键公式或共享输入、定稿或一次性交付，按文末验收。宏、外链、签名、控件或透视表先确认能保留。

## 选工具

Bash 中 `S` 是本技能目录。使用 uv 和本机 Python 3.11–3.14。

```bash
py=(uv run --isolated --frozen --no-build --no-python-downloads --project "$S" python -X utf8)
book=("${py[@]}" "$S/scripts/workbook.py")
cells=("${py[@]}" "$S/scripts/cells.py")
"${cells[@]}" input.xlsx 明细 D2 D3
"${cells[@]}" input.xlsx 明细 D2 --bold --color 164152 -o revised.xlsx
"${cells[@]}" input.xlsx 明细 C --width 22 -o wide.xlsx
"${cells[@]}" wide.xlsx 明细 B C D
```

- `cells.py` 用格址读值、公式和直接格式，改字重、斜体、字号、字体色或填色。用列字母读写列宽。自动回读目标，保留公式缓存。富文本看 `runs`，条件格式另查。
- 新建、格式和可编辑图表用 XlsxWriter。大表可用 `constant_memory` 逐行写，先确认不需回写、合并或 Excel 表格。
- 有表头的 CSV / TSV 用 [`import_data.py`](references/workflows.md#导入清单)，默认按文本保留，点名数值列。
- 改已有常量或 [Excel 表格列名](references/workflows.md#表格列名)用 `workbook.py edit`。仅改一处文字时自动排查跨表和共享公式引用。修普通公式或补模板用 [`workbook.py formula`](references/workflows.md#局部修公式)。勿用 openpyxl 回存值版。旧 XLS 先转换副本。见[建表、编辑和导入](references/workflows.md)。
- 输入格标单位，公式用引用、英文函数名和逗号参数。确认相对与绝对地址、空值、日期基准和零分母。金额与百分比保留数值类型。

## 完整验收

按需选择命令，避免重复重算。

```bash
"${book[@]}" inspect input.xlsx
"${book[@]}" check draft.xlsx
"${book[@]}" verify draft.xlsx
"${book[@]}" recalc draft.xlsx final.xlsx
```

- `inspect` 列公式、缺失缓存、错误、表头与常见列引用异常及[共享公式兼容问题](references/workflows.md#修复共享公式)。`check` 还查图表缓存。有数值也可能过期，尤其是默认的 0。
- 对可信普通 XLSX，**只查**用 `verify`，在独立 LibreOffice 配置中重算临时副本，对比已有结果。**需修复**直接用 `recalc`，按表名与地址回填公式结果，刷新支持的图表缓存并复查，原公式和其他部件保留。
- 关键模型用[输入试算](references/workflows.md#输入试算)改变代表性输入，核对结果传导。支持普通、共享、有完整结果区的固定数组及[部分动态数组](references/workflows.md#动态数组)。宏、外链、模拟运算表、透视缓存及专用函数用兼容引擎。不要在主机执行不可信公式。
- 独立验算关键数值，核对首末行、跨表引用、图表标签和打印范围，说明未验证的结果。改 XML 或交付复杂文件时做[结构检查](references/workflows.md#结构检查)。多份材料共用数字时用[跨文档核对](references/workflows.md#跨文档核对)。
