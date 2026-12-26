# NOTICE — 来源说明

本 skill 为中文自写，随仓库以 MIT 发布。第三方件与参考如下。

## 思路参考（未复制文本或代码）

- OpenAI Codex 插件 `visualize` 1.0.89：fragment 契约与 sandbox 包装的思路。该插件为专有件，本仓库不含其任何文件。
- Apache ECharts 6.1.0（Apache-2.0）：经 jsDelivr CDN 引用，本仓库不分发其文件
- openai/codex `codex-rs/tui/assets/inline_visualization/`（Apache-2.0）：`scripts/render.py` 的设计令牌取向参考了其配色方向，未拷贝文件。

## 历史

- 2026-11-09 自 Codex 1.0.89 导入上游件并做 pi 宿主适配；2026-11-26 与 diagram-design 合并为三车道路由。
- 2026-11-29 上游专有件移除：交互车道的指南、图表说明、渲染脚本改为中文自写，本 skill 可公开。
- 2026-12-16 移除 vendor/diagram-design（5.8MB）：静态图车道改为自写精简指南，PNG 导出改为自带脚本。
- 2026-12-27 移除 Mermaid、matplotlib 数据图车道及依赖（只保留 PNG 导出所需的 Playwright）；随后对齐 Codex visualize 1.1.1 的能力：参考其设计系统、图表/地图/mockup/插图/仪表盘/控件/状态与微件覆盖面，自写 `assets/runtime.css`、`assets/runtime.js` 及中文指南，未复制其专有文字、脚本或资产。
- 2026-12-27 质量改进：runtime 视觉基线与 `dash-metric`/`dash-table` 增强，新增 `VizCharts` 主题助手、`templates/dashboard.html` starter、`references/runtime-api.md` 与 `scripts/check_page.py`。
