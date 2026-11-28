# NOTICE — 来源说明

本 skill 为中文自写，随仓库以 MIT 发布。第三方件与参考如下。

## vendor/diagram-design（原样引入）

- 来源：github.com/cathrynlavery/diagram-design，commit `0cf73c3`（v2.6.136）的 `skills/diagram-design/` 子目录，原样拷入；`SKILL.md` 改名 `GUIDE.md`。MIT，许可文本见其 `LICENSE`。
- 同步：clone 里 `git pull --ff-only`，再 `cp -r <clone>/skills/diagram-design/. vendor/diagram-design/` 并改名。

## 思路参考（未复制文本或代码）

- OpenAI Codex 插件 `visualize` 1.0.89：fragment 契约与 sandbox 包装的思路。该插件为专有件，本仓库不含其任何文件。
- Apache ECharts 6.1.0（Apache-2.0）：经 jsDelivr CDN 引用，本仓库不分发其文件
- openai/codex `codex-rs/tui/assets/inline_visualization/`（Apache-2.0）：`scripts/render.py` 的设计令牌取向参考了其配色方向，未拷贝文件。

## 历史

- 2026-11-09 自 Codex 1.0.89 导入上游件并做 pi 宿主适配；2026-11-26 与 diagram-design 合并为三车道路由。
- 2026-11-29 上游专有件移除：交互车道的指南、图表说明、渲染脚本改为中文自写，本 skill 可公开。
