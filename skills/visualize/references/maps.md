# 地图

- 让地图占主导；最多一个紧凑详情区，只加请求的控件；只按要求用示意地图。
- 几何数据用用户提供或可信来源的 GeoJSON，并内嵌进 fragment（契约禁止 fetch/XHR）。边界不可得时，画有来源的坐标点，或说明缺口并改画图表/表格；**绝不编造轮廓**。
- 常用来源与版本：
  - 美国 Census 边界（2017）：`us-atlas@3.0.1`（`states-10m.json` / `counties-10m.json`，jsDelivr）。州用两位 FIPS 字符串，县用五位 FIPS；县文件也含州；`states-albers-10m.json` 只能配 identity 投影。
  - 国家边界：Natural Earth 经 `world-atlas@2.0.2`（`countries-110m.json` / 更细的 `countries-50m.json`）。`feature.id` 是三位 ISO 数字代码；`@d3-maps/atlas@1.0.0` 的 `world/countries/countries-110m.json` 用三位字母代码（在 `feature.properties.id`）。
  - TopoJSON 需先转 GeoJSON（用 `topojson-client` 离线转换并裁剪到所需范围），再内嵌或放同页 `<script type="application/json">`；ECharts `registerMap` 只接收 GeoJSON。
- 在 fragment 里用 Python/Node 离线裁剪、简化到目标区域和 <1 MB；不要把整份世界高精度边界塞进页面。
- 地图下方注明边界来源、年份与许可（如 Compact 的“Sources and licenses”披露）；Census 边界是统计用途，不是法律描述；国家边界不代表对领土主张的立场。
- ECharts 用 `geo` 层 + 散点/连线/热力；区域数据映射前检查未匹配行、标签与坐标；保留完整区域底图（无数据区域用 `--muted` 或淡色，和 0 区分）。色阶用 `visualMap` 带图例，缺失值单独标「无数据」。
- 散点经纬度与区域使用同一投影/坐标系；散点透明度与大小别掩盖底图；小范围可直接手绘 SVG，比硬塞地图库更清晰。

```js
// 先以 <script src="https://cdn.jsdelivr.net/npm/echarts@6.1.0/dist/echarts.min.js"></script> 引入 ECharts
// fragment 中已内嵌 <script type="application/json" id="geo">…GeoJSON…</script>
const geo = JSON.parse(document.getElementById("geo").textContent);
echarts.registerMap("region", geo);
const chart = echarts.init(document.getElementById("map"), "viz");
chart.setOption({
  tooltip: { trigger: "item", confine: true },
  visualMap: { type: "continuous", min: 0, max: 1, calculable: true, left: 8, bottom: 8,
    text: ["高", "低"], inRange: { color: ["#e5f2ff", "#339cff", "#0d4f99"] } },
  series: [{
    type: "map", map: "region", roam: false, label: { show: false },
    data: rows.map(r => ({ name: r.name, value: r.rate })),
  }],
});
```

- 分段/分级上色时阈值固定，不随筛选变化；连续量用单色阶或发散色阶；色盲友好且不只靠红色表示高低。
- 地图工具提示写区域名 · 数值 · 单位；缺数据写「无数据」，不要显示为 0。
- 交互：缩放/平移只在地图内（`roam: true` 或按钮），不要锁死页面滚动；键盘可点的区域/详情尽量用相邻表格或按钮补充。
- 响应式：地图容器高度固定/按宽高比，窄屏缩放标签或隐藏次要地名；图例不压地图区域。
