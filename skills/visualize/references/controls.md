# 控件与交互

控件放在图表/视图之外的 `.viz-controls` 行；同一可视化相关控件成组，标签可见；移动端字段最多两列并堆叠。只加请求的或明显说明问题所必需的控制；每个状态一种机制；不要凭空造搜索、筛选、重置。只有多个选项挤不进一行时才用下拉；少量选项用按钮（`aria-pressed`）或 `<dash-tabs>`。

## 选择最小够用的控件

| 读者要做 | 最小控件 |
|---|---|
| 过滤到一个值 | 带「全部」选项的单选下拉或 `<dash-filters>` |
| 比较分组（Breakdown） | 图旁按钮或下拉：默认「无」，按渠道/区域拆分 |
| 改变时间粒度 | 单选按钮组；从原始数据重新聚合桶 |
| 切换度量 | Tabs 或分段按钮；同时更新轴标签、单位与 tooltip |
| 检视/隐藏系列 | 用图表自身 tooltip 与图例（ECharts legend）；≥6 系列必须能隐藏/恢复 |
| 选日期或加过滤维度 | `<dash-date-range>`、`<dash-filters>`（运行时提供） |
| 调参数/模拟 | 原生 `input[type=range]` + 当前值 + 单位在值旁；`aria-live="polite"` 播报结果 |

## Breakdown 规则

- Breakdown 改变当前图如何画同一份过滤后数据；保持时间桶、总体总量、其他图和明细行不变；「无」恢复原图。
- 可加趋势默认先画面积/总量，拆分后可堆叠；柱按周期内堆叠。实际与目标并列，各自拆分。
- 唯一人数：两群体覆盖全体且每期已知交集时，只叠「仅 A / 两者 / 仅 B」三段；各自先减去交集，交集只算一次。否则分群体比较。
- 速率、均值、分位数、重叠群体、带符号比较或明确要求比较时：每组一条线或分组柱；按所选粒度重算度量；只在需要独立面板时用分面。
- 核验：每期各渠道之和 == 每周总量；切换区域后各段 tooltip 值的和正确；颜色域保持稳定。

## 日期范围 `<dash-date-range>`

```html
<div class="visualize-controls">
  <dash-date-range id="dates" default-range="14d"></dash-date-range>
</div>
<div id="trend" style="height:320px"></div>
<script type="module">
const dates = document.getElementById("dates");
dates.bounds = { start: "2026-04-01", end: "2026-04-21" };
function draw() {
  const period = dates.value; // {start, end} 或 null
  const visible = period ? rows.filter(d => period.start <= d.day && d.day <= period.end) : rows;
  updateChart(visible);
}
dates.addEventListener("change", draw);
draw();
</script>
```

- `bounds` 用 ISO 日期；`default-range` 支持 `7d` / `14d` / `30d` / `all`，默认 `14d`，滚动窗口以 `bounds.end` 为终点；手动日期要点「应用」提交。
- 程序改 `dates.value = {start, end}` 或 `null`（恢复默认）是静默的，改完自己 `draw()`；`change` 事件 `detail.value` 带当前范围。
- 滚动窗口以最新覆盖报告日为终点；手动日期保持固定；数据更新时同步更新 `bounds`。

## 过滤维度 `<dash-filters>`

```js
const scope = document.getElementById("scope");
scope.items = [
  { id: "region", label: "区域", blockIds: ["sales"], options: ["华东", "华南"].map(v => ({ value: v, label: v })) },
];
function draw() {
  const { region } = scope.value; // 未选 = 不限制
  render(rows.filter(r => !region || r.region === region));
}
scope.addEventListener("change", draw);
draw();
```

- 选项始终从完整数据构建；缺席选择 = 不限制；`scope.value = {}` 重置后自己 `draw()`。
- `blockIds` 标出受影响的块 id；由你的 `change` 监听统一重绘这些块。

## Tabs 与下拉

- `<dash-tabs id="views" aria-label="度量"></dash-tabs>`：`views.items = [{value:"orders",label:"订单"},…]`，`views.value = "orders"`；选中有 `change` 事件；组件处理键盘方向键。`variant="underline"` 做导航样式。代码赋值静默，改完自己重绘。
- 下拉用 `<label class="form-label">分组<select class="form-select" id="group">…</select></label>`；监听 `change`，从原始行重新聚合，传给图表完整新 option（含颜色域）；不要把选项塞进图表容器内。

## 可编辑数字与状态

- 数字输入在用户输入 `0.` 时 `valueAsNumber` 可能是 `0`；比较 `input.valueAsNumber !== validNumber` 后再回写值，避免擦掉小数点和光标跳动。缺失/不兼容值用默认值（保留合法的 0）。
- 每次保存替换整份状态：多个输入时合并最新对象，保留其它字段：

```js
const input = document.getElementById("hours");
const root = document.getElementById("explorer");
function state() { return window.visualizeState.get() || {}; }
function restore() {
  const saved = state().hours;
  const hours = Number.isFinite(saved) && saved >= 0 ? saved : 18;
  if (input.valueAsNumber !== hours) input.value = hours;
  draw(hours);
}
restore();
document.addEventListener("openai:set_globals", restore);
input.addEventListener("input", () => {
  const hours = input.valueAsNumber;
  if (!Number.isFinite(hours) || !input.validity.valid) return;
  window.visualizeState.set({ ...state(), hours });
  draw(hours);
});
```

- 只把有用选择/参数写进状态（≤16 KiB），不存派生大表、密钥或图片；交互后保存，不在加载时保存。

## 交互自查

- 主交互能改变画面/读数；筛选项组合后总量与分项对得上；隐藏系列后标签、份额、图例一致。
- 键盘可达、焦点可见、触控目标够大；动态结果用 `aria-live="polite"`；错误用 `role="alert"`。
- 窄屏 320px 下控件换行不溢出；日期/下拉不被图表遮挡。
