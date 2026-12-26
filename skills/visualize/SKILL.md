---
name: visualize
description: "可视化与交互工具（主动使用）：解释原理、探索「如果…会怎样/什么变了」、比较或检视时，主动生成单页 HTML 图表、地图、mockup、说明插图、仪表盘与 widget（日历/瀑布图/火焰图/堆栈等），可导出 PNG。"
license: MIT
---

# visualize

`<skill-dir>` 指本文件所在目录；相对路径都从这里解析。

**主动使用**：用户在理解原理、探索「如果……会怎样 / 什么变了」、比较或检视数据与系统时，即使没明说，只要图或交互页明显更有用就主动做。但不要只因请求含数据或页面就画；要表格给表格；独立网站、应用、组件或项目改动不归本 skill。输出用 HTML：动态、空间运动、可调输入或交互都用它。

## pi 宿主事实

- pi 没有内联渲染面：每件产物是**单页 HTML**，在浏览器打开。`scripts/render.py` 把 fragment 与运行时（主题、设计系统、控件、微件、`VizCharts` 助手）合成一个独立 HTML。
- 没有宿主回调：下钻、详情、注解都在页面内显示；状态用 `localStorage` 持久化（运行时提供 `window.openai.widgetState` / `setWidgetState` 兼容层与 `window.visualizeState`）。
- 用浏览器看效果：`xdg-open`（Windows 默认浏览器或 `start`）；要预览服务用 `render.py --serve`。
- 运行时已内联；图表助手 `VizCharts.mount` 会按需从 jsDelivr 加载钉版 ECharts 6.1.0。小数据、常规图形优先手写内联 SVG/JS，做到零外链离线可开。

## 输出契约

### 文件与落盘

- 落盘位置按本文「全局规则」；fragment（可编辑源）与渲染页都保留；文件名 ASCII 小写连字符，如 `orders-explorer.html`。
- 写 fragment 用字面标记：`<div class="card">Hi</div>` 加真实换行，不要 `\"` / `\n` 转义；不要把 fragment 塞进 Python / JS / shell 字符串。
- 单件 < 1 MB：大数据先聚合、分箱、降采样、降精度或删无用字段；不要引多余数据字段。
- 生成的 fragment 根元素给唯一 id，用 `document.getElementById(...)` 取根。

### 内容

- 页面只放可视化本身：必要标签、图例、取值、无障碍文本；不放解释段落、公式、操作说明、叙述式标注。需要解释时放在回复正文里。
- 标题写清度量与范围；不要重复提示词。数值对齐/变化用 `.tabular-nums`；标题与副标题保持在一起。
- 能少放永久面板、工具栏、重复图例、长卡片堆就少放；只加请求的控件，每个状态只用一种机制；不要凭空造搜索、筛选、重置。

### 外部资源与安全

- 静态资源只用版本钉死的公共 CDN：`cdn.jsdelivr.net`、`unpkg.com`、`cdnjs.cloudflare.com`、`esm.sh`；页脚注明依赖与版本。
- **不要引 Google Fonts 或任何远程字体**：用 runtime 的本机字体栈（Open Sans / Noto Sans CJK SC 等）。
- 不用 `fetch`、XHR、WebSocket 或其他 API 调用；数据内联（<1 MB）。无宿主 API；本地交互状态用 `localStorage`。
- 脚本用 `<script type="module">`，用事件监听（不写内联 `onclick=`）。

### 渲染与验证

- 合成：`python3 <skill-dir>/scripts/render.py <fragment.html> <out.html>`（Windows 用 `python`；同一套命令）。`--serve` 起本地预览并打开浏览器；`--check` 离线校验。
- 验证：`render.py --check` 通过；`python3 <skill-dir>/scripts/run.py check <out.html>` 通过（console 0 error、360px 无横向溢出、明暗两套）；JS 无未定义标识符；查询的元素存在；主交互能改变画面并截图自查（`page.locator` 直接定位，无 iframe）。没看过结果不写「已验证」。
- 汇报：产物写成 `[文件名](file:///绝对路径)` 链接（Windows 用 `file:///C:/...`），加一句结论；用户要看图就打开。不叙述内部过程，不宣布「我用了什么 skill / 运行了什么」。

## 运行环境（PNG 导出）

- 静态图导出 PNG 用 `scripts/run.py`：首次按需用 uv 从 `uv.lock` 同步 Playwright 到本目录 `.venv`；全局安装（`~/.agents/skills/`）不读写 uv 缓存；离线加 `--offline`。缺 Chromium 按提示 `setup` 后用打印的解释器执行 `-m playwright install --only-shell --no-remove chromium`。字体另备。
- fragment 合成 HTML、交互运行时不需要 Python 环境。

## 设计系统

运行时的 CSS 与元件是**可选的起点与加速器，不是审美上限**。需要更精致的版式可以自由写 HTML/CSS 覆盖它；不要为了套用运行时类牺牲设计。但主题变量、可访问性与已有交互组件（`dash-*`、`Tweak`、微件）应复用，避免重复造轮子。所有自写样式同样走 `var(--...)` / `light-dark()`，不写死亮/暗色值。

### 颜色与主题

- 跟随系统亮/暗：运行时 token 用 `light-dark()`；自己的颜色也用 `var(--...)` 或 `color-mix()`，不写死白底、黑字、灰线或 Tailwind 色值。
- 文字与背景保持对比：`.text-muted` 只用于次要单位、说明、时间；不用于关键值，且不放在 `.card` 等填充容器上除非对比足够。
- 分类色：`--viz-series-1` 到 `--viz-series-6`；同一实体在所有面板/图例/控件中用同一颜色；用 `color-mix()` 调浅色底和深边框。颜色必须配文字、形状或线型。
- 变化颜色有含义：改善用 `--green`、恶化用 `--red`、无方向用中性色。
- 定量标记（进度条、柱、堆叠段）不加装饰描边；用填充、对比、间距或透明度区分。
- 按钮：高强调 `.btn-primary`；次级 `.btn`；低强调 `.btn-ghost`；选中态用 `aria-pressed="true"` / `aria-selected="true"` / `.is-selected`，自定义选中用 `--primary` / `--primary-foreground`，柔和高亮用 `--accent` / `--accent-foreground`。

可用变量：`--background`、`--foreground`、`--card`、`--card-foreground`、`--popover`、`--popover-foreground`、`--primary`、`--primary-foreground`、`--secondary`、`--secondary-foreground`、`--muted`、`--muted-foreground`、`--accent`、`--accent-foreground`、`--destructive`、`--border`、`--border-strong`、`--input`、`--ring`、`--blue`、`--orange`、`--green`、`--red`、`--purple`、`--yellow`、`--viz-series-1`…`6`、`--font-size-base`、`--font-sans`、`--font-mono`、`--radius`。

### 排版与布局

- 正文 14px / 1.5（`.text-small` 12px）；正文 400 或 500；用 `h1`/`h2`/`h3` 做标题，不重复提示词或附近文字。标题与段落 margin 归零，间距按 `--font-size-base` 取。
- 宽度：设计基准 720px，宽视图最多 1024px，窄到 320px 可用；并排内容放不下就换行堆叠。运行时页面本身自适应；不要写死外层宽度、横向溢出、`position: fixed`、`100vh` 布局（设计控件面板除外）。
- 每个 SVG 按容器实际宽度渲染；窄屏减刻度、去拥挤标注；标注至少 11 屏幕像素；不要缩固定 `viewBox`。
- 语义 HTML；原生 `button`/`input`/`select`/`textarea`；保持键盘 tab 顺序，不加重设 `tabindex`；保留 focus 样式；触控目标约 44px×44px 且不挤破 320px；非 hover 也能看到关键内容与操作。
- 动态结果、选中、模拟更新用 `aria-live="polite"`；校验错误用 `role="alert"`；不要播报每次 hover 或动画帧。

### 组件类

- `.card`：必要数值摘要、选中项详情或有界交互区域；不要嵌卡；顶部最多 2–4 个摘要。
- `.viz-stat` + `.viz-stat-value`：摘要卡里的单个指标；`.viz-grid` 放并列指标/选择（736px 时 2–3 列，窄屏堆叠）；`.viz-row` 放可换行的相关值/行内动作。
- `.viz-controls`：同一可视化的控件行；`.form-label` 直接放字段内；字段最多两列，窄屏堆叠。
- `.viz-tile`（配合 `.btn`）：可选网格按钮，撑满格子。
- `.viz-badge`：只显示用的小状态/类别/值，不做按钮。
- `.progress` + `.progress-bar`：进度条，带 `role="progressbar"` 与 `aria-valuenow` 等。
- `.nav.nav-pills` + `.nav-link`（tabs）：用 `role="tablist"` / `role="tab"` / `aria-controls` / `aria-selected` / 对应 `role="tabpanel"`，运行时自动处理切换与键盘（见「Tabs」）。
- `.table` / `.table-responsive` / `.table-sm`：语义表格；数字列 `.text-end`。
- `.btn` / `.btn-primary` / `.btn-ghost` / `.btn-block` / `.btn-sm`；`.form-label`、`.form-control`、`.form-control-color`、`.form-select`、`.form-range`、`.form-check`、`.form-check-input`、`.form-check-label`、`.form-switch`；`.text-small`、`.text-muted`、`.text-destructive`、`.tabular-nums`、`.sr-only`、`.cursor-interaction`。
- 工具提示：`data-tooltip="短文本"`，可选 `data-tooltip-placement="top|right|bottom|left"`；运行时负责 hover/focus/触控。不要用 `title` 属性替代关键信息。可见标签被截断时，把完整文本放 `data-tooltip`。
- 图标：`<i data-lucide="search" aria-hidden="true"></i>`；静态图标由运行时在加载后替换（从版本钉死的 CDN 拉 Lucide）；动态新增后调 `window.vizRefreshIcons()`。装饰图标 `aria-hidden="true"`，纯图标动作要有 `aria-label`；不加载其它图标库。

### Tabs

`.nav.nav-pills[role="tablist"]` 里放原生 `.nav-link[role="tab"]` 按钮，组加 `aria-label`；每个按钮 `type="button"`、唯一 `id`、`aria-controls`、`aria-selected`，初始项 `.active` + `aria-selected="true"`；面板 `id` 对应 `aria-controls`、`aria-labelledby` 指向按钮，非活动面板 `hidden`。点击与方向键/Home/End 由运行时处理。

### 变体轮播与设计控件（Mockup）

- 见 `references/mockups.md`：`.viz-carousel` + 直接子级 `section[data-variant]`；运行时自动生成上一/下一、计数与选择器，不写轮播 JS/CSS。
- `globalThis.Tweak` 让 mockup 暴露可调参数（滑杆/颜色/开关/下拉）；运行时生成悬浮的 Design 面板。页面初始状态必须先能渲染，`Tweak` 存在才启用。

### 状态层

页面交互状态（筛选、选择、编辑值）写 `localStorage`，用运行时提供的兼容层：
- `window.visualizeState.get()` / `.set(value)`，或 Codex 风格的 `window.openai.widgetState` + `window.openai.setWidgetState(...)`（每 ≤16 KiB，合并字段再覆盖，只存必要内容；不要存密钥/图片）。
- 兼容层：写入后派发 `openai:set_globals` 事件；没有模型回调，`sendFollowUpMessage` 是空操作——所有下钻/解释在页面内完成。

## 内容与可视化

按内容读对应参考（**只读命中的，不要读 `assets/runtime.js` / `runtime.css` 源码**。仪表盘一般只读 `dashboards.md` + `runtime-api.md` + `charts-echarts.md` 即可，其余按需）：

| 要做的东西 | 先读 |
|---|---|
| 仪表盘 starter（复制改数据即可） | `templates/dashboard.html` |
| 运行时元件/CSS 类/`VizCharts` API 速查 | `references/runtime-api.md` |
| 仪表盘布局与指标/表格 | `references/dashboards.md` |
| 图表选型、构图、分析性表达、不确定性与联动 | `references/charts.md` |
| ECharts 各族 option 要点与坑 | `references/charts-echarts.md` |
| 可复制的图表配方与解析型工作样例 | `references/charts-examples.md` |
| 比较组与变化：并列柱、瀑布、箱线、配对 | `references/comparisons.md` |
| 筛选、Breakdown、日期范围、可编辑数字 | `references/controls.md` |
| 地图（GeoJSON、投影、上色、版权） | `references/maps.md` |
| UI mockup、变体轮播、设计控件 | `references/mockups.md` |
| 说明插图、架构/流程、斜投影画法 | `references/technical-illustrations.md` |
| 日历 widget | `references/widgets/calendar.md` |
| 请求瀑布 widget | `references/widgets/waterfall.md` |
| CPU 火焰图 widget | `references/widgets/flamechart.md` |
| 错误堆栈 widget | `references/widgets/stacktrace.md` |

- **仪表盘默认成品清单**（没有模板时也照做）：
  - KPI 带前期同长度比较（涨跌 + 含义色）与迷你趋势；`<dash-metric>` 或自写均可。
  - 趋势图默认叠「前期」虚线（有意义时），直接标出峰值/最新值/转折点；可切换度量或拆分。
  - 二维类别比较（区域×渠道）默认**并排/堆叠柱**；热图只用于 ≥3×3 且必须验证色阶能区分。
  - 贡献/退款用瀑布图；占比环图 ≤5 片，中心放总量，另列数值与百分比。
  - 明细表 >12 行就分页（`<dash-table>` 默认 10 行/页），列可排序，点行显示详情。
  - 每张图有简洁事实性标题（度量 + 范围）；副标题/轴写清单位、时间范围、分母或筛选。
  - 数据量门槛：趋势至少 8–12 个时间点；散点至少 12–20 个点；不够换柱/点图/表格，不硬画趋势。
  - 配色策略：普通趋势/排名 single-root；对比或带符号 ≤2 根色 + 中性；分类身份最多 5 根色（饼/堆叠/并列柱），超出归「其他」；显式用 `VizCharts.tokens().series`，不依赖库默认色板；带符号图表不默认红绿（除非业务语义明确）。
  - 一个主视图占主导，控件靠近它影响的证据；不要做成等权重卡片墙。
  - 页面顶部一个 `max-width` 容器收敛宽度；窄屏 360px 重排，KPI 可两列。
- 图表统一通过 `await VizCharts.mount(el, option)`（自动加载钉版 ECharts 6.1.0、解析主题 token、响应式与明暗重绘；页脚注明 `Charts: Apache ECharts 6.1.0`）；简单小数据优先手写内联 SVG，页面完全零外链。API 见 `runtime-api.md` 与 `charts-echarts.md`。
- 图表必须有轴标签、单位、直接标注关键值；每张图/SVG/Canvas/微件有可用读屏的简短摘要（`role="img"` + `aria-label`/`aria-describedby`，或 `<title>`/`<desc>`，或 `.sr-only` 说明）。只有多个系列无法直接标注时才加图例；颜色配形状/文字。
- 动画：状态切换时移动数据标记（线条/柱重采样）；不播开场动画，不用纯淡入；循环动效禁止；尊重 `prefers-reduced-motion`。
- **交付前视觉自查**：颜色编码确实有区分度（不是全部同一颜色）；KPI 数值与原始数据一致；亮/暗与 360px 都看过；console 无错误；关键值不依赖 hover，静态截图也能读懂主结论。避免等权重 KPI 卡片墙、3D/倾斜图、装饰性渐变与发光、无必要的双轴。

### 静态图与导出（离线自包含）

静态结构/概念图（架构、流程、时序、状态、ER、依赖、层级、旅程、泳道、Wardley 等）或不需交互的精美图/进文档 PPT 的图，可不用运行时：

- 单页 HTML + 内联 SVG，自包含、离线可开；不引外部脚本和字体，用本机已安装字体。
- SVG 必须有 `viewBox="0 0 W H"`；未指定比例用 16:9（1600×900）或 4:3。
- 密度：一图一个主题，≤9 个主节点、≤12 条连线；超了拆成总览 + 细节。
- 连线：优先正交折线，圆角 6–8；标签带背景遮罩；避免交叉穿框。先画线再画节点；留标题图例区；窄屏外层 `overflow-x: auto`。
- 文字：中文 Noto Sans CJK SC，西文 Open Sans；字号 ≥12px，不竖排，用用户语言；风格：浅色背景、低饱和面板；强调色 ≤2 处；不用阴影、发光、渐变堆叠。
- 画完自查：文字不溢出/不遮挡、坐标不越界、中文不缺字、标签不重叠。
- 导出 PNG：`python3 "<skill-dir>/scripts/run.py" png diagram.html out.png 2`（缩放默认 2，范围 1–4）。导出后看一次 PNG；要 SVG 就直接交付内联 `<svg>` 或提取首个 `<svg>`。

## 全局规则

- 落盘：项目内（cwd 在 git 工作树，或有 `package.json` / `pyproject.toml` / `Cargo.toml` / `go.mod`）→ `<cwd>/visualizations/`；其它位置 → `~/Documents/visualizations/<YYYY-MM-DD>_<主题slug>.<会话id前8位>/`，一场对话一个子目录（`date +%F`、`${PI_SESSION_ID:0:8}`）。
- 汇报：产物写 `[文件名](file:///绝对路径)`（Windows `file:///C:/...`），加一句结论；用户要看就 `xdg-open`（Windows 默认浏览器或 `start`）。不叙述内部过程。
- 字体：西文 Open Sans，中文 Noto Sans CJK SC（SC 优先），等宽 Noto Sans Mono / Noto Sans Mono CJK SC，衬线 Noto Serif / Noto Serif CJK SC；用户或品牌指定才换。
- 提问门槛：只在用户提到品牌/样式、或图超出预算要拆分时问；其余直接做。
- 上下文被压缩后，创建或修改可视化前重读本文件。

## 参考

- 运行时：`assets/runtime.css`、`assets/runtime.js`（`VizCharts`、控件、Tweak、微件）；`references/runtime-api.md` 速查；`scripts/render.py` 合成与离线校验
- 模板：`templates/dashboard.html`（复制后替换 `sampleRows()`）
- 检查与导出：`scripts/run.py`（`check` / `png`）、`scripts/check_page.py`、`scripts/export_png.py`
- 依赖与改动：`NOTICE.md`、`CHANGELOG.local.md`
