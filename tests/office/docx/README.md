# Word 编辑回归

日常小改只查目标和邻文。这里用于开发回归，独立于技能安装。`node --test tests/office/docx/docx.test.mjs` 用合成文档离线检查。公式转换和引文排版需 Pandoc。设 `OFFICE_RENDER=1` 增测分页、表宽、题注、式号、引文、图表和页眉位置，需 LibreOffice、pdftoppm 和 pdftotext。

## 小改回归

`test_local_edits.py` 检查查找、同段和相邻段多处修改及修订回退。`test_variants.py` 改变文字切分、定位符、换行和书签位置，另在保存环节注入错稿，检查拒绝及清理。`test_review_methods.py` 覆盖修订和批注。`test_workflows.py` 覆盖文档级操作。

`test_embedded.py` 检查内嵌工作簿及坏表引用。`test_preview.py` 将离散页与整稿对应页逐一比对。`test_interop.py` 覆盖[公开问题清单](../../../skills/docx/references/issues.md)中的跨编辑器用例。完整回归需[标准文件目录](../../../skills/docx/references/edit.md#结构检查)、渲染工具和交换依赖。只传第 4 部分 ZIP 时跳过 `test_opc.py` 中依赖扩展目录的用例。

```bash
OFFICE_RENDER=1 OFFICE_SCHEMAS="$SCHEMAS" uv run --isolated --frozen --group exchange --project skills/docx python -B -m unittest discover -s tests/office/docx
```

## 期刊格式题

[题库](test_journals.py)使用自拟数据，按公开作者指南摘取可验证要求。每题编辑后另存一份带有单处错误的反例。两份文件都要通过结构检查，重开后只有正确文件应通过该题。只测列出的能力，独立于 WordEval。期刊未规定的线宽不计分。

| 题号 | 来源 | 验收 | 反例 |
|---|---|---|---|
| J01 | [IEEE 编辑手册](https://journals.ieeeauthorcenter.ieee.org/wp-content/uploads/sites/7/IEEE-Editorial-Style-Manual-for-Authors.pdf) | 表号居中，罗马数字，表题另起一行 | 缓存显示 I，刷新后变 1 |
| J02 | [Springer · IMMI](https://media.springer.com/full/springer-instructions-for-authors-assets/pdf/40192_Integrating%20Materials%20and%20Manufacturing%20Innov_Aug_2025.pdf) | 阿拉伯数字按首次引用排序，使用纯文本 | 首次引用指向表 2 |
| J03 | 同上 | 小写上标与表下说明配对 | 标记落在基线 |
| J04 | [Nature Communications](https://www.nature.com/documents/ncomms-formatting-instructions.pdf) | 黑白可编辑表，未声明强调的数值用常规字形 | 数据加粗 |
| J05 | [Engineering](https://www.sciencedirect.com/journal/engineering/publish/guide-for-authors) | 可编辑、无竖线和底纹 | 恢复列间线 |
| J06 | [PLOS ONE](https://journals.plos.org/plosone/s/tables) | 紧跟首次引用段，表题在上、说明在下 | 中间插入无关段落 |
| J07 | [Nature 主图中的表](https://www.nature.com/documents/Final_guide_to_authors.pdf#page=5) | 单栏宽 89 mm，表头上下及表底有横线 | 列宽之和与表宽不符 |
| J08 | [IEEE 编辑手册](https://journals.ieeeauthorcenter.ieee.org/wp-content/uploads/sites/7/IEEE-Editorial-Style-Manual-for-Authors.pdf) | 图下 `Fig. 1.`，正文引用不含题文，保留原图 | 把图题移到图上 |
| J09 | [Engineering](https://www.sciencedirect.com/journal/engineering/publish/guide-for-authors) | 行内简单比值用可编辑的 `x/y` | 清空公式内容 |
| J10 | [PLOS ONE](https://journals.plos.org/plosone/s/submission-guidelines) | 跨页连续行号和页码 | 第二页行号重新开始 |
| J11 | 同上 | 双栏稿转为单栏、双倍行距 | 将倍数错写为固定值 |
| J12 | [IEEE 编辑手册](https://journals.ieeeauthorcenter.ieee.org/wp-content/uploads/sites/7/IEEE-Editorial-Style-Manual-for-Authors.pdf#page=24) | 公式连续编号、括号靠右，前插后同步正文引用 | 第二个公式仍被引为 (1) |
| J13 | [PLOS ONE](https://journals.plos.org/plosone/s/submission-guidelines) | 方括号按首引编号，重复及合引一致 | 重复引用产生新编号 |
| J14 | 同上 | 七位作者列前六位再加 et al. | 少列第六位 |
| J15 | [BDJ Open](https://www.nature.com/bdjopen/authors-and-referees/preparing-your-manuscript) | 句点后引文上标 | 上标退回基线 |
| J16 | [PLOS ONE 图件](https://journals.plos.org/plosone/s/figures) | 前插图题后更新首引和重复引用 | 只更新图题 |
| J17 | [Springer · IMMI](https://media.springer.com/full/springer-instructions-for-authors-assets/pdf/40192_Integrating%20Materials%20and%20Manufacturing%20Innov_Aug_2025.pdf) | 表格按首引重排后定号，保留可编辑数据 | 外观相同但残留 REF |
| J18 | [Nature 图件](https://research-figure-guide.nature.com/figures/building-and-exporting-figure-panels/) | 单栏图宽 89 mm，保留内嵌数据和标签 | 使用 127 mm 默认宽度 |
| J19 | [Nature 双匿名审稿](https://www.nature.com/documents/nr-double-blind-peer-review.pdf) | 清除作者和最后修改者，保留标题与正文 | 仅恢复最后修改者 |
| J20 | 同上 | 清理跨格式署名和页眉单位 | 页眉残留单位 |
| J21 | 同上 | 清除图表标题中的署名，保留内嵌数据 | 图表标题恢复署名 |
| J22 | [Age and Ageing](https://academic.oup.com/ageing/pages/General_Instructions) | 去掉行号及仅含页码的页脚，保留分页 | 重新启用行号 |

仅跑这组用 `uv run --isolated --frozen --project skills/docx python -B -m unittest discover -s tests/office/docx -p test_journals.py -v`。`OFFICE_SCHEMAS` 指向[标准文件目录或 ZIP](../../../skills/docx/references/edit.md#结构检查)可加验结构。定稿另查目标刊当前要求。学位论文按学校模板。

## 公开题库

固定 [WordEval 1.0.0](https://github.com/microsoft/WordEval/tree/97fbcdad451e1d263810aa671640f7fa682a83e9)。546 道单项各 1 步，96 道组合各 2–14 步。单项也可能改全文，组合也可能只改一个词。`建议首检` 按实际影响标注，定稿仍查全部受影响范围。

从仓库根目录运行。`ROOT` 是上游目录，`T` 是临时目录，`SCHEMAS` 是已准备的标准文件目录或 ZIP。输出目录和文件均用新名称。

```bash
py=(uv run --isolated --frozen --no-build --no-python-downloads --project skills/docx python -B -X utf8)
bench=tests/office/docx
"${py[@]}" "$bench/wordeval.py" "$ROOT" "$T/map"
"${py[@]}" "$bench/wordeval.py" "$ROOT" "$T/run" --probe --schemas "$SCHEMAS"
```

- 盘点校验固定版本、指令与分类，按 `source_key` 匹配组合步骤，生成 `coverage.csv` 和 `inputs.txt`。
- `--probe` 校验 [134 份输入](inputs.sha256)，按[题面编排](probes.py)执行，检查目标和无关内容。只给工具传输入和编辑参数。禁读标准答案、在技能中按题号分支。`--schemas` 可省略，见[结构检查](../../../skills/docx/references/edit.md#结构检查)。
- `checks.jsonl` 记录逐题状态、结构检查与文件摘要。通过后才写 `类型/题号/pred.docx`。`pending.docx` 不计分。
- Windows 交互桌面经授权且 Word 空闲时，在 uv 命令的 `python` 前加 `--group word`，给 `--probe` 加 `--word`，仅刷新可信测试副本。遇到其他窗口停止，不接管、不关闭用户实例。
- 续跑加 `--reuse-refresh "$T/previous-run"`。只复用 `refreshed.jsonl` 中题号、操作和刷新前后摘要均匹配的答卷。重新检查域与结构，记录来源。未命中仍待刷新，加 `--word` 才调用桌面。
- 单项 101、138 和组合 17 可另跑 `"${py[@]}" "$bench/field_probes.py" "$ROOT" "$T/run" "$T/preview" --ieee-csl "$T/ieee.csl" --schemas "$SCHEMAS"`。用本机 [IEEE CSL](https://github.com/citation-style-language/styles/blob/master/ieee.csl)，校验版本摘要。只写离线预览，不改原记录或生成评分答卷。

## 分批原生验收

```bash
score=("${py[@]}" "$bench/native_results.py")
"${score[@]}" batch "$ROOT" "$T/run" "$T/part1" --limit 20
# 在独立的 Windows 测试环境中按上游说明评测 part1，得到原始评分文件
"${score[@]}" compact "$T/results.json" "$T/first.json"
"${score[@]}" verify "$ROOT" "$T/run" "$T/summary.csv" "$T/first.json"
"${score[@]}" batch "$ROOT" "$T/run" "$T/part2" "$T/first.json" --limit 20
```

[上游原生评测](https://github.com/microsoft/WordEval/blob/97fbcdad451e1d263810aa671640f7fa682a83e9/README.md#evaluate-predictions)使用 `word_object`。`batch` 只复制已检查、尚无判定的答卷，不启动 Word。后续可传多个不重叠的脱敏报告。`verify` 核对版本、题号、答卷摘要和全题库分母。失败与运行错误保留，未提交不得分。中断日志另存，不冒充完整评分文件。

`batch` 可加 `--history matched-receipts.jsonl --first A298 A196 C080` 排定复测顺序。历史逐行记录含 `id`、`key`（如 `a298`）、`sha256`、`s`（`passed`、`failed` 或 `error`）和 `official`（完整批次标记）。默认仅跳过完整批次同卷通过项。开发续测可加 `--incremental` 跳过中断批次同卷通过项。历史记录不参与 `verify` 计分。

## 2026-12-30 复核

本地检查 **514/642**（单项 442，组合 72）。499 题直接通过，14 题复核同卷域结果，组合 17 经 Word 刷新后重开复核。116 题未编排，12 题仅覆盖部分操作。扩展 XSD 发现 37 份原有 `b:Sources` 问题及 34 份原有内嵌工作簿提示。后者的工作簿与输入逐字节一致。未新增结构问题。

桌面 Word 在副本上另存重开 7 份。30 页稿的 5 处改字及页码正确。审阅稿的编号、批注回复、脚注和跨页表头通过。图表与内嵌工作簿的 3 个值一致。另存重开本身不计入上游评分。

单项 298 在 Word 16.0.20625.20254 的 `word_object` 复测由失败转为通过。仅移除样式会保留垂直居中。用原生命令 `TableStyleClear` 对照公开输入和两张合成表后，改用 [`--clear-formatting`](../../../skills/docx/references/native.md#表格)。新旧两批各只提交这一题，641 题未提交。

另有同卷历史通过 201 份，含完整批次 35 份、中断批次 166 份，仅供排程。其余 312 份无同卷判定。三线表默认值影响的单项 196–199 和组合 80、82 尚待原生判定。单项 315 和组合 21 仅查主题色及系列明暗，未确认 Word 图库预设。单项 316 暂不计入。

## 2026-12-29 记录

| 本地检查 | 单项 | 组合 | 合计 |
|---|---:|---:|---:|
| 通过 | 423 | 70 | 493 |
| 需桌面刷新 | 14 | 1 | 15 |
| 仅部分操作 | 0 | 13 | 13 |
| 缺少入口 | 109 | 12 | 121 |

15 份中有 12 份用 Word 刷新并回读，计入后本地通过 505 份。34 份沿用输入的 `customXml/item1.xml` 结构问题，未新增。脚本由人工编排，不能推算自动读题成功率。

旧版原生通过 226/260，全题库为 226/642。本版按题号和整份答卷 SHA-256 核对，197 份旧版同卷和 11 份新测答卷中共 207 份通过，1 份未通过。含中断批次的逐题记录，完整复测尚未结束。

续测先刷新单项 101、138 与组合 17，再查单项 298 清除表格样式和 59 多级列表。另有 297 份答卷待原生判定，按可用时长分批，保留全部失败记录。

环境为 Python 3.14.7、Pandoc 3.7.0.2、LibreOffice 26.8.3.1。原生验收为 Windows 11、Python 3.12.7、Word 16.0.20625.20254。用自拟六页样稿复查了四节起始页、目录、交叉引用与横向附录。

数据来自 Park 等的 [WordEval](https://microsoft.github.io/WordEval/)，适用 [CDLA-Permissive-2.0](https://github.com/microsoft/WordEval/blob/97fbcdad451e1d263810aa671640f7fa682a83e9/DATA_LICENSE)。
