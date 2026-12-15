# 车道：交互 HTML

适用：有数据要看（表格、数据集、多系列、hover 筛选），要交互（可调参数、模拟、动态），UI mockup，地图，日历，火焰图等 widget。静态结构能用 Mermaid 说清 → `mermaid.md`。

## pi 宿主事实

- 没有内联渲染面：产物是独立 HTML，fragment → `scripts/render.py` 包装成 sandbox iframe，用户在浏览器打开。
- iframe 宽占满窗口、高 `100vh - 2rem`，超高在 iframe 内滚动；用 Playwright 预览要进 `page.frameLocator("iframe")`。
- 无宿主 API：下钻不回调模型，详情在页面内显示；控件状态用 `localStorage` 持久化。

## 契约

1. 写 fragment（无 doctype、html、head、body）；根元素唯一 id，用 `document.getElementById` 取根；不用 fetch、XHR、WebSocket；<1 MB。
2. 静态资源只用 jsDelivr / unpkg 的公共 CDN，钉死版本号，页脚注明；优先原生 SVG/Canvas/DOM 零依赖，关键信息不能只在库渲染层。
3. 落盘按 SKILL 全局规则；fragment 与渲染页都保留；文件名为 ASCII 小写连字符。
4. 渲染：`python3`（Windows 用 `python`）`<skill-dir>/scripts/render.py <fragment 绝对路径> <out.html 绝对路径>`；看效果加 `--serve`。
5. 验证：渲染成功；JS 无未定义标识符；查询的元素存在；主交互能改变画面；必要时用 Playwright 截图自查。没看过结果不写「已验证」。
6. 中文页：根元素 `lang="zh-CN"`，覆盖 `--font-sans: "Open Sans","Noto Sans CJK SC",sans-serif` 与等宽字体栈，避免选到 JP/TC 字形。
7. 汇报：`[文件名](file:///绝对路径)` 加一句结论；用户要看就 `xdg-open`（Windows 默认浏览器或 `start`）。

## 参考

- 有图表先读 `references/charts.md`（选型与实现要点）；引 ECharts 再读 `references/charts-echarts.md`。
- 可键盘操作、语义标签、颜色不作为唯一编码、图表附文字摘要；动效尊重 `prefers-reduced-motion`。
