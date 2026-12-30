---
name: docx
description: 读写 Word 文档（.docx、.dotx），套用模板、局部改字、论文排版、盲审匿名检查、批注与修订。处理分节页码、页眉页脚、目录、引文和参考文献（BibTeX、CSL）、脚注尾注、题注与交叉引用、列表、三线表、链接、内容控件、原生公式和图表、文字效果、文本框、图片与形状。
license: MIT
---

# Word

## 按影响验证

保留原件，写到新文件，按要求交付干净稿、修订稿或批注稿。按影响范围和交付要求选择检查，页数和修改处数不决定验证等级。

- **小改，用户马上看**。位置明确的短文字、局部加粗或缩进，分散多处也默认按小改处理。保存后只回读所有目标的文字、格式和未选邻段。通过即可交付，不转 PDF、不逐页查、不写检查报告。
- **局部可能重排**。改长标题、图片或表格时只看受影响的页和分页边界。发现后文推移再扩大范围。
- **完整验证**。通篇排版、全文替换、定稿或一次性交付，按文末验收。改一个共享样式、节设置、页眉页脚或全局编号也要查全部受影响范围。

## 定位与修改

Bash 中 `S` 是本技能目录，`T` 是本次新建的临时目录。现有命令无法处理时，将自定义脚本放在 `T`，按需[复用共享函数](references/scripting.md)。

```bash
py=(uv run --isolated --frozen --no-build --no-python-downloads --project "$S" python -X utf8)
review=("${py[@]}" "$S/scripts/review.py")
"${review[@]}" inspect input.docx --find '原文'
"${review[@]}" inspect input.docx --part word/document.xml --paragraph 2
"${review[@]}" replace input.docx revised.docx 2 '原文' '新文' --plain
"${review[@]}" batch input.docx corrected.docx --plain --replace 2 '原文' '新文' --replace 8 '去年' '上年'
"${review[@]}" format input.docx styled.docx 2 '原文' --bold --size 13.5 --color 164152
"${review[@]}" paragraph input.docx body.docx 2 --through 18 --body-only --only-style Normal --first-line-chars 2 --line 1.5
```

- 用 `inspect --find` 查最终稿文字，返回部件、段号、命中数和上下文。段号在各 XML 部件内从 1 起，含表格。省略筛选可读各部件和批注。已知位置可直接改。
- 多处换字优先用 `batch`，重复 `--replace 段号 原文 新文`。同一部件内按原稿定位，允许相邻段及同段不重叠选区。一次保存并核对全部目标，任一失败不交付。规则见[局部编辑](references/edit.md)。
- 单段换字、插字、字符格式及常用缩进、间距默认在保存时回读选区、标记和邻段。`--verify` 强制要求支持这项检查。多段段落格式、样式、编号、大纲和段落边框另查。
- `replace` 替换段内唯一命中的普通文字，可跨 run。等长保留各位置格式，变长时保留相同前后缀及相邻格式。只改有变化的最小片段。选区不能跨链接、域、已有修订、换行或锚点。`--part word/header1.xml` 可指定实际存在的页眉等部件。
- `format` 改选中文字。`paragraph` 改段落，范围含两端和表格内段落，`--body-only` 只选顶层正文。先看实际样式，用 `--only-style` 排除标题、题注等。指定段号回读直接格式，`sz` 以半磅计，继承样式另查。
- 修订用 `--author '审阅者'` 取代 `--plain`。优先用指定身份，未指定用中立角色名并告知。批注、回复及接受或拒绝修订见[审阅](references/edit.md#审阅)。
- 仅在要求匿名或清理元数据时做[盲审检查](references/edit.md#盲审检查)。区分投稿副本、署名原稿和参考文献作者。
- DOTX 用 `"${py[@]}" "$S/scripts/package_io.py" input.dotx input.docx` 转副本。签名或宏文档先明确保留要求。
- [原生对象](references/native.md)涵盖注释、列表、表格、模板、超链接、图表与交叉引用。[公式](references/native.md#公式)保留 Word 数学对象，从 TeX 写入时需 Pandoc。图表或公式重排后，复核编号和正文引用。
- [长文档](references/pagination.md)处理分节、页眉页脚、页码、目录和索引。先查继承范围。排版后回读页码和域结果。[引文与文献](references/pagination.md#引文与文献)可保留动态域或另存为排好格式的静态副本。
- [图片与形状](references/drawings.md)处理文本框、形状、无损裁切、替代文字、定位、旋转、环绕、对齐和层叠。先按名称确认对象，再核对所在页。
- [文档整理](references/workflows.md)处理旧版 DOC、表格交换、样式迁移、合稿、无障碍检查、文字遮蔽、编辑限制、水印和版本比较。按需选用。

## 新建

新表默认用可编辑的[三线表](references/native.md#表格)。指定格式、目标期刊或学校模板优先。局部修改保留原表样式。投稿先核对具体期刊和稿件阶段，学位论文另查校规。

简单文档用 python-docx。用默认空白稿新建时，若 `word/settings.xml` 的 `w:zoom` 缺少 `w:percent`，补为 `100` 以通过 XSD。保留已有文稿和模板的视图设置。也可将 Node 22 [示例](scripts/create.cjs)复制到空目录，替换数据、字体和元信息。

```bash
cp "$S"/package*.json "$S/scripts/create.cjs" "$T/"
npm ci --prefix "$T" --ignore-scripts --no-audit --no-fund
node "$T/create.cjs" report.docx
```

用标题样式组织层级和目录，用段距、分页和与下段同页控制排版。表宽、各列宽度和单元格宽度须与可用页宽相符。

## 完整验收

核对作者、批注锚点、数字和图片。修订稿用 `"${review[@]}" check revised.docx --original input.docx --author '审阅者'` 验证新增文字修订可撤回。干净稿用 `check final.docx --clean`。可信文档用 LibreOffice Writer 和 pdftoppm 预览。

```bash
"${py[@]}" "$S/scripts/preview.py" report.docx "$T/view"  # 局部可加 --pages 2,4-6,9，按原页码命名
```

逐页看缺字、孤立标题、跨页表格、裁切和页码。修正后复核受影响范围，无法渲染时指出未验项。`check` 包含 Word 和内嵌 XLSX 结构检查。需分辨原有问题或按 XSD 验收时用 [validate_docx.py](references/edit.md#结构检查)。排查兼容性问题时查[公开问题清单](references/issues.md)。
