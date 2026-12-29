# 图片与形状

用 [SKILL.md](../SKILL.md) 的 `py` 和 `S`。先 `list`，按正文 XML 顺序从 1 编号。结合名称、所在段、尺寸与锚点确认目标。组合对象、受保护内容或不明确的兼容副本只查看。

```bash
draw=("${py[@]}" "$S/scripts/drawings.py")
"${draw[@]}" list in.docx
"${draw[@]}" crop in.docx crop.docx 1 --ratio 16:9 --expect 'Picture 1'
"${draw[@]}" alt crop.docx alt.docx 1 '三条路线的日耗时比较'
"${draw[@]}" position alt.docx pos.docx 1 right top
"${draw[@]}" wrap pos.docx final.docx 1 square
```

- `crop` 只改显示窗口，保留原图。默认 `fill` 居中铺满，`fit` 等比留白，`uncrop` 清除裁切但不改外框。`--ratio` 在原框内取最大矩形，或用 `--width-pt 240 --height-pt 135` 指定尺寸。
- `reset` 清除普通图片的裁切、亮度、对比度、轮廓、阴影和变换。默认保留框尺寸。`--original-size` 按像素与 `--dpi` 换算，默认 96 dpi。检查是否超出版心。
- `position` 以页边距为基准，加 `--relative page` 改为纸张。行内图转为浮动图。`wrap` 支持 `inline`、`square`、`top-bottom`、`front`、`behind`、`tight` 和 `through`。复杂轮廓需 `--outline '0,0 21600,0 0,21600'` 这类归一化多边形。
- `transform in.docx out.docx 2 right` 顺时针转 90°。另有 `left`、`flip-h`、`flip-v`。
- `style in.docx out.docx 1 --outline 0070C0 --outline-pt 1.5` 改轮廓，`--fill` 改形状填充。`none` 去掉对应颜色。文本框用 `--text-direction horizontal|down|up|east-asian` 和 `--text-position top|middle|bottom`，不旋转外框。
- `insert in.docx out.docx 2 textbox --name '旁注' --x-pt 100 --y-pt 120 --width-pt 180 --height-pt 130 --text '说明'` 将浮动文本框锚定到第 2 段，坐标相对页面左上角。可换 `rectangle|oval|bolt|arrow|star8|burst|callout` 并省略文字。原有简单形状用 `style ... --geometry oval`。插入后检查遮挡与锚点。
- `style` 也能组合 `--glow accent4 --glow-pt 11`、`--shadow outer-center`、`--soft-edge-pt 4`、`--reflection tight`、`--bevel angle` 和 `--view above`。`--recolor gray` 只改图片显示。检查原图字节、裁切、外框与阴影。旧版兼容副本可能不显示立体效果。
- 图片用 `style ... --brightness 12 --contrast -15`。范围为 −100 到 100 的整数百分比，0 清除该项。灰度和黑白保留已有亮度与对比度。`washout` 同时设为 70 和 −70。`list` 的 `picture_color` 按千分之一百分点回读。
- `arrange in.docx out.docx 1 2 3 --mode space-h` 水平等距。`space-v` 垂直等距。`left|center|right` 对齐横坐标，`top|middle|bottom` 对齐纵坐标。只选同段落、同坐标系的浮动对象。`forward|backward|front|back` 调整所选对象中第一个的层叠顺序。

回读目标尺寸、位置和媒体内容，检查受影响页的图文遮挡与相邻页重排。旋转后按可见边界核对。裁切不能用于脱敏。
