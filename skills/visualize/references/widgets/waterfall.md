# 请求瀑布 widget

用 `<viz-waterfall>` 展示一次请求的时间跨度（span）。运行时已内置，无需 import。只给 id、name、parentId、startMs、durationMs 即可。图上已有起迄、耗时、父项与选中详情，勿重复写 attributes 或额外图例。无需搜索与缩放时加 `compact`。

```html
<viz-waterfall id="request" title="GET /api/orders/42"></viz-waterfall>
<script>
  const request = document.getElementById("request");
  request.spans = [
    { id: "http", name: "GET /api/orders/{id}", service: "orders-api", startMs: 0, durationMs: 120 },
    { id: "sql", parentId: "http", name: "SELECT orders", service: "postgres", startMs: 10, durationMs: 80 },
    { id: "cache", parentId: "http", name: "GET customer:7", service: "redis", startMs: 20, durationMs: 15 },
  ];
</script>
```

## API

- `title`、`description` 属性：标题与上下文。
- `.spans`：赋值渲染，替换数组更新。
- 每个 span：
  - `id`：必需唯一字符串；`name`：必需操作名；`startMs`：必需非负起始偏移（ms）；`durationMs`：必需非负耗时（ms）。
  - `parentId`：可选父 span id（省略/null 为根）；父必须存在且不能成环。
  - `service`：可选服务名，显示在标签旁。默认墨蓝，选中后变赭色，错误使用红色。
  - `status`：可选 `ok` / `warning` / `error`。
  - `attributes`：可选对象（字符串/有限数字/布尔值），在详情里显示。
- 可选属性/属性式赋值：
  - `.durationMs`：总时间范围，默认从最晚 span 结束推导；显式值必须为正且覆盖所有 span。
  - `.criticalPath`：span id 数组（追踪系统记录的依赖路径时传）；没有记录时省略，不推测因果关系。
  - `.viewState`：读取/恢复可序列化状态（选择、搜索、排序、时间模式、缩放与平移）；赋回即可恢复。
- `viz-state-change` 事件：`event.detail.state` 保存回 `viewState`；`event.detail.selection` 为 `null` 或 `{ spanId, name, startMs, durationMs, endMs, parentId, selfMs }`。
- 赋值后自动渲染；`.ready` 是可选 Promise（截图前等待）。非法输入在页面内显示错误并派发 `viz-error`（`detail.message`）。
- 限制：最多 20,000 span、128 层嵌套；每个 span 最多 100 个属性。
- 内置控件：总耗时/自身耗时切换、排序（起始/耗时/名称）、搜索、缩放（1×/2×/4×）+ 平移、行选择详情。

自身耗时从父区间扣除所有直接子区间的并集。自身模式按实际位置分段画出。描述重叠时分清同一父项和仅深度相同的项。
