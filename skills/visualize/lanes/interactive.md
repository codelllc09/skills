# 车道：交互 HTML

适用：有数据要看（表格、数据集、多系列、要 hover 筛选），要交互（可调参数、模拟、动态），UI mockup，地图，日历、火焰图等 widget。静态结构 Mermaid 能说清 → 改走 `mermaid.md`。

## pi 宿主事实（优先于一切参考资料）

- 没有内联渲染面。产物是独立 HTML：fragment → `<skill-dir>/scripts/render.py` 包装 → 用户在浏览器打开
- 包装页把 fragment 放进 `sandbox="allow-scripts"` 的 iframe：宽占满窗口，高 `100vh - 2rem`，内容超高时 iframe 内部滚动。用 Playwright 预览时定位要进 `page.frameLocator("iframe")`
- 没有宿主 API：下钻动作不得回调模型，详情显示在页面内；控件状态经 localStorage 持久化

## 契约

1. 写 fragment，不是整页：无 doctype、html、head、body；字面量标记，不放进 Python、JS 或 shell 字符串；根元素唯一 id，用 `document.getElementById` 取根；不用 fetch、XHR、WebSocket；小于 1 MB；静态资源只用 CSP 允许的 CDN（清单见 `references/interactive.md` §1）
2. 落盘按全局规则；fragment 与渲染页都保留；文件名 ASCII 小写连字符
3. 渲染：`python3`（Windows 用 `python`）`<skill-dir>/scripts/render.py <fragment 绝对路径> <out.html 绝对路径>`；要看效果加 `--serve`
4. 验证：渲染成功；JS 无未定义标识符，查询的元素存在，主交互能改变画面；必要时用 Playwright 截图自查。没看过渲染就不写「已验证」
5. 汇报：产物路径写成 `[文件名](file:///绝对路径)` 链接（Windows 写 `file:///C:/...`），加一句结论；用户说现在就看就 `xdg-open`（Windows 用默认浏览器或 `start`）
6. 中文页面：fragment 根元素加 `lang="zh-CN"`，并在根上覆盖 `--font-sans: "Open Sans", "Noto Sans CJK SC", sans-serif` 与 `--font-mono: "Noto Sans Mono", "Noto Sans Mono CJK SC", monospace`；vendor 默认栈没有 Han 面，不覆盖时 Chromium 可能选到 JP/TC 字形

## 写页面前读什么

- `<skill-dir>/references/interactive.md` 一次读完：外链策略、色彩、排印、控件、标签页与表格、图标、组合模式（状态记忆 / 模拟 / mockup / 地图 / 日历与火焰图 / 密集网格 / 总览插图）、无障碍
- 有图表再读 `<skill-dir>/references/charts.md`（选型与实现要点）与 `charts-echarts.md`（ECharts 逐族 option、统一接线）；优先手写 SVG，引库须钉版并注明
- 本文件只写 pi 适配与流程；设计细节不在此重复
