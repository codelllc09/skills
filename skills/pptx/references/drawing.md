# 原生绘图

用 `deck.py input.pptx --slide N` 查位置和 ID。自行构图和走线，`draw.py` 不自动避障。

手写 XML 时，连线 `p:cxnSp` 用预设几何 `a:prstGeom`。三段回折可用 `bentConnector3` 的 `adj1` 调整折点。自定义路径 `a:custGeom` 放在普通形状 `p:sp` 上，写入连线可能导致 PowerPoint 拒开。折角样式写在箭头之前。

下例在第 2 页矩形 7 右侧加节点。按实际 ID 和坐标调整后存为 `"$T/draw.json"`。

```json
{
  "nodes": [["review", "复核", "roundRect", 6, 3, 1.8, 0.7, "F2EFE8", "735C45", 16]],
  "edges": [[7, 3, "review", 1, "straight", true]]
}
```

```bash
"${py[@]}" "$S/scripts/draw.py" input.pptx "$T/draw.json" --slide 2 -o revised.pptx
```

- `nodes` 按顺序叠放，字符串 ID 在本次新增节点中唯一。每行 `[字符串 ID, 文字, 类型, x, y, 宽, 高, 填充色, 线色, 字号]`。类型用 `rect`、`roundRect`、`diamond` 或 `text`。左上角和尺寸用英寸，字号用 pt，颜色用 RRGGBB，空字符串表示透明或无线。
- `edges` 每行 `[起点 ID, 端口, 终点 ID, 端口, 线型, 末端箭头]`。上、左、下、右依次为 0、1、2、3。线型用 `straight` 或 `elbow`，箭头用布尔值。字符串 ID 指新增节点。数字 ID 指本页坐标明确、未旋转或翻转的顶层矩形、圆角矩形或菱形。只加线时可省略 `nodes`。
- `nodes` 和 `edges` 的行末可追加样式对象。通用 `width`（线宽 pt）、`dash`（虚线）。节点另有 `ink`（字色）、`bold`、`align`（left / center / right）、`ea`、`latin`，连线另有 `color`。
- `moves` 仅支持符合上述数字 ID 条件、有文本体、未绑定、未锁定移动的非占位符。`{"moves":[[8,4.2,3.1]]}` 将对象 8 的左上角移至 (4.2, 3.1) 英寸。可同时新增节点和连线，先移动再接线。

## 核对改动页

按[页面检查](../SKILL.md#页面检查)核对改动页。移动已绑定节点时连线跟随，独立标签不跟随。

- `connector crosses text box` 后依次为连线和文字框 ID。用这两个 ID 查绑定，如 `--objects 11,12 --fields name,text,xywh,connector`。只查双端绑定的直线和直角折线是否穿过同层未旋转的带字矩形、圆角矩形或菱形。跳过两端节点和占位符。
- `picture overlap` 按从后到前列出图片与文字、表格或图表的 ID。只比同层外框，跳过图片叠图和完全落在底图上的内容。
