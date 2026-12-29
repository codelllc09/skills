# 长文档

用 [SKILL.md](../SKILL.md) 的 `py` 和 `S`。每步输出到新文件。增删段落后重新定位，正文段号包含表内段落。

## 分节与页码

```bash
sec=("${py[@]}" "$S/scripts/sections.py")
"${sec[@]}" list in.docx
"${sec[@]}" split in.docx split.docx 8
"${sec[@]}" set split.docx front.docx 1 --number lowerRoman --start 1
"${sec[@]}" set front.docx body.docx 2 --number decimal --start 1 --paper a4
"${sec[@]}" story body.docx paged.docx 2 footer --text '第 {PAGE} 页' --align center
"${sec[@]}" list paged.docx
```

- `split` 在指定正文段后另起一节。`--type oddPage` 另起奇数页。只换页用 `break in.docx out.docx 3 '原文'`，加 `--blank` 插两次分页。
- `set` 按节号修改。横向附录用 `--orientation landscape --start continue`。`--different-first` 启用首页，`even-odd in.docx out.docx on` 在全文启用奇偶页。先查各节的备用页眉页脚。
- `story` 选 `header` 或 `footer`，`--variant default|first|even`。`--text` 支持制表符、`{PAGE}`、`{NUMPAGES}`、`{SECTION}`、`{SECTIONPAGES}` 和 `{FILENAME}`。`{TITLE}`、`{AUTHOR}` 绑定已有文档属性，确认允许展示再用。`--style` 选已有段落样式。
- 有内容时整段覆盖需 `--replace`。`--clear` 留空，`--link` 恢复继承。默认保留后续节原有内容，`--follow` 让后续继承节一同改变。`uses` 大于 1 表示共享。局部改字先 `story ... 2 header --detach`，再用 `list` 返回的新 `part` 调 `review.py replace --part`。明确要改所有引用才用 `--all-linked`。
- `body-number in.docx out.docx 4 --text '{PAGE}'` 只用空正文段。`remove-watermarks` 仅移除能识别的 Word 文字水印。

## 目录与文献

```bash
toc=("${py[@]}" "$S/scripts/contents.py")
"${toc[@]}" list in.docx
"${toc[@]}" add in.docx toc.docx 4 --depth 3 --title '目录'
bib=("${py[@]}" "$S/scripts/citations.py")
"${bib[@]}" list in.docx
"${bib[@]}" cite in.docx cited.docx SourceTag --paragraph 8 --match '引用位置'
"${bib[@]}" add cited.docx refs.docx --title '参考文献'
```

目录插在指定段前，收录顶层正文的标题与大纲级别。已有目录优先刷新。`remove ... --index 1` 仅删独占段落的目录。`review.py paragraph ... --style Heading2 --inherit-size` 可让直接字号改为继承标题样式。核对模板中的实际样式 ID。

引文只用本文档已有来源的标签。`cite` 加 `--after` 保留选中文字，或用 `--before 1` 在文首另起一段。`add` 默认在文末追加文献表，`--before 8` 可指定位置。用 `--paragraph 8 --match '原文'` 会在匹配处后分段，插入不带标题的独立文献表。`style in.docx out.docx APA` 支持 APA 第 6 版、MLA 第 7 版和 IEEE。核对学校要求的版本。

## 刷新与验收

目录、文献与页码在排版前可能空白或过期。仅在已授权的 Windows 交互桌面上对可信副本运行。按需选开关，有其他 Word 实例时停止。不要关闭用户的窗口。

```powershell
uv run --isolated --frozen --no-build --no-python-downloads --group word --project "$S" python -X utf8 "$S/scripts/word_refresh.py" toc.docx final.docx --toc --references --pdf final.pdf
```

`--toc` 重建目录和页码，`--references` 更新正文序号与引用，`--index` 更新索引，`--bibliography` 更新引文和文献。命令在临时副本上另存并重开，再核对分页、对象数量和原件摘要。Word 可能重写其他部件，保留编辑前副本。检查每节首尾、目录页号、引文、注号、交叉引用与横向页。没有桌面 Word 时明确说明哪些域尚未刷新。
