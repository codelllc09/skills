# 说明插图

用于说明流程、软件架构、组件构造与其它系统图。用可辨认的对象及其内容/排列说明角色；保留真实顺序、分支和依赖；抽象决策仍可用简单节点与连线。

## 视觉语法

- 屏幕旅程画成一张连通的说明插图，不翻步也能读；画出问题点名的地标；中间步骤只在出现形态重要时画。720px 宽时三个宽松图加完整箭头能放下；更多步骤换行。先用对象自己的轮廓与比例，再投影（手机保持竖长，组件保持特征形状）。横向屏幕示例：`viewBox="0 0 260 156"`，在 `matrix(1 .25 -.55 .68 66 16)` 下的 `174×96` 面。整体 SVG 缩放到列宽，斜角与侧面不超出视口。替换内部标记来标识阶段（选择项的轮廓+动作条、复核项的摘要线、确认项的勾与数字）。每块图在下方标阶段名与一个可见线索。图间用下面 SVG 连接器，连接器居中对齐图，标题单独一行放下面。窄屏把同样的小图沿单列连接线竖排，线索放旁边；图内动作是识别标记。
- 在开放宿主表面上画少量宽松、精确的对象：表单有字段，服务有相连操作/端口，存储有组织的记录，文档有段落线与引用标记，表格有单元格。对象在读标签前就要可区分；避免正面的文字框、通用对话气泡与空标签板。解释句放回复正文；只用给定事实，不编造度量、预算或业务事实去填满对象。
- 默认统一浅斜投影：薄不透明面、精确内部标记、短外标签。SVG 变换用 `matrix(1 .25 -.55 .68 tx ty)`，应用到对象与其内部图形；外标签与连接线留在屏幕空间。只有用户要求正视图或透视会遮挡必要信息时才用正视图。
- 面保持不透明：主面用 `var(--background)`；侧面用 `color-mix(in srgb, var(--foreground) 6%, var(--background))`，结构边线 45%，内部线 20%。不要给整对象降透明度（隐藏边会透出）。描边用约 0.8–1px 非缩放（`vector-effect: non-scaling-stroke`），视觉厚度 2–3 屏幕像素。一个重要内部标记可用全前景色或一个系列色。
- 短平标签放投影形状外，正常文字大小；系统等宽字体给技术标签一点特征（这是本风格对正文的局部例外）；小说明文字用次要色；不用倾斜文字、巨型标题、编号徽章、重阴影、半透明重叠与重复描述。
- 连接线连向对象相对的边：两端各留 10–12px 空隙，杆跨过间隙；有向连接用开放式箭头，无向用普通线。把完整标签/标题矩形视为障碍。引用/交叉引用用两对象上的匹配参考标记通常比长回箭头更清楚；只有留出独立通道不穿标签时才用回路径。
- 常规宽度优先紧凑横向构图；爆炸图只偏移到刚能露出内容，关系沿开放边布线。窄屏（约 320px）把紧凑对象与换行标签排成连续行：约 140px 留给几何、至少 16px 间距、标签用正常字号（12–14 屏幕像素）；只缩几何到列宽，不缩标签。每行按换行标签自动增高，识别标记在手机尺寸下仍可辨。连接线放几何列或单独槽，保持关系同时缩写内部标记，不要把整块桌面面板堆成长海报。SVG viewBox 根据容器实测宽度设置并随 `ResizeObserver` 重绘。
- 投影后留白：局部矩形 `w×h` 投影后横跨 `[-.55*h, w]`、纵跨 `[0, .25*w + .68*h]`（负左界很重要：把局部原点平移到列左缘会裁掉对象）。投影所有角（含叠层偏移与侧面），求合并 `minX/maxX/minY/maxY`。适配宽度 `W` 的列（起点 `left, top`）：`s = Math.min(1, W/(maxX-minX))`、`tx = left - s*minX`、`ty = top - s*minY`，矩阵 `matrix(s, .25*s, -.55*s, .68*s, tx, ty)`。标签从结果右界外至少 16px 开始，在剩余宽度内换行。外文字用 `--foreground` 或 `--muted-foreground`，绝不用浅结构描边色当文字色。

## 连接两个对象

连接线是插图的一部分，不要用排版箭头（它坐在文字基线上、留空间隙）。先给连接留预算再分宽度：三个地标用 `grid-template-columns: 1fr 60px 1fr 60px 1fr`。从绘制边缘沿连接杆测量；块的 SVG 可能含空白，所以线可以伸进空白到 10–12px 净距。下面 SVG 填满轨道、无 viewBox（1 单位 = 1 CSS 像素）；同一个 8px 箭头在对象堆叠时转向下。

```html
<style>
  .flow-link { display: block; width: 100%; min-width: 48px; height: 16px; align-self: center;
    color: color-mix(in srgb, var(--foreground) 70%, var(--background)); }
  .flow-link .down { display: none; }
  @media (max-width: 560px) {
    .flow-link { grid-column: 1; height: 40px; }
    .flow-link .across { display: none; }
    .flow-link .down { display: inline; }
  }
</style>
<svg class="flow-link" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.5">
  <defs>
    <marker id="flow-head" orient="auto" markerUnits="userSpaceOnUse" refX="8" refY="5" markerWidth="10" markerHeight="10">
      <path d="M1 1L8 5 1 9" stroke-linecap="round" stroke-linejoin="round"/>
    </marker>
  </defs>
  <line class="across" x1="1" y1="50%" x2="99%" y2="50%" marker-end="url(#flow-head)"/>
  <line class="down" x1="50%" y1="1" x2="50%" y2="98%" marker-end="url(#flow-head)"/>
</svg>
```

- 每个插图只定义一次 marker 并复用到每条连接；媒体查询断点与布局一致。共享 SVG 场景时，同一 marker 用在投影边界之间的路径；手机宽度沿对象列走，连接杆穿过面之间的空白（即使标签让某行变高）。
- 窄屏校验：在 720px 与 320–360px 检查亮/暗两套的轮廓、可读标签、不透明重叠与连接净距，看渲染结果而非只看源码坐标。

## 小构造示例

这是一个表格对象，不是固定版式；按任务替换内容与关系，不要每种组件都套同一个表格。

```html
<svg viewBox="0 0 260 156" role="img" aria-label="带行列的表格">
  <style>
    .technical-sheet { --edge: color-mix(in srgb, var(--foreground) 45%, var(--background));
      --rule: color-mix(in srgb, var(--foreground) 20%, var(--background)); }
    .technical-sheet path { vector-effect: non-scaling-stroke; stroke-linejoin: round; }
  </style>
  <g class="technical-sheet" transform="matrix(1 .25 -.55 .68 66 16)">
    <path d="M0 96H174l2 3.6H2Z M174 0l2 3.6v96l-2-3.6Z" fill="color-mix(in srgb,var(--foreground) 6%,var(--background))" stroke="var(--edge)" stroke-width=".8"/>
    <path d="M0 0H174V96H0Z" fill="var(--background)" stroke="var(--edge)" stroke-width=".8"/>
    <path d="M12 12H162V30H12Z" fill="color-mix(in srgb,var(--foreground) 6%,var(--background))"/>
    <path d="M12 12H162V84H12Z M12 30H162 M12 48H162 M12 66H162 M62 12V84 M112 12V84" fill="none" stroke="var(--rule)" stroke-width=".8"/>
  </g>
  <text x="130" y="144" text-anchor="middle" fill="var(--foreground)" style="font-family:var(--font-mono)">Source records</text>
</svg>
```

- 说明图若是静态交付（不进交互运行时）也可内联到完全自包含的 HTML；颜色改为浅色/深色两套显式值或跟随系统 `prefers-color-scheme`，不依赖运行时变量。
- 不要用 emoji 代替对象；图标只在能提高识别且不喧宾夺主时用。
