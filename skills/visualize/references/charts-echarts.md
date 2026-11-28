# 图表：ECharts 6 实现

选型见 `charts.md`；本文件把各族落到 ECharts option。ECharts 6.1.0，Apache-2.0。原生 22 族：bar boxplot candlestick chord custom effectScatter funnel gauge graph heatmap line lines map parallel pie radar sankey scatter sunburst themeRiver tree treemap——没有 histogram / waterfall / sparkline，这三族按下面配方做。

## 引入

- 整包（约 1 MB 级，一次引齐）：
  `import * as echarts from "https://cdn.jsdelivr.net/npm/echarts@6.1.0/dist/echarts.esm.min.mjs"`
- 体积敏感时按需：`core.js` + `charts.js` + `components.js` + `features.js` 四个入口（同版本路径），`echarts.use([...])` 注册；导出名如 `BarChart`、`GridComponent`、`CalendarComponent`、`LabelLayout`，以各文件为准
- 钉死版本号；页脚注明依赖

## 统一接线（一处，换 spec 出图）

```html
<div data-chart="c1" style="height:360px"></div>
<script type="application/json" data-option="c1">{ ...option... }</script>
<script type="module">
  import * as echarts from "https://cdn.jsdelivr.net/npm/echarts@6.1.0/dist/echarts.esm.min.mjs";
  echarts.registerTheme("viz", { color: ["#0969da", "#bf8700", "#1a7f37", "#cf222e", "#8250df", "#59636e"],
    textStyle: { fontFamily: '"Open Sans","Noto Sans CJK SC",sans-serif' }, aria: { enabled: true } });
  for (const el of document.querySelectorAll("[data-chart]")) {
    const option = JSON.parse(document.querySelector(`[data-option="${el.dataset.chart}"]`).textContent);
    const chart = echarts.getInstanceByDom(el) ?? echarts.init(el, "viz", { renderer: "canvas" });  // 导出或高 DPI 用 svg
    chart.setOption(option, true);
    new ResizeObserver(() => chart.resize()).observe(el);
  }
</script>
```

option 留在 `application/json` 节点里，不进 JS 字符串字面量；含函数的 option（formatter、symbolSize）才写进 module 脚本。

## 主题与画布

- canvas 不继承 CSS 字体，必须走 `textStyle.fontFamily`（上面主题已含），否则中文落到系统默认字形
- 色板与页面 CSS 令牌一致；`visualMap` 顺序用单色阶，发散用两端色相 + 中性中点
- `tooltip.confine: true`：iframe 内不被裁切；`aria.enabled` 生成可读描述

## 族 → option

| 族 | option 要点 |
|---|---|
| 折线 / 面积 | `xAxis: {type: "time"\|"category"}`，`yAxis: {scale: true}`（不强制从 0 起），`series: [{type: "line", showSymbol: false, areaStyle: {opacity: .12}, emphasis: {focus: "series"}}]`；多系列高亮一条压暗其余靠 `emphasis.focus` |
| 柱状（比较类别） | 类别多就横排：交换两轴 `xAxis: {type: "value"}`、`yAxis: {type: "category", data: 按值排序}`；纵柱默认基线 0 |
| 直方图（无原生） | JS 分箱 → 区间标签做 `xAxis.category`，`series: [{type: "bar", barCategoryGap: 0}]`；注明组距 |
| 箱线 | `series: [{type: "boxplot", data: [[min, q1, med, q3, max], …]}]`；离群点另加一个 `scatter` series |
| 散点 | `{type: "scatter", itemStyle: {opacity: .6}, symbolSize: 按值}`；> 1000 点加 `dataZoom`；异常点用 `markPoint` |
| 堆叠柱 | `series: [{type: "bar", stack: "total"}, …]` |
| 环形 | `{type: "pie", radius: ["58%", "82%"], itemStyle: {borderColor: "#fff", borderWidth: 2}}`，≤ 5 片，其余归"其他" |
| 瀑布（无原生） | 两个 `bar` 同 `stack`：透明辅助 series 垫底 + 实体 series；总量列单独一项；tooltip formatter 显示净额 |
| 漏斗 | `{type: "funnel", sort: "descending", gap: 4, label: {position: "inside"}}` |
| Sankey | `{type: "sankey", data: [{name}], links: [{source, target, value}], lineStyle: {color: "gradient"}, emphasis: {focus: "adjacency"}}`；节点 ≤ 15，小项合并 |
| 排名 | 横向 `bar` 按值排序，`markLine` 画基准 |
| 热力 | `grid` + `{type: "heatmap"}` + `visualMap: {type: "continuous", calculable: true}` |
| 日历热力 | `calendar: {range: "2026"}` + `{type: "heatmap", coordinateSystem: "calendar"}` |
| sparkline（无原生） | `{type: "line", symbol: "none", silent: true}`，轴与 grid 全部 `show: false` / 边距 0；表格内多实例注意 `dispose` |
| 相关性矩阵 | 热力 + `visualMap.inRange.color` 发散三色；上三角不填 |
| 地图 | `echarts.registerMap("cn", geojson)` 后 `{type: "map", map: "cn"}` + `visualMap`；GeoJSON 内嵌或钉版 CDN，小范围直接手绘 SVG |
| 火焰图（无原生） | `treemap`：`upperLabel: {show: true}`、`breadcrumb: {show: true}`、`nodeClick: "zoomToNode"`；或 `sunburst` |

## 坑

- 容器必须有高度（`style` 或 CSS），否则 0 高不渲染
- 同一 dom 不重复 `init`：先 `getInstanceByDom`；重渲染前 `dispose`
- `chart.on("click", …)` 下钻只改本页数据，不回调模型
- 大数据用 canvas，导出与高 DPI 用 `renderer: "svg"`
- 多图联动：`echarts.connect([...])` 或 `dataZoom` 共享
