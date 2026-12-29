# Word 编辑回归

日常小改只查目标和邻文。这里用于开发回归，独立于技能安装。`node --test tests/office/docx/docx.test.mjs` 用合成文档离线检查。公式转换需 Pandoc。设 `OFFICE_RENDER=1` 增测表格分页与注号顺序，需 LibreOffice 和 pdftotext。

## 公开题库

固定 [WordEval 1.0.0](https://github.com/microsoft/WordEval/tree/97fbcdad451e1d263810aa671640f7fa682a83e9)。546 道单项各 1 步，96 道组合各 2–14 步。单项也可能改全文，组合也可能只改一个词。`建议首检` 按实际影响标注，定稿仍查全部受影响范围。

从仓库根目录运行。`ROOT` 是上游目录，`T` 是临时目录。输出目录和文件均用新名称。

```bash
py=(uv run --isolated --frozen --no-build --no-python-downloads --project skills/docx python -B -X utf8)
bench=tests/office/docx
"${py[@]}" "$bench/wordeval.py" "$ROOT" "$T/map"
"${py[@]}" "$bench/wordeval.py" "$ROOT" "$T/run" --probe --schemas "$XSD_ZIP"
```

- 盘点校验固定版本、指令与分类，按 `source_key` 匹配组合步骤，生成 `coverage.csv` 和 `inputs.txt`。
- `--probe` 校验 [134 份输入](inputs.sha256)，按[题面编排](probes.py)执行，检查目标和无关内容。只给工具传输入和编辑参数。禁读标准答案、在技能中按题号分支。`--schemas` 可省略，见[结构检查](../../../skills/docx/references/edit.md#结构检查)。
- `checks.jsonl` 记录逐题状态、结构检查与文件摘要。通过后才写 `类型/题号/pred.docx`。`pending.docx` 不计分。
- Windows 交互桌面经授权且 Word 空闲时，在 uv 命令的 `python` 前加 `--group word`，给 `--probe` 加 `--word`，仅刷新可信测试副本。遇到其他窗口停止，不接管、不关闭用户实例。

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
