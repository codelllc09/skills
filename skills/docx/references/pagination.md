# 长文档

用 [SKILL.md](../SKILL.md) 的 `py` 和 `S`。每步输出到新文件。增删段落后重新定位，正文段号包含表内段落。

## 分节与页码

`set in.docx out.docx 1 --margins-mm 25 20 25 20` 按上、右、下、左设置第 1 节。核对栏宽、装订线和页眉页脚距离。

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
- 封面后接正文，先看分节符、手动分页和正文段前分页。已能另起一页就直接接正文。预览交界页，保留有意留白和奇偶页要求。
- `rule in.docx out.docx 3 '原文' --thickness-pt 1 --color 333333` 在匹配后分段，插入栏宽横线。
- `set` 按节号修改。横向附录用 `--orientation landscape --start continue`。`--different-first` 启用首页，`even-odd in.docx out.docx on` 在全文启用奇偶页。先查各节的备用页眉页脚。
- 审稿连续行号用 `set in.docx out.docx 1 --line-numbers continuous`，逐节设置，再加页眉页脚。另可选 `newPage`、`newSection` 或 `off`。用 `list` 查 `line_numbers`，跨页核对行号和页码。
- `set ... 1 --columns 1` 改为单栏。等宽双栏用 `--columns 2 --gap-pt 18`，会覆盖该节原分栏。复查手动分栏符和图表宽度。双倍行距用 `review.py paragraph ... 1 --through 3 --line 2`。
- `story` 选 `header` 或 `footer`，`--variant default|first|even`。`--text` 支持制表符、`{PAGE}`、`{NUMPAGES}`、`{SECTION}`、`{SECTIONPAGES}` 和 `{FILENAME}`。`{TITLE}`、`{AUTHOR}` 绑定已有文档属性，确认允许展示再用。`--style` 选已有段落样式。
- 有内容时整段覆盖需 `--replace`。`--clear` 留空，`--link` 恢复继承。默认保留后续节原有内容，`--follow` 让后续继承节一同改变。`uses` 大于 1 表示共享。局部改字先 `story ... 2 header --detach`，再用 `list` 返回的新 `part` 调 `review.py replace --part`。明确要改所有引用才用 `--all-linked`。
- `body-number in.docx out.docx 4 --text '{PAGE}'` 只用空正文段。`remove-watermarks` 仅移除能识别的 Word 文字水印。
- `story in.docx out.docx 1 header --zones '短标题' '章名' '{PAGE}'` 分别靠左、居中、靠右。空位传 `''`。要三个可填控件用 `--blank-three '待填'`。跨节页宽不同时逐节设置。

## 目录

```bash
toc=("${py[@]}" "$S/scripts/contents.py")
"${toc[@]}" list in.docx
"${toc[@]}" add in.docx toc.docx 4 --depth 3 --title '目录'
```

目录插在指定段前，自动收录正文标题和大纲级别。已有目录优先刷新。`review.py paragraph ... --style Heading2 --inherit-size` 可恢复标题继承字号。先查模板中的样式 ID。

要自行填标题和页码用 `manual in.docx out.docx 4`。加 `--entries rows.json` 可直接填入 `[[1,"前言","iv"],[2,"方法",7]]`。手动目录不会随正文更新。`remove ... --index 1` 删除独立目录，先用 `list` 查序号。

只需跳转时用 `links in.docx out.docx 4 --depth 2`，不生成页码。`--back '返回目录'` 会在各级标题末尾加链接，影响标题文字，按需选用。

## 书签与引用

`native.py bookmark in.docx b.docx 2 '观测记录' Log` 标记选区。`native.py reference b.docx out.docx 5 '见记录' Log` 插入 REF。加 `--page` 引用页码，`--link` 保持原文并跳转，`--plain` 复制普通文字。目标在页眉或页脚时传实际 `--part` 和部件内段号，确认共享范围再用 `--all-linked`。

核对域结果后，`contents.py snapshot in.docx out.docx --bookmark Log` 将该书签的 REF 和 PAGEREF 缓存转为静态文字，省略书签则处理全部。不会重算页码。保留可更新的原稿。

## 引文与文献

```bash
bib=("${py[@]}" "$S/scripts/citations.py")
"${bib[@]}" list in.docx
"${bib[@]}" import in.docx library.docx sources.json
"${bib[@]}" cite library.docx cited.docx SourceTag --paragraph 8 --match '引用位置'
"${bib[@]}" add cited.docx refs.docx --title '参考文献'
"${bib[@]}" check refs.docx
"${bib[@]}" render refs.docx live.docx --numeric
"${bib[@]}" freeze live.docx submission.docx --csl journal.csl
```

- `import` 追加到当前文档，不改全局来源库。无内嵌来源库时新建，初始样式为 IEEE。用 CSL JSON 数组或 BibTeX `.bib`。条目需 `id`、`title` 和 `type`，支持期刊论文、书、章节、会议论文、报告和网页。检查 `unmapped`，不要补造缺失信息。`check` 列出正文引用顺序、缺失及未引用标签。
- `cite` 按来源标签插入。`--after` 保留原文，`--before 1` 在文首另起一段。合引重复加 `--also OtherTag`，单引可加 `--page 12-14`。`add` 默认在文末，`--before 8` 指定位置。`--paragraph 8 --match '原文'` 在匹配后分段插入无标题文献表。
- `render` 更新显示并保留域，Word 刷新时可能另排。`freeze` 只将正文引文和文献表转为可编辑文字，保留内嵌来源。[盲审前另查元数据](edit.md#盲审检查)。两者均需一份独立文献表，默认只列已引条目，明确要求全部才加 `--all-sources`。文献管理器插件域交给原工具。
- BibTeX 导入和离线排版需 Pandoc。`--numeric` 按首引编号，`--author-date` 用默认作者年份格式，`--csl` 用本机独立的正文引文样式。核对版本、标点、页码和上标位置。`style in.docx out.docx APA` 仅选 Word 样式，支持 APA 第 6 版、MLA 第 7 版和 IEEE。

## 刷新与验收

目录、文献与页码在排版前可能空白或过期。仅在已授权的 Windows 交互桌面上对可信副本运行。按需选开关，有其他 Word 实例时停止。不要关闭用户的窗口。

```powershell
uv run --isolated --frozen --no-build --no-python-downloads --group word --project "$S" python -X utf8 "$S/scripts/word_refresh.py" toc.docx final.docx --toc --references --pdf final.pdf
```

`--toc` 重建目录和页码，`--references` 更新正文序号与引用，`--index` 更新索引，`--bibliography` 更新引文和文献。命令在临时副本上另存并重开，再核对分页、对象数量和原件摘要。Word 可能重写其他部件，保留编辑前副本。检查每节首尾、目录页号、引文、注号、交叉引用与横向页。没有桌面 Word 时明确说明哪些域尚未刷新。
