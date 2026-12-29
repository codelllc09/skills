# XLSX 首轮验收

后续见[第二轮扩展题](round2.md)、[第三轮原生往返](round3.md)、[第四轮表格和动态数组](round4.md)。

2026-12-29。单题独立验算，不计榜单分。[V1](https://github.com/RUCKBReasoning/SpreadsheetBench#license-and-citation) 标注 CC BY-SA 4.0，[V2 数据卡](https://huggingface.co/datasets/KAKA22/SpreadsheetBench-v2) 标注 MIT。仅取指定输入，原件及参考答案不入库。

| 输入与指令 | 保留项与验收 | 修复前 | 修复后 |
|---|---|---|---|
| [V1 v0.1](https://github.com/RUCKBReasoning/SpreadsheetBench/tree/49b73a94775fb489063f60ca1865e3a650079a79/data) 53174，按完成日期填 A2:A5 | 保留两张表及日期公式。闭区间内返回数字，越界返回 `undefined`。另将 C2 改为最后一期首日 | 3/3 份 | 3/3 份 |
| [V2 Verified](https://huggingface.co/datasets/KAKA22/SpreadsheetBench-v2/tree/639f0bb8ddcc547cc35d40b8270458935cc8da64) Template 05_01，补递延税模板 | 保留期初数、收款、费用和税率。复核三年平衡及现金流，另将 I3 改为 25% | 67/67 格 | 67/67 格 |
| 原创 L1，改正乙通道错引，保留原始读数和甲通道 | 初始均为 24。乙次数改为 7、0、空白，核对能耗及合计。错引及换成常数 24 的反例均须失败 | 2/3 组 | 3/3 组，两反例均拦截 |
| 原创 L2，仅加粗读数 C2:C4 | 禁用外部命令。核对 19 位文本、前导零、富文本、格式、文本框、图表及 D 列公式缓存 | 通过 | 通过，仅工作表和样式表改变 |

## 复核

L1 清空 `记录!B3` 后，`汇总!B3` 含 `t="str"` 和 `<v/>`。原版 `scenarios.py`（Git 对象 `3c6101cb`）把空串读成 `null`，导致预期 `""` 失败、预期 `null` 通过。现按类型区分，缺少 `<v>` 仍报缺缓存。

V1 另查分组。openpyxl 回存会把 `H4:H11` 展开为等价公式。改用局部 XML 写入再重算，三份均保留原共享组，12 个目标值不变。

外链及宏标记在转换前拒绝。动态数组、模拟运算表和透视缓存不支持重算。沙箱内引擎启动受限，本机用独立配置重算已审核副本。公开题和 L1 的基础 XML 通过 Transitional XSD，跳过 `docProps/core.xml`。Excel 原生重开及重算未验。

## 重跑

仓库根目录，Node.js 22.23.4、uv 0.12.10、Python 3.14.7、openpyxl 3.1.5、LibreOffice 26.8.3.1。[Verified 官方流程](https://spreadsheetbench.github.io/blog/spreadsheetbench-2-verified/) 使用 26.8.1，本轮未用官方评分器。

```bash
flock -s . env OFFICE_TESTS=1 OFFICE_RENDER=1 node --test --test-name-pattern='^(xlsx |standalone skills )' tests/office.test.mjs
flock -s . env OFFICE_TESTS=1 OFFICE_RENDER=1 node --test tests/office/xlsx/round1.test.mjs
```

公开题只读复核。分别将原件、已重算成品放在仓库外两个目录，沿用 `{1,2,3}_53174_input.xlsx` 和 `05_01_input.xlsx`。脚本校验原件摘要、公式、缓存和未改值。改日期及税率另在可信副本试算。

```bash
py=(uv run --isolated --frozen --no-build --no-python-downloads --project skills/xlsx python)
"${py[@]}" tests/office/xlsx/public.py v1 "$INPUTS" "$OUTPUTS"
"${py[@]}" tests/office/xlsx/public.py v2 "$INPUTS" "$OUTPUTS"
```

## 共用检查待修

首轮两项均返回 1，未改共用脚本。第二轮已在 XLSX 层处理纯数字文本类别，见[复核结果](round2.md)。

- `"${py[@]}" tests/office/xlsx/repro.py chart`。XlsxWriter 3.3.7 将 L2 的文本批次 `002` 等写入类别 `numRef`，`chart_data.py` 报 `non-numeric chart input`。建议分类标签保留原文，数值系列仍严格校验。
- `"${py[@]}" tests/office/xlsx/repro.py default-type`。仅将主部件类型改用 `Default` 声明，`validate.py` 误报扩展名不匹配。按 [ECMA-376 第 2 部分](https://ecma-international.org/publications-and-standards/standards/ecma-376/) §7.2.3.2.1，建议先取 `Override`，缺省时按扩展名取 `Default`。
