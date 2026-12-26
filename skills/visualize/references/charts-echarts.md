# 图表：ECharts 6 实现

选型与构图见 `charts.md`；本文件把各族落到 ECharts option。ECharts 6.1.0（Apache-2.0），经 jsDelivr 引入并在页脚注明。原生族：bar boxplot candlestick chord custom effectScatter funnel gauge graph heatmap line lines map parallel pie radar sankey scatter sunburst themeRiver tree treemap——没有 histogram / waterfall / sparkline，按下面配方做。

## 引入与统一接线

```html
<footer class="text-small text-muted">Charts: Apache ECharts 6.1.0</footer>
<div data-chart="c1" style="height:360px" role="img" aria-label="各区域订单周趋势"></div>
<script type="application/json" data-option="c1">{ ...option... }</script>
<script src="https://cdn.jsdelivr.net/npm/echarts@6.1.0/dist/echarts.min.js"></script>
<script type="module">
  const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const token = { ink: css("--foreground"), muted: css("--muted-foreground"), line: css("--border"), bg: css("--background"),
    series: [1,2,3,4,5,6].map(i => css(`--viz-series-${i}`)) };
  echarts.registerTheme("viz", { color: token.series,
    textStyle: { fontFamily: '"Open Sans","Noto Sans CJK SC",system-ui,sans-serif', color: token.ink },
    aria: { enabled: true } });
  function mount(el) {
    const option = JSON.parse(document.querySelector(`[data-option="${el.dataset.chart}"]`).textContent);
    const chart = echarts.getInstanceByDom(el) ?? echarts.init(el, "viz", { renderer: "canvas" });
    chart.setOption(option, true);
    new ResizeObserver(() => chart.resize()).observe(el);
    return chart;
  }
  for (const el of document.querySelectorAll("[data-chart]")) mount(el);
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => location.reload());
</script>
```

- option 放 `application/json` 节点；含函数的 option（formatter、symbolSize）才写进 module。
- 主题开关变化时重新读取 token 并 `setOption`（canvas 解析不了 CSS 变量——先解析成实际颜色）；不要写死亮/暗色值。
- 容器必须有高度；`aria` 打开或给容器 `role="img"` + `aria-label`；`tooltip.confine: true` 防裁切。
- 同一 DOM 不重复 `init`（先 `getInstanceByDom`）；重渲染前 `dispose`；导出或高 DPI 时 `renderer: "svg"`。
- 大量点用 canvas；动画首帧 300ms 内到位，状态切换只过渡变化属性；`prefers-reduced-motion` 时设 `animation: false`。

## 族 → option 要点

| 族 | option 要点 |
|---|---|
| 折线 / 面积 | `xAxis: {type: "time"\|"category"}`；`yAxis: {scale: true}`（不强制从 0 起）；`series: [{type: "line", showSymbol: false, areaStyle: {opacity: .12}, emphasis: {focus: "series"}}]`；多系列高亮一条靠 `emphasis.focus`；标记点用 `markPoint`/`markLine` |
| 柱状 / 排名 | 类别多横排：`xAxis: {type: "value"}`、`yAxis: {type: "category", data: 按值排序}`；纵柱基线 0；`itemStyle.borderRadius` 适度；直接值标签 `label: {show: true}` |
| 直方图（无原生） | JS 分箱 → 区间标签做 `xAxis.category`，`series: [{type: "bar", barCategoryGap: 0}]`；注明组距；不要对已计数数据再分箱 |
| 箱线 | `{type: "boxplot", data: [[min,q1,med,q3,max],…]}`；离群点另加 `scatter`；原始样本可叠点；`markPoint` 标均值 |
| 散点 | `{type: "scatter", itemStyle: {opacity: .6}, symbolSize: 按值}`；>1000 点加 `dataZoom`；异常点 `markPoint`；密度用 `heatmap` 或降透明 |
| 堆积 / 归一化 | `series: [{type: "bar", stack: "total"}, …]`；份额 `yAxis: {max: 1}` 时先算比例；隐藏系列后重算份额，不只改图例 |
| 环形 / 饼 | `{type: "pie", radius: ["58%","82%"], itemStyle: {borderColor: token.bg, borderWidth: 2}}`，≤5 片，其余归「其他」；中心放总量；`label` 直接标份额 |
| 瀑布（无原生） | 两个 `bar` 同 `stack`：透明辅助 series 垫底 + 实体 series；总量列单独一项；用 `itemStyle` 上涨跌色；tooltip formatter 显示净额；顺序按贡献/因果 |
| 漏斗 | `{type: "funnel", sort: "descending", gap: 4, label: {position: "inside"}}`；tooltip 给份额与环比转化；阶段按输入顺序 |
| Sankey | `{type: "sankey", data: [{name}], links: [{source,target,value}], lineStyle: {color: "gradient"}, emphasis: {focus: "adjacency"}}`；节点 ≤15，小项合并；多于两级用多层列 |
| 热力 / 相关矩阵 | `grid` + `{type: "heatmap"}` + `visualMap: {type: "continuous", calculable: true}`；对称矩阵只填下三角；配 `.sr-only` 摘要 |
| 日历热力 | `calendar: {range: "2026"}` + `{type: "heatmap", coordinateSystem: "calendar"}` |
| sparkline（无原生） | `{type: "line", symbol: "none", silent: true}`，轴与 grid 全 `show: false`、边距 0；多实例注意 `dispose` |
| 甘特 / 区间 | `custom` series 画矩形或 `bar` 用 `yAxis.category` + 透明起点堆叠；时间轴按真实起止值 |
| 树图 / 旭日 / 火焰图 | `treemap`：`upperLabel.show`、`breadcrumb.show`、`nodeClick: "zoomToNode"`；或 `sunburst`；静态火焰图可直接用 `<viz-flame-chart>` |
| 地图 | 见 `maps.md`：`registerMap(name, geojson)` + `{type: "map", map: name}` / `geo` 层 + `visualMap` / `effectScatter` / `lines` |
| 网络 / 关系 | `graph: {layout: "force"}`；节点 ≤50；标签 `label.show` 只给重点；边权用线宽 |

## 更新、联动与坑

- 用 `chart.setOption(nextOption, {notMerge: true})` 或精准合并；切换度量时轴标签/单位/tooltip 一起更新。
- 更新不要重建整个图表：全局只 `init` 一次，`setOption` 改数据与坐标域；用 `dispatchAction` 高亮。
- 联动：`echarts.connect([...])` 共享 `dataZoom`，或一个控制器过滤后对每张图 `setOption`；每张图用同一显式颜色域。
- 点击下钻只改本页数据/详情面板；无宿主回调。
- 大数格式 `axisLabel.formatter` 用 k/M；轴刻度 4–8 个；`splitLine` 只留一种方向；tooltip 用 `valueFormatter` 加单位。
- 同一 dataZoom 的 slider 放底部；`tooltip.trigger: "axis"` 用于趋势，散点/饼用 `item`。
- 图表头部标题用 HTML `h2`/`h3`，不用 ECharts `title`，这样与 `.text-small` 副标题、控件排版一致。
