# 文档整理

沿用 [Word](../SKILL.md) 的 `S`、`T` 和 `py`。各例独立，输出到新路径。跨文档操作复核全部受影响内容。

## 读取与交换

可信旧版 DOC 先在独立目录转换，再对照原件。Pandoc 提取的文字不代表分页。

```bash
libreoffice "-env:UserInstallation=file://$T/profile" --headless --convert-to docx --outdir "$T" paper.doc
pandoc "$T/paper.docx" -t markdown --track-changes=all
exchange=(uv run --isolated --frozen --no-build --no-python-downloads --group exchange --project "$S" python -X utf8 "$S/scripts/exchange.py")
"${exchange[@]}" sheet data.xlsx "$T/cells.json" --sheet 记录 --range B2:D6
"${py[@]}" "$S/scripts/native.py" table in.docx table.docx 2 5 3 --data "$T/cells.json"
"${exchange[@]}" csv table.docx "$T/table.csv" --table 1
```

插入时按实际行列数创建 Word 表格。公式取已保存的值，不重算。导出按正文表号，跨列单元格只在首列写值。来自外部的 CSV 以文本方式导入。

## 合稿与比较

```bash
"${py[@]}" "$S/scripts/compose.py" append base.docx other.docx merged.docx
"${py[@]}" "$S/scripts/compose.py" styles in.docx reference.docx styled.docx
"${exchange[@]}" compare before.docx after.docx "$T/diff"
```

- `append` 追加正文段落和表格，重排编号、书签、脚注尾注和链接。沿用主稿分节和同 ID 样式。复核列表层级及表宽。含分节符、图片、域、批注或修订的来源先单独处理。
- `styles` 用参考稿的样式、主题和字体表，不带入正文。检查原稿专用样式、直接格式和换页。DOTX 先转 DOCX 副本。
- `compare` 输出分部件的文字差异和逐页图像差异。两份可信文件须在同一渲染环境比较，需 LibreOffice 和 pdftoppm。只比较文字加 `--text-only`。

## 检查和清理

```bash
q=("${py[@]}" "$S/scripts/quality.py")
"${q[@]}" audit in.docx
"${q[@]}" normalize in.docx body.docx --style Normal --runs
"${q[@]}" mask in.docx masked.docx --pattern '编号[0-9]{6}' --comments
"${q[@]}" repair in.docx repaired.docx
```

- `audit` 标出标题跳级、疑似未套样式的标题、缺说明的图片、首行未标表头的表格和含糊链接。复核提示及阅读顺序。统计仅含直接格式。
- `normalize` 只改顶层正文，跳过复杂段落。`--runs` 清直接字体、字号、颜色、字符间距与突出显示，保留粗斜体。`--paragraphs` 清直接缩进、间距和对齐。`--heading-after-pt 6` 设标题段后距。省略 `--style` 将扩大范围。
- `mask` 按正则遮蔽各部件段内普通文字，批注须加 `--comments`。复核上下文、修订及附件。匿名交稿另做[盲审检查](edit.md#盲审检查)。
- `repair` 补首尾空白保留标记，同步修复可配对的异常批注标识。另做结构检查。

## 编辑限制与水印

```bash
sec=("${py[@]}" "$S/scripts/sections.py")
"${sec[@]}" restrict in.docx review.docx comments
"${sec[@]}" add-watermark in.docx draft.docx --text 草稿
"${sec[@]}" watermarks draft.docx
"${sec[@]}" remove-watermarks draft.docx clear.docx --text 草稿
```

仅在明确要求时设置无密码编辑限制，可选 `readOnly`、`comments`、`forms`、`trackedChanges`，取消用 `off`。不提供保密性，不处理已有密码。文字水印检查各节首页、奇偶页及共享页眉。
