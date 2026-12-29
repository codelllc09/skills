---
name: xlsx
description: 创建、读取、编辑或修复 Excel 工作簿（.xlsx、.xlsm、.xltx），处理公式、图表、数据清洗、CSV/TSV 导入、重算和跨文档数字核对。
license: MIT
---

# Excel

## 按影响验证

只点一两处、影响局部且未要求定稿，默认按小改处理，无需追问。保留原件，另存副本。

- **小改，用户马上看**。局部加粗、改颜色或列宽，保存后只回读目标格式、值和相邻格。若原有公式，用能保留缓存的方式编辑。无需全表扫描、重算、渲染或长报告。
- **局部改值**。核对数据类型、单位和直接依赖的公式、合计、图表。检查范围随依赖扩大。只改一格也可能影响全表。
- **完整验证**。批量转换、大范围重排、关键公式或共享输入、定稿或一次性交付，按文末验收。原件有宏、外链、签名、控件或透视表时先确认工具能保留它们。

## 选工具

Bash 中 `S` 是本技能目录。使用 uv 和本机 Python 3.11–3.14。

```bash
py=(uv run --isolated --frozen --no-build --no-python-downloads --project "$S" python -X utf8)
book=("${py[@]}" "$S/scripts/workbook.py")
cells=("${py[@]}" "$S/scripts/cells.py")
"${cells[@]}" input.xlsx 明细 D2 D3
"${cells[@]}" input.xlsx 明细 D2 --bold --color 164152 -o revised.xlsx
```

- `cells.py` 读取值、公式和直接格式，未写入的格返回 `exists=false`。可改已有格的字重、斜体、字号、字体色和填充色并自动回读。只改目标表和样式表，保留公式缓存。条件格式及富文本显示另查。
- 新建、格式和可编辑图表用 XlsxWriter。大表可用 `constant_memory` 逐行写，先确认不需回写、合并或 Excel 表格。
- 改已有输入常量优先用 `workbook.py edit`，避免另存时丢失形状或清空缓存。读取或编辑简单文件可用 openpyxl，勿回存值版。旧 XLS 先转换副本。见[建表、编辑和导入](references/workflows.md)。
- 输入格标单位，公式用引用、英文函数名和逗号参数。确认相对与绝对地址、空值、日期基准和零分母。金额与百分比保留数值类型。

## 完整验收

按需选择命令，避免重复重算。

```bash
"${book[@]}" inspect input.xlsx
"${book[@]}" check draft.xlsx
"${book[@]}" verify draft.xlsx
"${book[@]}" recalc draft.xlsx final.xlsx
```

- `inspect` 列公式、缺失缓存及错误数。`check` 还查图表缓存。有数值也可能过期，尤其是默认的 0。
- 对可信普通 XLSX，**只查**用 `verify`，在独立 LibreOffice 配置中重算临时副本，对比已有结果。**需修复**直接用 `recalc`，按表名与地址回填公式结果，刷新支持的图表缓存并复查，原公式和其他部件保留。
- 关键模型用[输入试算](references/workflows.md#输入试算)改变代表性输入，核对结果传导。支持普通、共享和有完整结果区域的固定数组公式。宏、外链、动态溢出、模拟运算表、透视缓存及专用函数用兼容引擎。不要在主机执行不可信公式。
- 独立验算关键数值，核对首末行、跨表引用、图表标签和打印范围，说明未验证的结果。改 XML 或交付复杂文件时做[结构检查](references/workflows.md#结构检查)。多份材料共用数字时用[跨文档核对](references/workflows.md#跨文档核对)。
