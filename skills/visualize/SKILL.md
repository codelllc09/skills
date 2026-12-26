---
name: visualize
description: "可视化与交互工具（主动使用）：解释原理、探索「如果…会怎样/什么变了」、比较或检视时，主动生成单页 HTML 图表、地图、mockup、说明插图、仪表盘与 widget（日历/瀑布图/火焰图/堆栈等），可导出 PNG。"
license: MIT
---

# visualize

`<skill-dir>` 指本文件所在目录；相对路径都从这里解析。

**主动使用**：用户在理解原理、探索「如果……会怎样 / 什么变了」、比较或检视数据与系统时，即使没明说，只要图或交互页明显更有用就主动做。但不要只因请求含数据或页面就画；要表格给表格；独立网站、应用、组件或项目改动不归本 skill。

## 快速路径（默认，优先走这里）

标准销售/指标仪表盘或常规数据页：**直接用一条命令生成，不要重写模板**。

1. `python3 "<skill-dir>/scripts/make_dashboard.py" orders.csv dashboard.fragment.html [--title 标题]`（自动复制模板并注入 CSV；表头需 `date,region,channel,orders,revenue,refunds`，列名不同才去改模板的 `parseRows` 映射）。
2. `python3 "<skill-dir>/scripts/render.py" dashboard.fragment.html dashboard.html`
3. `python3 "<skill-dir>/scripts/run.py" check dashboard.html`；**只跑这一次**，通过就交付；只有失败或用户要求视觉打磨时才看截图/再修。

**读取预算**：走快速路径时**只需读 `templates/dashboard.html`（需要改动时）或 `references/runtime-api.md`；不要读 `assets/runtime.js/css`、`scripts/*.py` 源码，也不要通读其它 `references/`**。模板不满足时才按需读**一份**对应参考（图表 → `charts.md`；地图 → `maps.md`；mockup → `mockups.md`；说明插图 → `technical-illustrations.md`；其它 widget → 对应文件）。不要为了“全面”把参考文件全读一遍。

## pi 宿主事实

- 没有内联渲染面：产物是单页 HTML，在浏览器打开。`render.py` 把 fragment 与运行时（主题、CSS、控件、微件、`VizCharts`）合成独立 HTML。
- 没有模型回调：详情/下钻在页内；状态用 `localStorage`（`window.visualizeState` / `openai.widgetState` 兼容层）。
- 运行时 CSS/JS 已内联；`VizCharts.mount` 按需加载钉版 ECharts 6.1.0。小数据常规图优先内联 SVG，可完全零外链。

## 输出契约

- fragment 不是完整文档（无 doctype/html/head/body），<1 MB，根元素唯一 id；写真实换行，不写 `\"`/`\n` 转义或把 HTML 塞进字符串。
- 页面只放可视化与必要标签/图例/无障碍文本；解释放回复正文。每图有事实性标题（度量+范围），副标题/轴写单位、时间范围、分母或筛选。
- 静态资源只用钉版公共 CDN（jsDelivr / unpkg / cdnjs / esm.sh）并注明；**不引 Google Fonts 或远程字体**（用 runtime 本机字体栈）。不用 `fetch`/XHR/WebSocket。脚本用 `<script type="module">`，用事件监听。
- 合成：`render.py <fragment.html> <out.html>`（`--serve` 预览，`--check` 离线校验）。验证：`render.py --check` + `run.py check`；主交互能改变画面。没看过结果不写「已验证」。
- 汇报：`[文件名](file:///绝对路径)` + 一句结论；用户要看就 `xdg-open`（Windows 默认浏览器或 `start`）。不叙述内部过程。

## 设计系统（可选基线，不是审美上限）

- 运行时的类与元件是加速器：可以自由写 CSS/HTML 覆盖它，别为套类牺牲设计；但主题变量、可访问性与已有交互组件应复用，避免重造轮子。速查见 `references/runtime-api.md`。
- 颜色跟系统亮暗：用 `var(--...)` / `light-dark()`；不写死亮暗色值。分类色 `--viz-series-1..6`；同一实体全页同色；颜色必须配文字/形状/线型。
- 语义 HTML、原生控件、键盘可达、保留 focus、触控目标约 44px、非 hover 也能看关键值；动态结果 `aria-live="polite"`；尊重 `prefers-reduced-motion`。
- 图表统一 `await VizCharts.mount(el, option)`（自动 token/字体/tooltip/轴/图例/响应式/明暗重绘，`fmt` 格式化）；色板显式用 `VizCharts.tokens().series`，不靠库默认。每图 `role="img"` + `aria-label` 或 `.sr-only` 摘要。
- 控件：`<dash-date-range>`、`<dash-filters>`、`<dash-tabs>`；KPI `<dash-metric>`（label/unit/delta/sparkline）；表格 `<dash-table>`（默认分页 10 行、排序、行详情）；`Tweak` 给 mockup 设计控件；`.viz-carousel` 做变体轮播。

### 仪表盘/数据页默认成品清单

- KPI 带前期同长度比较（涨跌+含义色）与迷你趋势；趋势图叠「前期」虚线并直接标峰值/最新/转折；可切度量与拆分。
- 二维类别比较（如区域×渠道）默认并排/堆叠柱；热图只用于 ≥3×3 且必须验证色阶能区分。
- 贡献/退款用瀑布图（起止锚点中性色，只给涨/跌两色）；占比环图 ≤5 片，中心放总量，另列数值与百分比。
- 明细表 >12 行默认分页、列可排序、点行显示详情。一个主视图占主导，控件靠近它影响的证据；不要等权重卡片墙。
- 数据量：趋势 ≥8–12 个时间点；散点 ≥12–20 个点；不够换柱/点图/表格。
- 配色策略：普通趋势/排名 single-root；对比/带符号 ≤2 根色 + 中性；分类身份最多 5 根色，超出归「其他」；带符号值不默认红绿（除非业务语义明确）。
- 避免：3D/倾斜图、装饰性渐变/发光、无必要双轴、关键值只在 hover/tooltip；静态截图也要能读懂主结论。
- 交付前自查：颜色编码确实有区分度；KPI 与原始数据一致；亮/暗与 360px 都正常；console 无错误。

## 参考（按需，只读命中的一份）

| 场景 | 读什么 |
|---|---|
| 仪表盘模板（先看这个） | `templates/dashboard.html` |
| 运行时元件/CSS/VizCharts API | `references/runtime-api.md` |
| 图表选型、构图、配色与示例 | `references/charts.md`（或 `charts-echarts.md` / `charts-examples.md` / `comparisons.md` 单份） |
| 筛选/日期/Breakdown/状态 | `references/controls.md` |
| 地图 | `references/maps.md`；UI mockup → `references/mockups.md`；说明插图 → `references/technical-illustrations.md`；仪表盘细节 → `references/dashboards.md` |
| Widget | `references/widgets/{calendar,waterfall,flamechart,stacktrace}.md` |

### 静态图与 PNG 导出（离线自包含）

静态结构/概念图或不需交互的精美图：单页 HTML + 内联 SVG，自包含离线可开，不引外部脚本/字体；SVG 必须有 `viewBox`（默认 16:9 1600×900 或 4:3）；一图一主题，≤9 主节点、≤12 连线；正交/圆角折线、标签带底、避免交叉穿框；文字中文 Noto Sans CJK SC / 西文 Open Sans，≥12px；浅色低饱和、强调色 ≤2、不用阴影发光渐变；自查文字不溢出/不遮挡/中文不缺字。导出 PNG：`python3 "<skill-dir>/scripts/run.py" png diagram.html out.png 2`（缩放 1–4，默认 2）；导出后看一次。

## 全局规则

- 落盘：项目内（git 工作树或有 `package.json`/`pyproject.toml`/`Cargo.toml`/`go.mod`）→ `<cwd>/visualizations/`；其它 → `~/Documents/visualizations/<YYYY-MM-DD>_<主题slug>.<会话id前8位>/`，一场对话一个子目录（`date +%F`、`${PI_SESSION_ID:0:8}`）。
- 汇报：`[文件名](file:///绝对路径)`（Windows `file:///C:/...`）+ 一句结论；用户要看就 `xdg-open`（Windows 默认浏览器或 `start`）。不叙述内部过程。
- 字体：西文 Open Sans，中文 Noto Sans CJK SC（SC 优先），等宽 Noto Sans Mono / Noto Sans Mono CJK SC，衬线 Noto Serif / Noto Serif CJK SC；用户或品牌指定才换。
- 提问门槛：只在用户提到品牌/样式、或图超出预算要拆分时问；其余直接做。
- 上下文被压缩后，创建/修改可视化前重读本文件。
- 运行时/检查/模板：`assets/runtime.css|js`、`scripts/render.py|run.py|check_page.py|export_png.py`、`templates/dashboard.html`；依赖与改动见 `NOTICE.md`、`CHANGELOG.local.md`。
