# 车道：静态精修图（单页 HTML + 内联 SVG）

适用：Mermaid 不够——要求精美、品牌、特定版式，要进文档或 PPT 的 PNG，或 Mermaid 没有的类型（Wardley、泳道、服务蓝图、轴测图等）。能用表格或一小段话说清就不画；数据多或要交互 → `interactive.md`。

## 规则

- 单页 HTML，内联 SVG，自包含、离线可开；不引外部脚本和字体，用本机已安装字体。
- SVG 必须有 `viewBox="0 0 W H"`；未指定比例时用 16:9（1600×900）或 4:3。
- 密度：一图一个主题，≤9 个主节点、≤12 条连线；超了拆成总览 + 细节。
- 连线：优先正交折线，圆角 6–8；标签带背景遮罩；避免交叉和穿框。
- 文字：中文用 Noto Sans CJK SC，西文用 Open Sans；字号 ≥12px，不竖排；标签用用户语言。
- 风格：浅色背景、低饱和面板；强调色 ≤2 处；不用阴影、发光、渐变堆叠。
- 先画线再画节点；留出标题图例区；窄屏外层加 `overflow-x: auto`。
- 画完自查：文字不溢出/不遮挡、坐标不越界、中文不缺字、标签不重叠。

## 导出

```bash
python3 "<skill-dir>/scripts/run.py" png diagram.html out.png 2
```

- 末尾参数为缩放倍数（默认 2，1–4）。首次按需同步 Playwright 到 `.venv`；缺 Chromium 时按脚本提示执行 `python3 "<skill-dir>/scripts/run.py" setup png` 打印的解释器 `-m playwright install --only-shell --no-remove chromium`。
- 要 SVG 就直接交付内联 `<svg>`（含所需样式），或从 HTML 提取首个 `<svg>`；确保可离线打开。
- 导出前确认 `viewBox` 有值；导出后看一次 PNG（不写未验证的「通过」）。
