---
name: pdf
description: 创建、阅读和处理 PDF，提取文字、表格和图片，选页、合并、旋转、渲染、标框预览、填表、定位叠字，处理扫描件 OCR 和成品检查。
license: MIT
---

# PDF

## 按影响验证

保留原件，先区分文字、扫描图像、交互字段和签名。按用户要的结果选择验证范围，定稿要求优先。局部修改未要求定稿时，无需追问。

- **小改，用户马上看**。“只把编号改成 001”，字段名已知直接 `fill`，命令自带回读。未知时用 `inspect` 的 `--pages` 查目标页。旋转、抽页只核对方向和页序。确认后即返回，省去全篇 OCR、渲染和长报告。
- **“只换这行中文”**。首次换字体、叠字、切换单选或逼近边界，给 `fill` 或 `overlay` 加 `--proof "$T/after"`，直接看改动页的字形、勾选和邻近内容。不确定位置时再标框或放大。
- **完整验证**。“改好编号就打印”，即使只改一处也按文末验收。批量填表、整份转换、合并重排、提交或一次性交付同样处理。签名文件勿直接改写，密码文件用获授权的密码打开。

## 读取和选页

Bash 中 `S` 是本技能目录，`T` 是本次新建的私有临时目录，均用绝对路径。同一任务复用临时环境，结束时连同脚本和敏感数据一起清理。

```bash
runner=(env "UV_PROJECT_ENVIRONMENT=${T:?}/pdf-env" uv run --frozen --no-build --no-python-downloads --project "${S:?}")
py=("${runner[@]}" python -X utf8)
pdf=("${py[@]}" "$S/scripts/pages.py")
"${pdf[@]}" inspect input.pdf --pages 1
"${pdf[@]}" text input.pdf --pages 1
"${pdf[@]}" tables input.pdf --pages 1
"${pdf[@]}" render input.pdf "$T/preview" --pages 1 --dpi 144
"${pdf[@]}" rotate input.pdf --pages 2 --degrees 90 -o corrected.pdf
"${pdf[@]}" assemble input.pdf --pages 3,1-2 -o reordered.pdf
"${pdf[@]}" assemble input.pdf --pages 2 --rotate 90 -o page2.pdf
"${pdf[@]}" assemble first.pdf second.pdf -o merged.pdf
```

- 页号从 1 起，省略 `--pages` 取全部。角度按顺时针算。只转正第 2 页用 `rotate`，其他页仍在。只要第 2 页的副本用 `assemble`，可同时 `--rotate`。
- `assemble` 只处理静态 PDF，对各输入采用相同选择。不同页段先分别输出。
- 文字顺序混乱可试 `pdftotext -layout`。扫描件、无框表格、中文生成、水印和图片见[进阶处理](references/workflows.md)。覆盖色块不能删除敏感数据。

## 填表

- `inspect` 对照字段树和页面控件，列出位置、选项、字长、页码与异常。选页仍报告整份文件的 `signature_markers`。只填可核实的值，可在副本中[恢复独立字段](references/workflows.md#交互字段)。XFA、签名和脚本计算字段交给兼容编辑器。
- 定位有疑问时，填前用 `preview input.pdf "$T/marks" --pages 1` 标出真实控件。静态页加 `--boxes "$T/boxes.json"`。按[编号预览](references/workflows.md#标框预览)核对位置，不写入待填值。
- 交互表单准备 UTF-8 JSON 如 `{"姓名":"李明","同意":"/Yes"}`。下拉和列表用导出值，多选用完整数组，多行可用 `\n` 分段。用 `"${pdf[@]}" fill input.pdf "$T/values.json" filled.pdf`。中文加 `--font body.ttf`，须覆盖非 ASCII 字符。
- 静态页已知位置直接叠字。按可见页左上角起算，单位 pt。准备 `[{"page":1,"box":[60,80,180,102],"text":"李明"}]`，用 `"${pdf[@]}" overlay input.pdf "$T/boxes.json" filled.pdf --font body.ttf`。位置未知才用 `layout input.pdf --pages 1`，找方框或行界加 `--guides`。扫描页可用 `preview input.pdf "$T/grid" --grid --pages 1` 读坐标。
- 窄格或多行可加 `--fit --proof "$T/after"`，按[字形与行距](references/workflows.md#创建和定位)排版。检查行尾、邻格和底图。
- 低于 7 pt 只提醒。按用户要求、原表和实际阅读尺寸判断。确需小字就保留，否则优先调整换行或可用空间。勿为放大字号删改内容。

## 完整验收

交互表单定稿用 `fill … --final`，连同原有字段检查选项和外观。遇到禁印提示，先核实哪些字段应上纸。仅明确需要静态副本时用 `--flatten`，已含上述检查。重开成品，核对页数、顺序、书签、链接、字段、关键字与总计。逐页看缺字、截断、勾选、遮挡及打印外观。可用 `qpdf --check` 补查结构。无法验证的部分如实说明。
