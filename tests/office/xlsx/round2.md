# XLSX 第二轮

基线 `31ccba0`。沿用[首轮](README.md)环境，新增题均为虚构数据。测试按题生成输入，验收独立于写入脚本。反例和同题变体不另计。

| 任务 | 必须保留与验收 | 基线 → 当前 |
|---|---|---|
| L3 样本清单，把 B3 的“收阳”改为“收样” | 19 位编号、邻行和单元格格式不变。另测以等号开头的文字、长编号 | 依赖重算 → 无引擎通过 |
| L4 把分组内 C 列宽度改为 22.5 | B、D 宽度、分组、隐藏列、公式缓存和图形不变。仅目标工作表改变 | 无列宽参数 → 无引擎通过 |
| L5 把合并标题 A1:D1 改为“本月样本” | 标题可见，合并范围和粗体保留。误写 B1 时指出 A1，不出文件 | B1 写入后不可见 → 主格通过，子格拒绝 |
| L6 校准表 F2 改按校准值求和 | 合计 36，均值 12。倍率改为 3、0 再验。保留 D2:D4 共享组、文本框、图表和编号 | 需手改 XML → 单命令通过 |

## 重跑

```bash
flock -s . env OFFICE_TESTS=1 OFFICE_RENDER=1 node --test --test-concurrency=1 tests/office/xlsx/*.test.mjs
```

`local.py` 禁用外部命令。含公式、跨表依赖或图表的改值仍走重算。保护表、无效列号和列宽不生成文件。

`formula.py` 验证仅移除旧计算链及其声明。共享组内写入、缺参数的 `ROUND`、重复地址、外部引用、隐式覆盖常量均拒绝。LibreOffice 26.8.3.1 可算出 `ROUND(D2)`，但 [Excel 要求第二个参数](https://support.microsoft.com/en-us/excel/functions/round-function)。

[公开题](README.md)改用 `formula`，V1 加 `--replace-values`。三份均保留 H4:H11 的 8 个共享公式。C2 改为 H11 对应日期后均返回 10。V2 原税率及 25% 两组各 67 格通过。变体命名为 `<原文件名去扩展名>.changed.xlsx`，与成品同目录，用 `public.py` 原命令加 `--changed` 核对。
