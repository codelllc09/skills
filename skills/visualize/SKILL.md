---
name: visualize
description: "可视化入口，按任务选车道：结构/概念图 → Mermaid 代码块，或单页 HTML + 内联 SVG（精美、品牌、进文档/PPT、要 PNG）；有真实数据要静态图 → matplotlib/seaborn（PNG/PDF/SVG）；要交互、模拟、UI mockup、地图、日历等 widget → 独立交互 HTML。像素图不在此；PPT 内图表走 pptx 的 addChart()。"
license: MIT
---

# visualize

`<skill-dir>` 指本文件所在目录。

不归本 skill：照片、插画、纹理等像素图；PPT 内图表（用 `pptx` 的 `addChart()`）；项目页面或组件。表格或一段话说得清就不画。

## 路由

| 输入信号 | 车道 | 产物 |
|---|---|---|
| 表达结构或概念：架构、流程、时序、状态、ER、依赖、层级、旅程 | `lanes/mermaid.md` | Mermaid 代码块；要图用 `mmdc` |
| 同上，且要求精美、品牌、特定版式、进文档或 PPT，或 Mermaid 没有的类型 | `lanes/static-diagram.md` | 单页 HTML + 内联 SVG → PNG |
| 有真实数据要静态图：论文、报告、打印，要矢量或精确尺寸；统计图形 | `lanes/data-figure.md` | PNG / PDF / SVG（matplotlib） |
| 有真实数据要看、要 hover 筛选、调参模拟、动态或 widget | `lanes/interactive.md` | 交互 HTML |
| UI mockup、地图、日历、火焰图等 | `lanes/interactive.md` | 交互 HTML |

阶梯：Mermaid → 静态 SVG → 交互 HTML，低档够用就不升档。用户指定形态（PNG / HTML / 交互 / Mermaid）就按指定走。只读命中的 `lanes/` 文件；组合多条时再按需多读。

## 运行环境

- 各车道及本文命令中的 `python3`，Windows 用 `py`（或 `python`）代替。
- 数据图、PNG 导出用 `scripts/run.py`：首次使用由 uv 按 `uv.lock` 同步依赖到本目录 `.venv`。项目内安装（`<项目>/.agents/skills/` 及其他非全局路径）复用 uv 共享缓存；全局安装（`~/.agents/skills/`，旧版 `~/.pi/agent/skills/` 同）不读写 uv 缓存。需 Python 3.11–3.14，Windows 可用 `py`；离线加 `--offline`。字体和 Chromium 另备。
- 交互页用 `scripts/render.py` 包装（仅标准库）；Mermaid 用 `mmdc`。这些不建环境。

## 全局规则

- 落盘：项目内（cwd 在 git 工作树，或有 `package.json` / `pyproject.toml` / `Cargo.toml` / `go.mod`）→ `<cwd>/visualizations/`；其它位置 → `~/Documents/visualizations/<YYYY-MM-DD>_<主题slug>.<会话id前8位>/`，一场对话一个子目录（`date +%F`、`${PI_SESSION_ID:0:8}`）。Mermaid 代码块不落盘。
- 汇报：产物写成 `[文件名](file:///绝对路径)` 链接（Windows 用 `file:///C:/...`），加一句结论；用户要看图就 `xdg-open`（Windows 用默认浏览器或 `start`）。不叙述内部过程。
- 验证：每车道一条，见各 `lanes/`；没跑过的不写「通过」。
- 字体：西文 Open Sans，中文 Noto Sans CJK SC（SC 优先），等宽 Noto Sans Mono / Noto Sans Mono CJK SC，衬线 Noto Serif / Noto Serif CJK SC；用户或品牌指定才换。
- 提问门槛：只在用户提到品牌/样式、或图超出预算要拆分时问；其余直接做。
- 上下文被压缩后，改图前重读命中的车道文件。

## 参考

- `lanes/`：各车道流程与验证
- `references/charts.md`、`references/charts-echarts.md`：图表选型与 ECharts 逐族 option
- `scripts/render.py`：交互 fragment 包装；`scripts/run.py`：数据图执行与 PNG 导出
- 依赖分组见 `pyproject.toml`，来源见 `NOTICE.md`，改动见 `CHANGELOG.local.md`
