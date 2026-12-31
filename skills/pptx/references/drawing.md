# 原生绘图

在已有页绘图，缺少位置或对象 ID 时用 `deck.py input.pptx --slide N` 查。按内容自行构图和走线，`draw.py` 不自动避障。任意轮廓、曲线和复杂组合可直接编程。

手写 XML 时，连线 `p:cxnSp` 用预设几何 `a:prstGeom`。三段回折可用 `bentConnector3` 的 `adj1` 调整折点。自定义路径 `a:custGeom` 放在普通形状 `p:sp` 上，写入连线可能导致 PowerPoint 拒开。折角样式写在箭头之前。

指定风格优先，其次沿用原稿。默认文字用黑、灰、白，特殊强调可用红。浅底可省略 `ink`，深底可用白字。用底色或线条区分类别。

将绘图说明保存为 `"$T/draw.json"`。以下示例在第 2 页已有矩形 7 右侧加一个节点。先按实际页面替换 ID 和坐标。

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
- `nodes` 和 `edges` 的行末可追加样式对象。通用 `width`（线宽 pt）、`dash`（虚线）。节点另有 `ink`、`bold`、`align`（left / center / right）、`ea`、`latin`，连线另有 `color`。
- `moves` 仅支持符合上述数字 ID 条件、有文本体、未绑定、未锁定移动的非占位符。`{"moves":[[8,4.2,3.1]]}` 将对象 8 的左上角移至 (4.2, 3.1) 英寸。可同时新增节点和连线，先移动再接线。

## 核对改动页

画图、移位或改线后，预览受影响页。例中只查第 2 页。

```bash
"${deck[@]}" revised.pptx --slide 2 --check --summary --preview "$T/drawing"
```

打开 `$T/drawing/slide-2.png`。逐条看起点、沿途、箭头和终点。核对方向与层级、往返线是否重合、线或箭头是否穿过标签及节点内的字。放大密集交汇处和小符号，尤其是圆内单字。接到边框与穿过文字要分开判断。

- `connector crosses text box` 后依次为连线和文字框 ID。若为 11、12，另用 `deck.py revised.pptx --slide 2 --objects 11,12 --fields name,text,xywh,connector` 查绑定。
- `--check` 按文件保存的路径检查双端绑定的直线和直角折线，只比同层未旋转的带字矩形、圆角矩形和菱形。跳过两端节点、占位符和圆形。曲线、跨组、游离线和实际字形另看预览。拖动已绑定节点时连线跟随，独立标签不跟随。
- `picture overlap` 按从后到前列出图片与文字、表格或图表的 ID。只比同层外框，跳过图片叠图和完整落在底图上的内容。确认确有遮挡且在修改范围内再移动。
