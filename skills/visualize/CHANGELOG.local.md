# Local sync log

| Date | Upstream version | Changed files | Notes |
|---|---|---|---|
| 2026-11-09 | 1.0.89 (initial import) | all (verbatim) | SKILL.md host-adapted for pi; see NOTICE.md |
| 2026-11-26 | 1.0.89 (no upstream change) | SKILL.md | Noise pass: explicit-trigger description, save-location rule, host-residue cleanup; see NOTICE.md |
| 2026-11-26 | 1.0.89 + diagram-design 0cf73c3 | restructure | Merged into one skill: zh router SKILL.md + lanes/{mermaid,static-diagram,interactive}; upstream trees moved verbatim under vendor/ (SKILL.md → GUIDE.md); the earlier host patch is superseded by lanes/interactive.md |
| 2026-11-29 | — | references/{interactive,charts}.md, scripts/render.py, NOTICE.md, SKILL.md, lanes/interactive.md | 专有上游件（Codex 插件 1.0.89）移除；交互车道指南、图表说明、渲染脚本改为中文自写；可公开（MIT） |
| 2026-12-16 | — | scripts/run.py, pyproject.toml, uv.lock, lanes/, SKILL.md | 数据图和 PNG 导出按需使用私有 uv 环境 |
| 2026-12-16 | — | 移除 vendor/diagram-design；SKILL.md、lanes/interactive.md、lanes/static-diagram.md、references/interactive.md、NOTICE.md、install-files.txt、scripts/export_png.py、scripts/render.py、tests/visualize.test.mjs | 瘦身：删除第三方 diagram-design 资产与通用设计规范，保留 pi 宿主契约、工具链和图表参考；PNG 导出改为自带脚本 |
| 2026-12-27 | — | SKILL.md、lanes/（删除）、scripts/run.py、pyproject.toml、uv.lock、install-files.txt、NOTICE.md、tests/visualize.py | 收敛为单车道（HTML + 内联 SVG）；移除 Mermaid 与 matplotlib 数据图及对应依赖 |
| 2026-12-27 | Codex visualize 1.1.1（能力参考） | assets/runtime.css、assets/runtime.js、scripts/render.py、references/*、SKILL.md、install-files.txt、NOTICE.md、tests/visualize.* | 对齐 Codex visualize 1.1.1 能力：自写运行时（主题/组件/控件/Tweak/轮播/仪表盘/日历/请求瀑布/火焰图/错误堆栈）、ECharts 配方与参考指南；render.py 直接输出含运行时的独立 HTML，支持 --check |
