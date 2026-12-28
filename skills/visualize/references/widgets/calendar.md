# 日历 widget

用 `<viz-calendar>` 展示带日期的事件。运行时已内置，无需 import；元素自带 `.viz-calendar-surface` 卡片表面与间距。

`view="week"` / `view="month"` 建议用宽视图（独立页全宽即可）；日视图默认。事件带 `date` 用于多天视图；上/下/今日导航自动工作。

```html
<viz-calendar id="calendar-host" date="2026-09-08" start="11:00" end="14:00"></viz-calendar>
<script>
  const calendar = document.getElementById("calendar-host");
  calendar.events = [
    { title: "站会", start: "11:00", end: "11:30" },
    { title: "专注时间", start: "11:30", end: "13:00", tone: "green" },
    { title: "设计同步", start: "13:00", end: "14:00", video: true },
  ];
</script>
```

周视图加 `workweek` 只显示周一到周五，重叠事件会并排，窄屏显示每天的件数，可点日期切换完整日程。加 `interactive` 自动在上方显示所选事件的日期、起止和标题，自己接管详情时加 `no-detail`。

## 属性

| 属性 | 含义 |
|---|---|
| `date` | 必需，锚点日 `YYYY-MM-DD`；也作为未带日期事件的默认日期 |
| `view` | `day`（默认）、`week`、`month` |
| `start`, `end` | 日/周视图可见时段，本地 `HH:MM`，默认 `09:00` / `17:00`；`end` 必须晚于 `start` |
| `time-zone` | 可选显示时区标签；先把源时间换算为该时区的本地日期时间再传入，日历不转换 |
| `now` | 可选锚点日的本地 `HH:MM`；画当前时间线并压暗过去事件；只在时间核实后传 |
| `lang` | 可选标签语言与一周起始日；默认文档语言，再退回 `en` |
| `interactive` | 布尔属性；启用点击/键盘事件选择；只在要处理选择时加 |
| `empty-label` | 可选空状态文案；默认无事件时只显示网格 |
| `events` | 可选 JSON 事件数组；数据来自脚本时优先用 `.events` 属性 |

## 事件数据

`.events = [...]`，最多 200 个对象；整体替换数组更新视图。

| 字段 | 含义 |
|---|---|
| `title` | 必需，事件名 |
| `start`, `end` | 必需，本地 `HH:MM`；`end` 必须更晚，结束允许 `24:00`；跨午夜拆成带日期的两段 |
| `date` | 可选 `YYYY-MM-DD`，默认锚点日 |
| `id` | 可选调用方自有字符串/数字，原样带回选择事件 |
| `tone` | 可选 `blue`（默认）、`green`、`red`、`orange`、`purple`、`yellow` |
| `detail` | 可选次要文字 |
| `video` | 可选布尔，显示视频通话标记 |

工具提示自动生成（完整标题、时间、详情），不要再加重复 tooltip。

`interactive` 时监听 `eventselect`：`event.detail.event` 是原始输入对象，`event.detail.index` 是它在输入数组中的下标。

批量更新用 `.config`：接受 `date`、`view`、`start`、`end`、`now`、`timeZone`、`lang`、`emptyLabel`、`interactive`、`events`；省略项回默认。设置 `.events = undefined` 恢复 `events` 属性数据源。渲染同步，无需等待；交互选择状态由页面自己用 `visualizeState` 保存。
