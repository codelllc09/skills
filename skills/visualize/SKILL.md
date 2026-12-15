---
name: visualize
description: "可视化总入口，按任务选车道：①结构/概念图（架构、流程、时序、状态、ER、依赖、层级）→ Mermaid 代码块，或手绘 SVG 单页（可导 PNG，用于要求精美、品牌、进文档或 PPT 的场合）；②有真实数据要出图 → matplotlib/seaborn 静态图（PNG/PDF/SVG，论文与报告），要交互、模拟、UI mockup、地图、日历等 widget → 交互式 HTML。像素图不在此；PPT 内图表走 pptx 的 addChart()。"
license: MIT
---

# visualize

`<skill-dir>` 指本文件所在目录。第三方原件在 `vendor/`（原样、英文、不改写）；其余为本 skill 中文自写。两者冲突时以本文件和 `lanes/` 为准。

## 先判归属

不归本 skill：

- 照片、插画、纹理等像素图 → 不归本 skill，靠宿主的生图能力（如 Codex 内置 `image_gen`）；宿主没有就直说
- PPT 内的图表 → `pptx` 的 `addChart()`（原生图表）；PPT 没有原生形式的（如 Sankey）才由本 skill 出图
- 要的是项目里的页面或组件（交付物）→ 在项目里做，不进本 skill

## 路由

| 输入信号 | 车道 | 产物 |
|---|---|---|
| 表达结构或概念：架构、流程、时序、状态、ER、依赖、层级、旅程 | `lanes/mermaid.md` | Mermaid 代码块；要图用 `mmdc` |
| 同上，且要求精美、品牌、特定版式、进文档或 PPT，或类型 Mermaid 没有 | `lanes/static-diagram.md` | 单页 HTML → PNG/SVG |
| 有数据要看：表格、数据集、多系列、要 hover 筛选 | `lanes/interactive.md` | 交互 HTML |
| 要交互：可调参数、模拟、动态；UI mockup；地图；日历、火焰图等 widget | `lanes/interactive.md` | 交互 HTML |
| 有真实数据要出静态图；论文、报告、打印要矢量或精确尺寸；统计图形；随手看一眼数据 | `lanes/data-figure.md` | PNG / PDF / SVG（matplotlib） |

阶梯：Mermaid → 静态 SVG → 交互 HTML，低档够用就不升档。有真实数据时，静态图走 data-figure，交互页走 interactive。用户指定了形态（PNG / HTML / 交互 / Mermaid）就按指定走。只读命中车道的那个 `lanes/` 文件。

一条车道表现力不够、达不到任务要求时，组合多条，以完成任务为先；此时按需读多个 `lanes/` 文件。常见组合：结构图配时序图（两张 Mermaid，或合成一张 static 单页）；数据图配交互（data-figure 出静态图，要 hover 再做 interactive 页）；static 单页内嵌 data-figure 导出的 SVG。

## 运行环境

数据图和结构图 PNG 导出用 `scripts/run.py`，首次使用时由 uv 按 `uv.lock` 同步所需依赖到本目录的 `.venv`。需本机 Python 3.11–3.14，Windows 可用 `py`。离线时在子命令前加 `--offline`，仅使用已装的 Python 依赖。字体和 Chromium 另备。

HTML 包装、SVG 导出、校验和导入脚本直接用 Python 标准库。Mermaid 图片用 `mmdc`。这些操作不建环境。

## 全局规则

- 落盘：项目内（cwd 在 git 工作树内，或有 `package.json` / `pyproject.toml` / `Cargo.toml` / `go.mod`）→ `<cwd>/visualizations/`；其它位置（含家目录）→ `~/Documents/visualizations/<YYYY-MM-DD>_<主题slug>.<会话id前8位>/`，一场对话一个子目录：首次落盘时用 `date +%F` 和 `${PI_SESSION_ID:0:8}` 拼出，本场后续产物都放进去；压缩后拿不准，按会话 id 后缀找回。slug 用 ASCII 小写连字符，从任务主题取名。不写 `/` 和系统临时目录。Mermaid 代码块不落盘。
- 提问门槛：只在用户提到品牌或样式、或图超出预算要拆分时问一句；其余直接做，假设写在交付物旁。
- 汇报：产物路径写成 `[文件名](file:///绝对路径)` 链接（Windows 写 `file:///C:/...`），点击即用系统看图器打开可缩放；再加一句结论。不叙述内部过程、控件、脚本。用户说打开或看大图就 `xdg-open`（Windows 用默认浏览器或 `start`）。资源估算按会话规则。
- 验证：每车道一条，见各 `lanes/` 文件。没跑过的检查不写「通过」。
- 字体：西文 Open Sans，中文 Noto Sans CJK SC（SC 字形优先），等宽 Noto Sans Mono / Noto Sans Mono CJK SC，衬线 Noto Serif / Noto Serif CJK SC。各车道配置从这套取；用户或品牌指定字体时才换。
- 会话被压缩后，再改可视化前重读命中的车道文件。

## 参考与来源

- `references/interactive.md`：交互页契约、设计系统、组合模式；`references/charts.md`：图表选型与实现；`charts-echarts.md`：ECharts 逐族 option。中文自写，一次读完再动手
- `scripts/render.py`：fragment 包装成独立页，`--serve` 本地预览
- `vendor/diagram-design/`：cathrynlavery/diagram-design v2.6.136（MIT，原样）。`references/type-*.md` 是 45 种图的版式，`scripts/` 是校验与导出
- 依赖分组见 `pyproject.toml`，来源见 `NOTICE.md`，改动见 `CHANGELOG.local.md`
