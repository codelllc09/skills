# 局部编辑

局部修改用 `review.py`，保存时自动回读。已知段号和唯一原文可直接改。复杂对象需要[自定义脚本](scripting.md)时，按修改内容指定回读条件。

查文字用 `inspect --find`，略过删除和移出的文字。按 `part` 和 `paragraph` 定位，`matches` 大于 1 时补足上下文，选出段内唯一原文。

多处换字用 `batch`。在同一部件内逐项指定，目标均以原稿为准。替换产生的文字不会再次被命中。选区须互不重叠且不跨域、链接、锚点或已有修订。文本框用单次 `replace`。只需干净稿时用 `--plain` 代替 `--author`。

```bash
"${review[@]}" batch input.docx tracked.docx --author 审阅者 --replace 2 预计 估计 --replace 3 '15 mm' '16 mm'
"${review[@]}" format input.docx styled.docx 2 '预计' --bold
```

若用其他程序另存，可独立核对一个目标段及未改邻段。检查完整段落文字用 `--expect-text`，核对直接格式用 `--match` 加格式选项。已自动回读的命令无需重复执行。

```bash
"${review[@]}" inspect revised.docx --original input.docx --paragraph 2 --expect-text '修改后的完整段落'
"${review[@]}" inspect styled.docx --original input.docx --paragraph 2 --match '预计' --bold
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
- `edit-comment in.docx out.docx 0 '新意见' --expect '原意见'` 改单段批注，`--append` 追加。仅在明确要求时修改原批注，通常用回复。
- `accept` 和 `reject` 默认处理正文简单增删、成对移动和段落标记。`--author` 限定作者，`--part all` 含页眉、页脚、脚注和尾注。格式或复杂结构修订用原生审阅。
- `delete-paragraph in.docx out.docx 2 --expect '完整段落' --author 编辑` 标记删除含段落符的正文段。`revise-insertion in.docx out.docx 5 '新文' --expect '已有插入' --author 编辑` 先采纳指定插入，再记录本次替换。仅在明确要求采纳时使用。
- `check --original` 核对原有修订、链接及撤销后逐段文字。`--author` 限制新增修订作者。`--require-footnotes` 要求有正文脚注并检查空注、重复与失效引用。`check --clean` 拒绝残留修订或批注。`merge-runs in.docx out.docx` 仅在需要整理碎片时合并同格式普通文字，日常改字无需预处理。

## 盲审检查

先核对目标期刊要求。姓名、单位、邮箱等按原文写入临时 JSON 字符串数组 `terms.json`，用全名减少误报。报告只列区域、序号和计数。

```bash
blind=("${py[@]}" "$S/scripts/blind.py")
"${blind[@]}" audit draft.docx --terms "$T/terms.json"
"${blind[@]}" prepare draft.docx anonymous.docx --terms "$T/terms.json"
"${blind[@]}" audit anonymous.docx --terms "$T/terms.json" --strict
```

- `prepare` 仅在新副本清除 Word 和内嵌 XLSX 的作者、最后修改者、公司与经理。已明确要求遮盖整稿指定词才加 `--mask`，仅遮普通文字，保留跨 run 格式。局部删署名用 `review.py`。勿误改自引和书目。
- 默认保留自定义文档属性与编辑会话标识。明确要求清理时分别加 `--drop-custom`（删除全部 Word 自定义属性）和 `--remove-rsids`。保留书目等自定义 XML。
- 命中指定词、身份域、绑定控件、批注或修订等会阻止写出。`audit --strict` 同样返回失败。先处理对应内容，不擅自接受修订。清理元数据可省略 `--terms`，此时不查指定词。
- 另查 `manual_review`、图像像素、缩略图、致谢、附件和文件名。重存后再验，Word 可能写回身份信息。检查通过不能保证匿名。

## 结构检查

`"${py[@]}" "$S/scripts/validate_docx.py" final.docx` 检查文档及内嵌 XLSX 的部件、关系、XML 和表格引用。问题路径中 `!` 后为工作簿内部文件。加 `--original input.docx` 分列原有问题，默认仅新增问题返回失败。定稿加 `--final` 同时检查原有问题。

首尾空格按部件和段号计数，XSD 按部件、路径和错误类型计数。同一位置修好一处又新增同类问题时，`--original` 可能无法区分。

单独改过图表数据时可用 `--workbook word/embeddings/data1.xlsx` 只查实际改动的工作簿。日常改字无需此步。单个工作簿超过 32 MiB 或解压后超过 64 MiB 需另验。

按标准验收时用 `--schemas`。将 `SCHEMAS` 设为可保留的新目录。首次显式运行准备命令，下载并核对 [ECMA-376 第 2、4 部分](https://ecma-international.org/publications-and-standards/standards/ecma-376/)、[Dublin Core](https://www.dublincore.org/schemas/xmls/) 和 [XML 定义](https://www.w3.org/2001/03/xml.xsd)。之后只需离线校验。

```bash
"${py[@]}" "$S/scripts/opc_schemas.py" "$SCHEMAS"
"${py[@]}" "$S/scripts/validate_docx.py" final.docx --final --schemas "$SCHEMAS"
```

`schema_set` 为 `part4+opc` 时，文稿和内嵌工作簿均加验核心属性、关系和内容类型。只传第 4 部分 ZIP 或其中的 Transitional XSD ZIP 时为 `part4`。两者均不支持 Strict 正文，主部件未受检即失败。省略时为 `none`。另看 `schema_checked` 数量和 `schema_skipped` 清单，扩展和渲染另验。
