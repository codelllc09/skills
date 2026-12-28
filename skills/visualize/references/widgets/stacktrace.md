# 错误堆栈 widget

用 `<viz-stack-trace>` 展示应用报告的错误。错误作为数据传入，不需在页面 JS 里真的抛出。运行时已内置，无需 import。

```html
<viz-stack-trace id="failure"></viz-stack-trace>
<script>
  const failure = document.getElementById("failure");
  failure.error = { name: "KeyError", message: "'total'" };
  failure.frames = [
    {
      name: "order_total", file: "orders.py", line: 2, column: 12,
      source: { startLine: 2, lines: ["    return order['total']"] },
    },
    { name: "show_order", file: "orders.py", line: 5, column: 12 },
  ];
</script>
```

## API

- `title`、`description` 属性：标题与上下文。
- `.error`：`{ name, message, stack? }`，字符串字段；`stack` 可选原始堆栈文本；也可直接赋 `Error` 对象。
- `.frames`：结构化帧数组，最近调用在前；省略或空时显示 `.error.stack` 原文。
- `.causes`：可选 `[{ name, message, frames, stack? }]` 表示链式故障；只有原始堆栈文本时 `frames` 传空数组。
- 每个结构化帧：
  - `name` 必需；`file` 可选；`line`、`column` 可选（从 1 起）。
  - `source` 可选 `{ startLine, lines }`（`startLine` 从 1 起，`lines` 是原始源码字符串；查看器不抓源码文件）。
  - `kind` 可选 `app` / `runtime`；连续 runtime 帧折叠成可展开组，顶部自动出现全局隐藏/显示按钮。用 `runtime-label` 属性指定外部依赖的显示名。无源码时只显示已有位置，不构造示例代码。
  - `async` 可选布尔；在下个帧前显示 async 父边界。
  - 选择按栈及帧序号保存，替换或重排帧时清空 viewState。
- 替换数据属性即更新；结构化帧优先于原始 `stack` 文本，切回纯原文时设 `.frames = []`。
- 选择与展开状态用 `.viewState` 读取/保存；`viz-state-change` 事件 `detail.state` 回写，`detail.selection` 为 `null` 或 `{ frameId, name, file?, line?, column? }`。点击帧标题展开源码，再点折叠。
- 赋值后自动渲染；`.ready` 可选 Promise；非法输入显示错误并派发 `viz-error`。
- 限制：每栈最多 2,000 帧、32 个 cause、每帧最多 500 行源码。
