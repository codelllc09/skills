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
| 2026-12-27 | — | assets/runtime.css、assets/runtime.js、templates/dashboard.html、references/runtime-api.md、references/dashboards.md、references/charts-echarts.md、SKILL.md、scripts/check_page.py、scripts/run.py、tests/visualize.* | 质量改进：提升 runtime 基线（卡片/KPI/表格分页）、新增 VizCharts 主题助手与 dashboard starter、加 runtime API 速查和浏览器检查命令 |
| 2026-12-27 | — | SKILL.md、references/charts.md | 参考同类 skill 增补：标题/副标题规则、数据量门槛、配色策略与带符号/瀑布色规、主视图主导与反模式自查 |
| 2026-12-27 | — | templates/dashboard.html、scripts/make_dashboard.py、scripts/render.py、SKILL.md、references/dashboards.md、tests/visualize.py | 加速：模板内嵌 CSV 占位并新增 make_dashboard.py 一条命令生成 fragment；SKILL 收敛读取预算与单次检查流程；render --check 跳过 text/plain 数据脚本 |
| 2026-12-27 | — | templates/dashboard.html | 固化第二轮实跑修復：全期间无等长前期不显示假 delta、客单价拆分不堆叠、退款瀑布连线与负号、占比过滤零值、明细默认日期倒序与手机列收敛 |
