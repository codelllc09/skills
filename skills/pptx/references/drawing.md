# 原生绘图

先看 `deck.py --slide N` 的可用空间和对象 ID。按内容决定构图和走线。任意轮廓、曲线和复杂组合可直接编程。

默认节点、分区名和旁注用黑、灰、白，仅特殊强调用红。浅底可省略 `ink`，深底可用白字。用底色或线条区分类别，文字不跟随填充色。已有样式或用户指定风格优先。

```bash
"${py[@]}" "$S/scripts/draw.py" input.pptx "$T/draw.json" --slide 2 -o revised.pptx
```

例如，在已有矩形 7 右侧加一个节点。坐标按原页调整。

```json
{
  "nodes": [["review", "复核", "roundRect", 6, 3, 1.8, 0.7, "F2EFE8", "735C45", 16]],
  "edges": [[7, 3, "review", 1, "straight", true]]
}
```

- `nodes` 按顺序叠放。每行 `[字符串 ID, 文字, 类型, x, y, 宽, 高, 填充色, 线色, 字号]`。类型用 `rect`、`roundRect`、`diamond` 或 `text`。左上角和尺寸用英寸，字号用 pt，颜色用 RRGGBB，空字符串表示透明或无线。
- `edges` 每行 `[起点 ID, 端口, 终点 ID, 端口, 线型, 末端箭头]`。上、左、下、右依次为 0、1、2、3。线型用 `straight` 或 `elbow`，箭头用布尔值。字符串 ID 指新增节点。数字 ID 指本页坐标明确、未旋转或翻转的顶层矩形、圆角矩形或菱形。只加线时用 `"nodes": []`。
- 行末可追加样式对象。通用 `width`（线宽 pt）、`dash`（虚线）。节点另有 `ink`、`bold`、`align`（left / center / right）、`ea`、`latin`，连线另有 `color`。
- 只移动独立文字框或说明节点用 `{"moves":[[8,4.2,3.1],[9,2,5]]}`，每行是已有对象 ID 和新左上角 x、y。对象要求同上，且未绑定连线、未锁定、非占位符。可与新增图形、连线合用，先移动再接线。返回改动对象 ID。

## 局部排布

按[新建](../SKILL.md#新建)前两条命令准备构建目录。改稿时给 `draw.py` 加 `--layout-dir "$T"`。自由坐标和单独移位无需 Node。

```json
{
  "nodes": [["review", "复核", "roundRect", null, null, 1.8, 0.7, "E6ECE7", "46544D", 16]],
  "layouts": [{"items": [7, "review", 9], "frame": [1, 2, 8, 1.2], "gap": 0.3}]
}
```

- `items` 按排布顺序写 ID。已有对象沿用 `moves` 限制，新增节点的 x、y 都填 `null`。同一对象只定位一次，叠放顺序不变。
- `frame` 是区域的左、上、宽、高，单位英寸。`direction` 默认 `row`，纵排用 `column`。`justify` 默认 `between`，两端贴边、间距均分，单个对象居中，`gap` 是最小间距。改用 `start`、`center`、`end` 时按固定间距排。垂直于排布方向的 `align` 也用这三项，默认居中。
- `padding` 是四边内距，和 `gap` 均默认 0。`wrap: true` 允许换行或换列。等宽框换行成列时用 `justify: "start"` 保持末行对齐。
- 多区域按顺序算。要把下一组放在上组某个框的正下方，用 `"centerOn": "review", "frame": [null, 4, 5, 1]`。右侧对齐中心则把 y 留空。

新稿用 `layout.mjs` 直接取位置。此时 `items` 写成 `[ID, 宽, 高]`，第二个参数传实际页宽、页高。以下用已有的 `slide` 和文字映射 `labels`。

```js
const { layout } = await import("./layout.mjs");
const boxes = layout([{ frame: [1, 2, 8, 1.2], items: [["a", 1.5, .6], ["b", 2, .8]] }], [10, 7.5]);
for (const { id, x, y, w, h } of boxes) slide.addText(labels[id], { x, y, w, h });
```

排布保留尺寸，放不下会报告缺口。调整区域、间距或分组后重试。区域间、与未选对象间的遮挡和框内文字仍需查看改动页。

## 核对改动页

看改动页时，沿线确认读者能认出起点和终点。尤其留意下级是否像接到了更高一层，以及退回线是否与送审线重合。端点绑定正确也可能看错方向。

节点拖动时连线跟随，独立标签不跟随。不会自动避障。`--slide N --check` 的 `connector crosses text box` 依次列出连线、文字框 ID。按文件所存直线或直角折线检查同组带字矩形、圆角矩形和菱形，只查双端绑定。曲线、跨组、旋转的文字框及实际字形另看预览。手写连线 XML 时将折角样式写在箭头之前。

`picture overlap` 按从后到前列出图片与文字、表格或图表的对象 ID。只比同层外框，跳过图片叠图和完整落在底图上的内容。先看该页预览，确认实际遮挡后再移动。
