# 仪表盘（独立页）

pi 没有 Codex 的 Dashboard Page 宿主；用单页 HTML 里的运行时布局部件搭一个可筛选、可排序、可联动的工作台。

**最快起步**：`python3 "<skill-dir>/scripts/make_dashboard.py" orders.csv dashboard.fragment.html` 一条命令把 CSV 注入模板，再 `render.py` 合成；模板已包含 KPI+sparkline、前期对照、峰值标注、区域×渠道合并/堆叠柱、占比环、退款瀑布、分页可排序明细与行详情。表头不同时才改 `parseRows` 映射；API 速查见 `runtime-api.md`（不用读 `runtime.js` 源码）。

## 布局部件

- `<dash-layout>`：12 列网格（窄屏 6 列）。
- `<dash-block id="sales" heading="月度销售" span="6">`：块容器，`span` 为该块占的 12 列比例（默认 12）；`variant="prose"` 做文字块；带头部的块把操作放 `slot="header-actions"` 内容里，由你自己放进块头。
- `<dash-metric id="orders">`：KPI 数值 + 涨跌 chip + 趋势 sparkline。设置 `.config = { label, value, unit, delta, deltaLabel, betterWhen, trendValues }`；缺失周期用 `null`；每个对比从同一过滤后历史计算。
- `<dash-table id="records">`：可排序分页表。`.config = { columns: [{field,label,format?,decimals?,align?}], rows, rowKey, pageSize }`（默认每页 10 行，`pageSize: 0` 关闭分页）；点击列头排序；点行（`rowKey`）派发 `row-select` 事件 `detail.row`，选中行带 `aria-selected`；过滤后整体替换 `rows`，若当前选中行不在新结果里由你清空详情。

```html
<dash-layout id="grid">
  <dash-block span="12" heading="">
    <div class="viz-controls">
      <dash-date-range id="dates" default-range="30d"></dash-date-range>
      <dash-filters id="scope"></dash-filters>
    </div>
  </dash-block>
  <dash-block id="kpi" span="4" heading="周订单">
    <dash-metric id="orders"></dash-metric>
  </dash-block>
  <dash-block id="trend" span="8" heading="趋势">
    <div id="chart" style="height:280px" role="img" aria-label="周订单趋势"></div>
  </dash-block>
  <dash-block id="detail" span="12" heading="记录"></dash-block>
</dash-layout>
<script type="module">
  // 1. 读 dates.value / scope.value 过滤原始行
  // 2. 更新 #orders.config、图表 setOption、#records.config
  // 3. 监听 scope/date 的 change 与 records 的 row-select
</script>
```

图表用 `await VizCharts.mount(el, option)`（自动处理 ECharts 加载、主题 token、响应式与明暗重绘）；不要在 dashboard 里再手抄 token 解析代码。每天/每期一行明细时，KPI 与图表必须从同一份过滤后行集计算，验证总值与分项之和一致。

- 筛选器放在顶部一个块内的 `.viz-controls`；图表宿主用独立空 `<div id>`，`setOption`/`replaceChildren` 前不要让控件或图例挂在会被清空的容器里。
- 保持块 `id` 稳定；改布局只改 `span`/顺序；`row` 属性可加但当前按 DOM 顺序排。
- 指标卡只用能解释当前行为的指标（≤3 个）；用 `trendValues` 给微小趋势，不编造状态卡或次级事实网格填充空白；缺失周期保持 `null`。
- 表格数字列 `number?` 自动右对齐；`rowKey` 用于选择与详情；表格可作为图的精确值附表，但不要重复图里已清楚的每个数字。
- 联动：日期/筛选变更时重算图、指标、表格；表格行选中时高亮图上对应项或更新详情块；筛选后检查各块口径一致（同一天/同一分组）。
- 状态：筛选、选中、排序、块显示选择可用 `window.visualizeState` 保存（≤16 KiB）；恢复时先校验数据里还存在这些选项。
- 已有 Codex 风格的 Dashboard import/`dashboard.js` 代码不能在本页运行；把布局与图表用上面的部件 + ECharts 重写。
- 窄屏：`span≤3` 的块折成两列（KPI 2×2），其余堆叠整宽；控件换行；图表高度不变、标签省略次要项；表格用 `overflow-x: auto` 或减少列。
- 交付前跑 `python3 "<skill-dir>/scripts/run.py" check dashboard.html`。
