# 编辑演示文稿

命令沿用主说明里的 Bash 变量。把示例中的文件名、页码和对象 ID 换成实际值。修改时另存新文件，保留原稿。

## 对象字段

页码从 1 开始，按文件中的顺序计算，包含隐藏页。即使页脚从第 5 页起算，第一张幻灯片仍用 `--slide 1`。对象 ID 只在所在页内有效。

`deck.py` 依次按对象 ID、内容和字段缩小输出范围。三个选项都可以省略。

- `--objects` 只用于单页，必须带 `--slide N`。用 `top` 只看顶层对象。指定组 ID 会展开整组，指定组内对象 ID 会保留它的父组。
- `--has` 保留有相应内容的对象。可选 `text`（非空文字）、`alt`（替代文字）、`rows`（表格）、`plots`（图表）、`connector`（连线）或 `placeholder`（占位符）。`--has text` 会跳过空框和表格，即便 `--fields` 里包含 `rows`。
- `--fields` 决定返回哪些字段。查类型用 `type`，查位置和尺寸用 `xywh`，其余见 `deck.py --help`。不要把上述三个选项与 `--summary`、`--template` 或 `--style` 混用。

下面三条命令分别查第 2、5 页的文字和位置、第 2 页指定对象的格式，以及全稿的图表数据。

```bash
"${deck[@]}" input.pptx --slides 2,5 --has text --fields name,text,xywh
"${deck[@]}" input.pptx --slide 2 --objects 7,12 --fields text,style
"${deck[@]}" input.pptx --has plots --fields plots,series,categories
```

筛选后仍保留对象 `id`、隐藏标记和父组。只展开部分对象时，`child_count` 仍是组内第一层子项的总数，`object_count` 仍是整页对象数。筛选不缩小 `--check` 在该页的检查范围，也不删减 `partial` 和 `supplement`。

`--fields style` 只显示对象直接设置的填充、线条、段落或单元格格式。字号和线宽用磅。段落和单元格从 1 编号。混排文字用 `[[字符偏移,值],…]` 表示，偏移从 0 开始。属性留空时可能继承了其他样式，实际效果看预览。要了解整份稿件的风格，用单独的 `--style`。

## 文字与链接

每一处操作都要用 `--slide N` 指明页码，再从下表选一个目标。只想看内容时，写到这里就够了。例如 `spot.py input.pptx --slide 2 --notes` 只读第 2 页的讲者备注。

| 目标 | 选择方法 |
|---|---|
| 普通文本框，包括看起来像标题的文字 | 用 `--shape ID` 指定对象。 |
| 表格单元格 | 用 `--shape ID --cell 行,列`。行列从 1 开始，合并单元格取左上角。 |
| 标题占位符 | 先用 `deck.py input.pptx --slide 2 --objects top --fields text,placeholder_type` 查。顶层的 `title` 和 `ctrTitle` 合计只有一个时，才能用 `--title` 选它。 |
| 已有的讲者备注 | 用 `--notes`。 |

用 `--text 原文` 选中一处短语。原文在选区内只能出现一次，可以跨不同格式的文字片段，但不能跨段或换行。用 `--level 0` 可限定在顶层段落。

- 改格式时，省略 `--text` 会作用于选区内全部普通文字。例如 `--size 24 --color 585858` 会把它们改为 24 磅灰字。
- 替换文字用 `--text 原文 --replace 新文`。字数相同时保留各片段的格式。字数不同时，原文各片段的格式和链接必须一致。
- 加链接用 `--text 原文 --link https://example.org/`。已有点击动作时，脚本会拒绝覆盖。

### 一次改多处

每项操作写成一个数组，参数都用字符串。按执行顺序存入 `edits.json`。下例把第 2 页唯一的标题占位符改为 32 磅，并将该页备注中唯一的“样本”换成“样本来源”。

```json
[
  ["--slide", "2", "--title", "--size", "32"],
  ["--slide", "2", "--notes", "--text", "样本", "--replace", "样本来源"]
]
```

运行 `spot.py input.pptx --batch edits.json -o revised.pptx`。输入、输出文件名和 `-o` 只写在命令里。不要在 `--batch` 外再指定页码或对象。全部操作成功后才写出文件。`checked_slides` 列出已回读的页码，`parts` 列出改动的文件部件。

直接用 python-pptx 改字时，只改命中的文字片段（run）。直接给 `shape.text` 赋值会丢失原有的文字格式。查组内对象要逐层遍历 `shape.shapes`。读备注前先判断 `slide.has_notes_slide`，确认已有备注页后再读 `slide.notes_slide.notes_text_frame`，以免创建空备注页。

## 沿用模板或借鉴风格

**要保留母版和版式**，用 `deck.py input.pptx --template` 找示例页。同名版式可能属于不同母版，按 `part`（文件内的路径）区分。`slides: []` 表示当前没有幻灯片使用这个版式。

**只借用风格**，用 `deck.py input.pptx --style` 查看主题和母版的一级默认样式 `defaults`。输出不含文案和备注，默认跳过隐藏页。`direct` 统计各层直接设置的字体、字号和 RGB 纯色，每层只算一次，每类最多列八项。版式占位符和图表内部的样式需另查。

两种模式可加 `--slide N` 查一页。每次只选一种，不能与 `--slides`、`--check`、`--totals` 或 `--preview` 合用。

### 复制或重排已有页面

`compose.py input.potx output.pptx` 保留所有页面和原尺寸。也可用 PPTX 作输入。注意两个命令对同一组选页参数的处理不同。

| 命令 | 结果 |
|---|---|
| `deck.py input.pptx --slides 2,1,2` | 按原顺序查看第 1、2 页，各看一次。 |
| `compose.py input.pptx output.pptx --slides 2,1,2` | 新稿只有三页，依次为原第 2 页、第 1 页和第 2 页的副本。 |

同一节的页面要保持连续。副本留在原节，删光该节的页面会移除该节。遇到空节重排、拆散同一节、自定义放映、批注、签名或指向待删页的链接，改用 PowerPoint 处理。若文件内部的幻灯片清单重复、条目无法识别或同一页指向多个文件，就不能再靠页码定位。母版或版式引用报错时，用 `validate_pptx.py input.pptx` 检查编号、版式归属和双向引用，不要直接删除部件。

### 确认该改哪个对象

- `deck.py input.pptx --template --slide 2` 列出可见的固定文字和图片 `fixed`、背景图 `background_images` 和版式占位符 `slots`。`xywh` 是占位符在版式中的位置和尺寸。
- 按占位符编号 `idx` 找到对应的页内对象 ID（`slide_ids`）。`slide_only` 表示页内占位符未匹配到版式。若有 `ambiguous`，用 `deck.py input.pptx --slide 2` 核对文字和位置，再把**页内对象 ID** 交给 `spot.py`。不要用母版或版式的 ID。
- 只改一页时，不要直接改动多页共用的图片或版式。保留模板标识和内容区边界。另有数据源时，逐项核对 `objects[].rows` 的表头、列序、单位、上下限、零值和其他数值。只改文案时保留原表，不自行合并列或增加计算列。

删页不会删除版式。`compose.py` 的 `review_unused_layouts` 列出因此失去全部示例页的版式。发布前用 `--template` 复查整个模板，再检查旧日期、署名、数据、备注和嵌入材料。需要彻底隔离旧内容时，只借风格另建新稿。图片里的字、占位提示、最终配色和遮挡要看预览。

### 版式没有示例页时

把所选版式的 `part` 值赋给 Bash 变量 `part`。用 `--template --layout` 查版式，不加 `--slide`。下面用 POTX 生成可编辑的副本。

```bash
"${deck[@]}" input.potx --template --layout "$part" > "$T/layout.json"
"${py[@]}" "$S/scripts/package_io.py" input.potx "$T/base.pptx"
```

若原稿是 PPTX，第一条命令改用 `input.pptx`，第二条换成 `cp input.pptx "$T/base.pptx"`。

将下例存为 `"$T/build.py"`。示例按 `idx` 填写唯一的标题占位符。若没有唯一对应的标题，先查 `slots`，再按实际占位符改代码。

```python
import json
from pathlib import Path
from pptx import Presentation
from compose import append_slide

deck = Presentation("base.pptx")
info = json.loads(Path("layout.json").read_text(encoding="utf-8"))
row, = info["masters"][0]["layouts"]
title, = (s for s in row["slots"] if s["type"] in ("title", "ctrTitle") and not s.get("ambiguous"))
page = append_slide(deck, row["part"])
page.placeholders[title["idx"]].text = "研究计划"
with open("draft.pptx", "xb") as output:
    deck.save(output)
```

运行 `(cd "$T" && PYTHONPATH="$S/scripts" "${py[@]}" build.py)`。脚本在原稿副本末尾添加一页，保存为 `"$T/draft.pptx"`。有分节时，新页归入最后一节。

## 改图表

### 只改一个数值

先运行 `list`，按 `owners` 里的页码和形状 ID 找到图表路径 `chart`。路径中的数字不代表页码。再从 `ranges` 找出工作表和单元格。确认后替换下例中的路径、单元格和数值，运行 `set`。

```bash
chart=("${py[@]}" "$S/scripts/chart_edit.py")
"${chart[@]}" list input.pptx
"${chart[@]}" set input.pptx revised.pptx ppt/charts/chart1.xml 'Sheet1!B5' 2.4
```

`set` 同时更新内嵌工作簿和图表缓存。它只支持独立内嵌 XLSX 中的数值常量，引用区域须为单行或单列。遇到共享部件、公式或外部链接，用 PowerPoint 编辑。

### 替换全部系列

`replace_data` 会重建内嵌工作簿，可能丢失其他工作表。仅在确认可以完整重建数据时使用。下例替换第 1 页形状 5 的全部图表数据。散点图改用 `XyChartData`，气泡图用 `BubbleChartData`。

```python
from pptx import Presentation
from pptx.chart.data import CategoryChartData

deck = Presentation("input.pptx")
slide = deck.slides[0]
shape, = [s for s in slide.shapes if s.has_chart and s.shape_id == 5]
data = CategoryChartData()
data.categories = ["一月", "二月", "三月"]
data.add_series("配送单数", (31, 48, 45))
shape.chart.replace_data(data)
with open("revised.pptx", "xb") as output:
    deck.save(output)
```

### 核对改动

两种改法都要核对数据。以第 1 页为例，运行 `deck.py revised.pptx --slide 1 --check --fields series,categories --has plots`，将结果与数据源比较，并预览受影响页。核对标题、替代文字、旁注和备注里引用的数值，只改用户授权的内容。

`--check` 会比对缓存和内嵌表的单行或单列引用，含类别、系列名、散点坐标和气泡大小。如果图表藏在 Office 的兼容性分支里，报错信息会给出图表的关系 ID。遇到 `partial`、外链、组合图或多层类别时，另查原图和数据源。

若出现 `incompatible axis ID`，用同一条检查命令查原稿，确认问题是否早已存在。图表轴 ID 应为 1 到 2147483647 的整数，超出上限可能导致 PowerPoint 无法打开文件。需要修复时，运行 `compose.py revised.pptx fixed.pptx --repair-axes`，只修有问题的图表轴和交叉引用。对 `fixed.pptx` 再做同样的检查。
