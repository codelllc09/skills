# Runtime API 速查

`render.py` 会把 `assets/runtime.css` 与 `assets/runtime.js` 内联进页面。**不要直接读 runtime 源码**，按本文件用即可；只有除错时才看实现。运行时是可选的基线与快捷方式，不是审美上限：需要更精致的版式可以自由写 CSS，只要保留主题变量和可访问性。

## 主题与常用类

- CSS 变量：`--background`（页面）、`--foreground`、`--card`、`--card-foreground`、`--popover`、`--primary`、`--primary-foreground`、`--secondary`、`--muted`、`--muted-foreground`、`--accent`、`--accent-foreground`、`--destructive`、`--border`、`--border-strong`、`--input`、`--ring`、`--blue`/`--orange`/`--green`/`--red`/`--purple`/`--yellow`、`--viz-series-1`…`6`、`--font-sans`、`--font-mono`、`--radius`。
- 全部用 `light-dark()` / `var(--…)` 跟随系统主题；不写死亮暗色值，不引 Google Fonts（runtime 已用本机字体栈）。
- 类：`.card`、`.widget`、`.viz-grid`、`.viz-stat`、`.viz-stat-value`、`.viz-row`、`.viz-controls`、`.viz-tile`、`.viz-badge`、`.nav.nav-pills` + `.nav-link`、`.progress`/`.progress-bar`、`.table`/`.table-sm`/`.table-responsive`、`.btn`/`.btn-primary`/`.btn-ghost`/`.btn-sm`、`.form-label`/`.form-control`/`.form-select`/`.form-range`/`.form-check`/`.form-switch`、`.text-small`/`.text-muted`/`.text-destructive`/`.tabular-nums`/`.sr-only`、`.cursor-interaction`。
- 工具提示：`data-tooltip="…"`（可选 `data-tooltip-placement`）；图标：`<i data-lucide="search" aria-hidden="true"></i>`，动态新增后调 `window.vizRefreshIcons()`。

## VizCharts（ECharts 6.1.0 助手）

无需手写 `<script src>` 或 token 解析；第一次 `mount` 自动从 jsDelivr 加载钉版 ECharts 6.1.0，自动应用字体、明暗 token、tooltip/图例/网格默认值、`ResizeObserver` 与主题切换重绘。页脚仍注明 `Charts: Apache ECharts 6.1.0`。

```html
<div id="trend" style="height:320px" role="img" aria-label="每日营收趋势"></div>
<script type="module">
const chart = await VizCharts.mount(document.getElementById("trend"), {
  xAxis: { type: "category", data: days },
  yAxis: { type: "value" },
  tooltip: { trigger: "axis" },
  series: [{ name: "营收", type: "line", smooth: true, areaStyle: { opacity: .12 }, data: values }],
});
chart.update({ ...nextOption });   // 切换度量/筛选时重绘
</script>
```

- `await VizCharts.mount(el, option, { renderer: "canvas" | "svg" })` → 返回 `{ update(option), resize(), dispose(), instance }`。
- 自己 option 里的 `color`、`tooltip`、`legend`、`xAxis/yAxis` 会覆盖默认值；`series`、`data` 等原样使用。
- `VizCharts.fmt`：`number(n,digits)`、`compact(n)`、`currency(n,digits)`、`percent(0.18,1)`、`signedPercent(0.18,1)`。
- `VizCharts.tokens()`：返回 `{ background, card, ink, muted, border, ring, series[6], font }` 已解析的实际颜色；需要自己画 Canvas/SVG 时用。
- ECharts 无原生 histogram / waterfall / sparkline；配方见 `charts-echarts.md`。简单小数据（≤ 数百点、常规图形）优先手写内联 SVG，页面可完全零外链。

## 控件与布局元件

### `<dash-date-range>`

```html
<dash-date-range id="dates" default-range="30d"></dash-date-range>
```
`dates.bounds = { start, end }`（ISO 日期）；`dates.value` → `{start,end}` 或 `null`。`default-range` 支持 `7d` / `14d` / `30d` / `all`（滚动窗口以 `bounds.end` 为终点，默认 `14d`）。用户改范围派发 `change`，`detail.value` 为新范围（手动日期点「应用」才提交）。代码设 `value` 静默，改完自己重绘。

### `<dash-filters>`

```js
const scope = document.getElementById("scope");
scope.items = [{ id: "region", label: "区域", options: [{ value: "华东", label: "华东" }] }];
scope.value; // { region?: "华东" }，未选 = 不限制
scope.addEventListener("change", e => draw(scope.value));
```
`change` 事件 `detail.value` 为当前选择对象；`scope.value = {}` 重置（静默）。

### `<dash-tabs>`

`<dash-tabs id="views" aria-label="度量" variant="underline">`；`views.items = [{value,label}]`；`views.value`；用户切换派发 `change`（`detail.value`）；方向键/Home/End 自动支持。

### `<dash-layout>` / `<dash-block>`

```html
<dash-layout>
  <dash-block id="kpi" heading="核心指标" span="3">…</dash-block>
  <dash-block id="trend" heading="每日趋势" span="8">…</dash-block>
</dash-layout>
```
12 列网格，`span` 为占列数（默认 12）；窄屏自动折行。带 `heading` 时自动生成标题；`variant="prose"` 做文字块。块内可控高度图表用 `<div style="height:300px">`。

### `<dash-metric>`

```js
document.getElementById("orders").config = {
  label: "总营收", value: 787983.14, unit: "元", maxDecimals: 2,
  delta: 0.189, deltaLabel: "较前 30 天", betterWhen: "up", // 或 "down" / "none"
  trendValues: [31, 36, 42], trendLabel: "近 4 周",
};
```
渲染标签 + 数值/单位 + 涨跌 chip（数字 `delta` 按比例显示百分比，`±` 与 good/bad 色按 `betterWhen`）+ 内联 sparkline；`trendValues` 支持 `null` 缺口。`delta` 也可传字符串（如 `"−1.2 pp"`）；`deltaFormat: "number"` 时数字不乘 100。

### `<dash-table>`

```js
document.getElementById("records").config = {
  columns: [
    { field: "date", label: "日期" },
    { field: "orders", label: "订单", decimals: 0 },
    { field: "revenue", label: "营收(元)", decimals: 2 },
  ],
  rows, rowKey: "id", pageSize: 10,
};
```
- 默认每页 10 行（`pageSize: 0` 关闭分页），带总数/页码/上一页下一页；列头可点击排序，数字列默认右对齐（`align: "end" | "center"`，`nowrap`）。
- `format(value, row)` 自定义单元格显示；缺值用 `emptyText`（默认 `—`）。
- 设置 `rowKey` 后点击行派发 `row-select`（`detail: { row, key }`），选中行带 `aria-selected="true"`。

## 状态、Tweak 与微件

- 状态：`window.visualizeState.get()` / `.set(obj)`（`localStorage`，≤16 KiB）；兼容 `window.openai.widgetState` / `setWidgetState` 及 `openai:set_globals` 事件；无模型回调。
- `Tweak`：`new Tweak({ container, onChange })`，`addSlider` / `addColorPicker` / `addToggle` / `addSelect`，自动生成悬浮 Design 面板；最多 12 控件/组件。见 `mockups.md`。
- 轮播：`.viz-carousel` + `section[data-variant]`，运行时生成控件，无需 JS。
- 微件：`<viz-calendar>`、`<viz-waterfall>`、`<viz-flame-chart>`、`<viz-stack-trace>`；API 见 `widgets/*.md`。

## 验证命令

```bash
python3 "<skill-dir>/scripts/render.py" fragment.html dashboard.html   # 合成页面
python3 "<skill-dir>/scripts/render.py" fragment.html --check          # 离线结构/JS 检查
python3 "<skill-dir>/scripts/run.py" check dashboard.html              # 浏览器检查（console/360px/明暗）
```
