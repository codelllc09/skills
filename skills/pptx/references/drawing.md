# 原生绘图

先看 `deck.py --slide N` 的可用空间和对象 ID。自己决定构图和走线。任意轮廓、曲线和复杂组合可直接编程。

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
- 返回新增对象 ID。两端随节点移动，独立标签不跟随。不会自动避障。用 `connector` 核对端点，折线、密集分支看改动页。
