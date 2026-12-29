---
name: pdf
description: 创建、阅读和处理 PDF，提取文字、表格和图片，选页、合并、旋转、渲染、标框预览、填表、定位叠字，处理扫描件 OCR 和成品检查。
license: MIT
---

# PDF

## 按影响验证

只点一两处、影响局部且未要求定稿，默认按小改处理，无需追问。保留原件，先区分文字、扫描图像、交互字段和签名。

- **小改，用户马上看**。改一个字段、旋转或抽取一两页，只回读目标值、方向或页序。确认后即返回，无需全篇 OCR、渲染或长报告。
- **局部有显示风险**。首次换字体、叠字或文字逼近边界，只渲染目标页检查字形与位置。有异常再扩大范围。
- **完整验证**。批量填表、整份转换、合并重排、打印定稿或一次性交付，按文末验收。签名文件勿直接改写，密码文件用获授权的密码打开。

## 读取和选页

Bash 中 `S` 是本技能目录，`T` 是本次新建的临时目录。自定义脚本和敏感字段只放私有临时目录，用后清理。

```bash
py=(uv run --isolated --frozen --no-build --no-python-downloads --project "$S" python -X utf8)
pdf=("${py[@]}" "$S/scripts/pages.py")
"${pdf[@]}" inspect input.pdf --pages 1
"${pdf[@]}" text input.pdf --pages 1
"${pdf[@]}" tables input.pdf --pages 1
"${pdf[@]}" render input.pdf "$T/preview" --pages 1 --dpi 144
"${pdf[@]}" assemble input.pdf --pages 3,1-2 -o reordered.pdf
"${pdf[@]}" assemble input.pdf --pages 2 --rotate 90 -o page2.pdf
"${pdf[@]}" assemble first.pdf second.pdf -o merged.pdf
```

- 页号从 1 起，省略 `--pages` 取全部。`assemble` 只处理静态 PDF，对各输入采用相同选择，顺时针旋转所选页。不同页段先分别输出。
- 文字顺序混乱可试 `pdftotext -layout`。扫描件、无框表格、中文生成、水印和图片见[进阶处理](references/workflows.md)。覆盖色块不能删除敏感数据。

## 填表

- `inspect` 对照字段树和页面控件，列出位置、选项、字长、页码与异常。只填用户提供或可核实的值。写入时可在副本中[恢复独立字段](references/workflows.md#交互字段)。XFA、签名和脚本计算字段交给兼容编辑器。
- 定位有疑问时，填前用 `preview input.pdf "$T/marks" --pages 1` 标出真实控件。静态页加 `--boxes "$T/boxes.json"`。按[编号预览](references/workflows.md#标框预览)核对位置，不写入待填值。
- 交互表单准备 UTF-8 JSON 如 `{"姓名":"李明","同意":"/Yes"}`。用 `"${pdf[@]}" fill input.pdf "$T/values.json" filled.pdf`，命令会回读核对。单行中文加 `--font body.ttf`，须覆盖非 ASCII 字符。仅明确需要静态打印稿才加 `--flatten`。
- 静态表格用 `layout input.pdf --pages 1` 定位，按可见页左上角起算，单位 pt。准备 `[{"page":1,"box":[60,80,180,102],"text":"李明"}]`，用 `"${pdf[@]}" overlay input.pdf "$T/boxes.json" filled.pdf --font body.ttf`，只渲染填入页检查字形。

## 完整验收

重开成品，核对页数、顺序、书签、链接、字段、关键字与总计。逐页看缺字、截断、勾选、遮挡及打印外观。可用 `qpdf --check` 补查结构。无法验证的部分如实说明。
