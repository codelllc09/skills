# 局部编辑

优先用 `review.py` 定位和修改。复杂对象用 `"${py[@]}" "$T/edit.py"` 运行自定义脚本。

```python
from docx import Document
doc = Document("input.docx")
p = doc.paragraphs[1]  # 先确认段落与 run
matches = [r for r in p.runs if "预计" in r.text]
assert len(matches) == 1
matches[0].bold = True
doc.save("styled.docx")
```

- `paragraph.text` 整体赋值会丢行内格式和批注锚点。勿覆盖含图、域、分页符的 run。表格、文本框和修订内容不全在 `doc.paragraphs` 中。含链接、控件或修订的单元格勿直接用 `cell.merge`，见[保留内容的合并](native.md#表格)。
- 同一页眉、页脚或图片可能有多处引用。先确认范围，必要时拆开共享关系。保留原目录域、页码、书签和交叉引用。
- 旧 DOC 先转换副本。更新目录或页码需用能计算域的编辑器重新分页。

## 字符与段落

文本框的主内容与兼容副本可能有不同段号。选 `branch=Choice` 的段落，普通改字、插字和字符格式会同步到内容一致的 `Fallback`。有差异或需修订时停止。插入文本框或首字下沉后重新定位。

用 `format` 的 `--font` 和 `--east-asia` 分设西文与中文字体，`--size` 单位为磅。`--underline double --underline-color A00000` 设双下划线，`--script superscript` 设上标。`--ligatures standard` 启用标准连字，需文档声明 Word 2010 扩展并使用支持该特性的字体。`--no-bold` 显式取消加粗，`--clear` 清除直接外观，保留命名样式、语言和可见性。

Word 2010 文字效果也用 `format`。`--outline-color 0070C0 --outline-pt 1 --outline-dash round-dot` 描字边，`--border` 加字符边框。`--gradient FF0000 000000 90` 从上到下渐变，0 度为从左至右。`--color` 改回纯色。`--reflection half --reflection-gap 4` 设半幅倒影和 4 磅间距。`inspect --paragraph` 可回读颜色和渐变节点。LibreOffice 可能省略描边、倒影或只显示纯色，定稿用 Word 核对。

`paragraph` 的 `--style` 套用已有段落样式，`--only-style` 按原样式筛选。原稿直接指定的字号优先。需要沿用样式字号时加 `--inherit-size`，只清除段落标记和普通文本的直接字号。`--line` 为倍数，`--line-pt` 为固定磅数。`--first-line-chars` 按字符，`--left-pt`、`--hanging-pt`、`--before`、`--after` 按磅。`--keep-next` 控制与下段同页。核对命中数，范围包含复杂域时先缩小选区。

## 审阅

```bash
"${review[@]}" comment input.docx marked.docx 2 '原文' '请核对日期' --author 审阅者
"${review[@]}" inspect marked.docx
"${review[@]}" reply marked.docx replied.docx 0 '已核对' --author 作者
"${review[@]}" thread replied.docx resolved.docx 0 resolve --expect '请核对日期'
"${review[@]}" remove-comments resolved.docx open.docx --resolved
"${review[@]}" insert input.docx tracked.docx 2 '原文' '补充文字' --author 作者 --enable-tracking
"${review[@]}" reject tracked.docx reverted.docx --part all
"${review[@]}" accept tracked.docx accepted.docx --part word/document.xml
```

- 用 `inspect` 查批注 ID、父项和已解决状态。`reply` 沿用父项锚点。`thread` 对根批注用 `resolve` 或 `reopen`，保留回复。`remove-comments --thread 0` 删除指定根批注及全部回复，`--resolved` 只删已解决的讨论。省略范围会删除全部批注。接受修订会保留批注。
- `insert` 在匹配文字后插入。`--author` 记录本次修订。仅明确要求改变后续跟踪状态时，增改文字加 `--enable-tracking`，接受或拒绝时加 `--stop-tracking`。
- `accept` 和 `reject` 默认处理正文所有简单文字增删。`--author` 限定作者，`--part all` 扩展至页眉、页脚、脚注和尾注。遇移动、格式修订或段落删除，改用原生审阅功能。
- `check --original` 检查原有修订、超链接目标及撤销新修订后的逐段文本。`--author` 限制新增修订作者。改了非修订内容时单独核对。`check --clean` 遇残留修订或批注返回 1。

## 结构检查

`"${py[@]}" "$S/scripts/validate.py" final.docx` 检查部件、内容类型、关系和 XML。加 `--original input.docx` 分列新增问题和原有问题，默认仅新增问题返回失败。定稿加 `--final` 同时检查原有问题。按标准验收时加 `--schemas "$XSD_ZIP"`，传本地 [ECMA-376 第 4 部分第 5 版](https://ecma-international.org/publications-and-standards/standards/ecma-376/) ZIP 或内含的 Transitional XSD 压缩包。仅检查基础标记，扩展、跳过项和实际渲染另验。
