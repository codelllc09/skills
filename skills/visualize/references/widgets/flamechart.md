# CPU 火焰图 widget

`<viz-flame-chart>` 已内置。区分权重树与有时间顺序的采样，两种输入选一种。

## 聚合数据

仅有含子层总量时，赋 `.tree=[名称,总量,子数组?]`，可嵌套，根值必须为正。例 `host.tree=["入口",8,[["准备",3],["处理",4]]]`。单位属性 `unit` 默认样本，可改为字节等。组件自动计算自身量、占全部百分比，选中显示完整路径。子项合计不可超过父项。横向是总量，不表示起止时刻。事件 `viz-state-change` 的 `detail.selection` 含 name、path、total、self、percent。

## 时间序列

```html
<viz-flame-chart id="profile" title="渲染订单详情" thread-name="主线程" description="每 1 ms 采样一次 CPU"></viz-flame-chart>
<script>
  const profile = document.getElementById("profile");
  profile.frames = [
    { id: "render", name: "renderOrder", category: "JavaScript" },
    { id: "layout", name: "layoutRows", category: "Layout" },
    { id: "paint", name: "paintRows", category: "Paint" },
  ];
  profile.samples = [
    { stack: ["render", "layout"], durationMs: 1 },
    { stack: ["render", "layout"], durationMs: 1 },
    { stack: ["render"], durationMs: 1 },
    { stack: ["render", "paint"], durationMs: 1 },
    { stack: [], durationMs: 1 },
  ];
</script>
```

## API

- 属性：`title`、`description`、`thread-name`。
- `.frames` / `.samples`：赋值渲染，替换数组更新。
- 每个 frame：`id` 必需唯一字符串（被 samples 引用）；`name` 必需函数标签；`category` 可选分组着色。
- 每个 sample：`stack` 必需根→叶的 frame id 数组（空数组合法，表示空闲）；`durationMs` 必需正区间时长（ms）。
- 采样按时间顺序连续排布，保留顺序不要按时长排序。例中 `renderOrder` 含子调用共 4 ms、自身 1 ms，最后 1 ms 空闲；这些是采样估计，不是精确调用耗时。
- 查看器提供搜索、缩放与平移（放大后概览条点击或键盘平移）、函数表、选中调用详情；按 frame 聚合 inclusive/self/连续区段数。
- `.viewState` 读取/保存状态（搜索、缩放区间、选择）；`viz-state-change` 的 `detail.state` 可回写；`detail.selection` 为 `null` 或 `{ callId, frameId, name, startMs, durationMs, selfMs }`（选中单次调用区间）。
- 赋值后自动渲染；`.ready` 可选 Promise；非法输入显示错误并派发 `viz-error`。
- 限制：最多 20,000 frame、20,000 sample；单栈最多 128 帧，全部栈项最多 100,000。
