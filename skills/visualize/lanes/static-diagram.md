# 车道：静态精修图（手绘 SVG 单页）

适用：Mermaid 不够——要求精美、品牌、特定版式，要进文档或 PPT 的 PNG，或类型 Mermaid 没有（Wardley、含语义的泳道、服务蓝图、轴测图）。先过一句：表格或一段话能说清就不画。数据多或要交互 → 改走 `interactive.md`。

## 流程

1. 定类型：查下表，读 `vendor/diagram-design/references/type-<名>.md`（必读）
2. 色值与字体：`{ink}` `{accent}` 等占位符到 `references/style-guide.md` 查当前值；中文标签的 Han 回退栈写 `'Noto Sans CJK SC'`，置于上游繁体面（`'Noto Sans TC'` 等）之前；离线或系统字体模式（style-guide § Font source 取 `system`）的本地映射：Instrument Serif → Noto Serif CJK SC，Geist → Open Sans + Noto Sans CJK SC，Geist Mono → Noto Sans Mono CJK SC
3. 复制模板 `vendor/diagram-design/assets/template.html`（另有 `-dark` `-full` `-terminal` `-motion`），替换标题与 SVG
4. 画，跑校验，按需导出
5. 上游两道门禁不采用：不问品牌定制（用户提到品牌或样式才问，选项见 `references/onboarding.md`）；画前只说一句类型与尺寸，不等确认，除非要拆图

## 类型映射（45 → 10 类）

| 类 | `references/type-*.md` |
|---|---|
| 架构、拓扑 | architecture, architecture-delta, deployment, dependency, high-level, dp-integration |
| 流程、逻辑 | flowchart, process, swimlane, data-flow, loop, service-blueprint |
| 时序、状态 | sequence, state, story-map |
| 数据模型 | er, db-schema, uml-class |
| 时间 | timeline, gantt |
| 层级、分解 | tree, nested, layers, org-chart, exploded, axonometric-plan |
| 旅程 | journey, kanban |
| 分析 | quadrant, fishbone, wardley, venn, pyramid |
| 静态图表（≤8 点） | bar, line, scatter, heatmap, waterfall, sankey, treemap, radar, polar |
| 数据平台 | medallion, dp-security-matrix, it-state |

行为承载语义时（扇入队列、安全铺装路、治理目录等）再读 `references/semantic-patterns.md`，选一个主模式。

## 硬规则（全文见 `vendor/diagram-design/GUIDE.md` §4、§6、§7）

- 密度 4/10；≤9 节点、≤12 连线、`accent` ≤2 个元素；超了拆成总览加细节
- 连线六则：只走正交，圆角 r=8；标签带遮罩，离线 6–10px；线不重叠，交叉用跳线；同边扇入各占独立附点，间距 ≥12px；不穿非端点框；遮罩先于节点绘制
- 先画线再画框；`viewBox` 留出底部图例条约 60px；`min-width` 等于 viewBox 宽，外包 `overflow-x: auto`
- 禁：斜线、阴影、`rounded-2xl`、竖排文字、深色底配青紫发光、JetBrains Mono 作通用字体

## 校验与导出

```bash
S=<skill-dir>/vendor/diagram-design
python3 $S/scripts/self_check.py <file.html>                                              # 无三方依赖（Windows 用 python）
~/.virtualenvs/main/bin/python $S/scripts/export_png.py <file.html> <out.png> [scale]   # 需 playwright
~/.virtualenvs/main/bin/python $S/scripts/export_svg.py [--system-fonts] <file.html> [out.svg]
```

- 系统 Python 没有 playwright，导出必须用带 playwright 的解释器（Linux 中央环境 `~/.virtualenvs/main/bin/python`，Windows 为 `~/.virtualenvs/main/Scripts/python.exe` 或带包的解释器）
- 导出只在用户要图时做；尺寸预设（16:9、A4 横向等）见 `references/output-spec.md`，导出细节见 `references/export.md`
- 导入 draw.io、Mermaid、Excalidraw：`references/import-*.md` 加 `scripts/*_extract.py`（Windows 用 `python` 运行），只提取内容不照搬坐标
