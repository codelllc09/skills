# NOTICE — 来源说明

本 skill 为中文自写，随仓库以 MIT 发布。第三方件与参考如下。

## 随附的浏览器发行包

`assets/vendor` 包含 [D3 7.9.2](https://www.npmjs.com/package/d3/v/7.9.2)（ISC）、[Observable Plot 0.6.19](https://www.npmjs.com/package/@observablehq/plot/v/0.6.19)（ISC）和 [Apache ECharts 6.1.0](https://www.npmjs.com/package/echarts/v/6.1.0)（Apache-2.0）。各文件保留原有声明，末尾附依赖许可与 NOTICE，按需一并内嵌到 HTML。第三方文件遵循各自的许可。

## 思路参考（未复制文本或代码）

- OpenAI Codex 插件 `visualize` 1.0.89：fragment 契约与 sandbox 包装的思路。该插件为专有件，本仓库不含其任何文件。
- openai/codex `codex-rs/tui/assets/inline_visualization/`（Apache-2.0）：`scripts/render.py` 的设计令牌取向参考了其配色方向，未拷贝文件。

## 历史

- 2026-11-09 自 Codex 1.0.89 导入上游件并做 pi 宿主适配；2026-11-26 与 diagram-design 合并为三车道路由。
- 2026-11-29 上游专有件移除：交互车道的指南、图表说明、渲染脚本改为中文自写，本 skill 可公开。
- 2026-12-16 移除 vendor/diagram-design（5.8MB）：静态图车道改为自写精简指南，PNG 导出改为自带脚本。
- 2026-12-27 移除 Mermaid、matplotlib 数据图车道及依赖（只保留 PNG 导出所需的 Playwright）；随后对齐 Codex visualize 1.1.1 的能力：参考其设计系统、图表/地图/mockup/插图/仪表盘/控件/状态与微件覆盖面，自写 `assets/runtime.css`、`assets/runtime.js` 及中文指南，未复制其专有文字、脚本或资产。
- 2026-12-27 质量改进：runtime 视觉基线与 `dash-metric`/`dash-table` 增强，新增 `VizCharts` 主题助手、`templates/dashboard.html` starter、`references/runtime-api.md` 与 `scripts/check_page.py`。

## 本地改版參考

- [Vega-Lite 筛选](https://vega.github.io/vega-lite/docs/filter.html)、[分组统计](https://vega.github.io/vega-lite/docs/aggregate.html)与 [Observable Plot group](https://observablehq.com/plot/transforms/group) 的先处理数据、后编码视图。命令只处理显式字段，不执行表达式。
- [Anatomy](https://github.com/orinocoz/anatomyskill/blob/main/SKILL.md) 的运动几何检查与 [Geometry DSL](https://github.com/shand001/geometry-dsl) 的约束式构图。通用交点计算参考 MathWorld 的[圆与圆](https://mathworld.wolfram.com/Circle-CircleIntersection.html)和[圆与直线](https://mathworld.wolfram.com/Circle-LineIntersection.html)。
- [Supermemory SVG Animations](https://github.com/supermemoryai/skills/blob/main/svg-animations/SKILL.md) 的分组变换和 [Isometric Figures](https://github.com/Quegenx/agent-skills/blob/main/skills/web-ui/isometric-figures/SKILL.md) 的可操作机械图解。局部坐标、蒙版和播放由本地运行时处理。
- [Microsoft Flint Chart Author](https://github.com/microsoft/flint-chart/blob/main/agent-skills/flint-chart-author/SKILL.md) 与 [OpenAI Grammar of Graphics](https://github.com/openai/plugins/blob/main/plugins/build-web-data-visualization/skills/grammar-of-graphics-and-declarative-visualization/SKILL.md) 的字段映射和声明式绘图。CSV 入口复用本地渲染器。

以下只採用設計思路。元件、資料處理與瀏覽器檢查均由本技能實作，未引入下列專案的程式或資產。

- [Visual Explainer](https://github.com/nicobailon/visual-explainer/blob/main/plugins/visual-explainer/SKILL.md) 的首屏圖解及短註。
- [Playground](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/playground/skills/playground) 的調參即時回饋。
- [Data Visualization](https://github.com/anthropics/knowledge-work-plugins/blob/main/data/skills/data-visualization/SKILL.md) 的編碼選擇、簡化格線與可讀性檢查。
- [Frontend Design](https://github.com/anthropics/skills/blob/main/skills/frontend-design/SKILL.md) 的主次層級和刪減裝飾。
- [pi-openui](https://github.com/newtonapple/pi-openui) 的簡短描述、鍵盤操作和窄螢幕體驗。
- [Visual Explainer Kit](https://github.com/nicobailon/visual-explainer/blob/main/plugins/visual-explainer/references/kit.md) 以短標籤描述圖形，佈局和 SVG 由渲染器產生。
- [AntV Infographic](https://github.com/antvis/Infographic/blob/main/skills/infographic-creator/SKILL.md) 先按資料形狀選範本，每類提供完整最小例子。
- [Atlassian visualization](https://github.com/atlassian-labs/data-visualization-skill/blob/main/skills/visualization/SKILL.md) 共用配色與布局設定，平常走快速模式。
- [Science Simulation Author](https://github.com/dimgouso/science-sim-author/blob/main/science-sim-author/SKILL.md) 把模擬參數、狀態和繪製分開，處理超出範圍的輸入。
- [Isometric Explainer](https://github.com/rohitg00/ai-engineering-from-scratch/blob/main/.claude/skills/isometric-explainer/SKILL.md) 先確立狀態與事件，再讓共用幾何工具繪圖。
- [Visualise](https://github.com/bentossell/visualise/blob/main/SKILL.md) 快速選擇合適的 SVG、圖表或有狀態的元件。
- [Vizli](https://github.com/weisberg/agent_tools/blob/main/tools/vizli/skills/explainer/SKILL.md) 區分外層 HTML 與圖中 SVG 的角色。
- [Pretty Mermaid](https://github.com/imxv/Pretty-mermaid-skills/blob/main/SKILL.md) 分支明示條件，窄螢幕改直向，檢查多語標籤。
- [DeerFlow Chart Visualization](https://github.com/bytedance/deer-flow/blob/main/skills/public/chart-visualization/SKILL.md) 按用途挑圖，交由統一入口接收參數。
- [Onsen Chart Skill](https://github.com/onsen-ai/chart-skill/blob/main/SKILL.md) 依資料密度取捨文字和圖例。
- [Interactive Explainers](https://github.com/obahareth/skills-public/blob/main/interactive-explainers/SKILL.md) 操作要讓人看見中間變化，只重繪相關元件。
- [Hermes Concept Diagrams](https://github.com/NousResearch/hermes-agent/blob/main/optional-skills/creative/concept-diagrams/SKILL.md) 統一箭頭間距，預留文字寬度。
- [Data to Viz](https://github.com/ynhy513/data-to-viz-skill/blob/main/SKILL.md) 先辨認資料形狀，再核對讀者要比較的關係。
- [OpenAI Visualize Data](https://github.com/openai/plugins/blob/main/plugins/data-analytics/skills/visualize-data/SKILL.md) 構成圖保留分母，依任務和類別數決定長條或圓餅。
- [AntV Chart Visualization](https://github.com/antvis/chart-visualization-skills/blob/master/skills/chart-visualization/SKILL.md) 選擇圖表後只填資料和少量通用選項。
- [Geometry DSL](https://github.com/shand001/geometry-dsl/blob/main/SKILL.md) 用角度約束生成圖形並校驗。
- [Diagram Skill](https://github.com/GentaAmeku/diagram-skill/blob/main/skills/diagram/SKILL.md) 資料描述內容，由程式配置位置與外觀。
- [Learn Visualize](https://github.com/amosblomqvist/learn/blob/main/skills/visualize/SKILL.md) 以少量視覺元素說明單一關係。
- [SVG Figure](https://github.com/neuromechanist/research-skills/blob/main/plugins/figures/skills/svg-figure/SKILL.md) 留意箭頭比例、文字中心和路徑終點。
- [Charts and Graphs](https://github.com/mgifford/accessibility-skills/blob/main/skills/charts-graphs/SKILL.md) 的辨色以外的標記方式。
- [Explainer](https://github.com/overment/skills/blob/main/skills/explainer/SKILL.md) 的統一主題和選取狀態檢查。
- [SVG Charts](https://github.com/cptntrps/svg-charts/blob/main/SKILL.md) 的欄位與堆疊規則。
- [Visualization Strategy](https://github.com/openai/plugins/blob/main/plugins/build-web-data-visualization/skills/visualization-strategy-and-critique/SKILL.md) 的行動版圖例和控制項位置。
- [Draw.io Skill](https://github.com/keathmilligan/drawio-skill/blob/master/drawio/SKILL.md) 的流程方向與外側回路。
- [SVG Builder](https://github.com/nguyenvanphituoc/shapeup-sdlc-plugin/blob/main/.claude/skills/svg-builder/SKILL.md) 的畫框及文字檢查。
- [Visual Regression and Layout QA](https://github.com/yangweizhao97-glitch/agent-skills-codex/blob/main/skills/visual-regression-and-layout-qa/SKILL.md) 的狀態與標籤檢查。
- v21 的統計與座標約定參照 [D3 分位數](https://d3js.org/d3-array/summarize#quantile)、[Observable Plot 箱形圖](https://observablehq.com/plot/marks/box)、[GeoJSON](https://www.rfc-editor.org/rfc/rfc7946.html) 與 [PROJ Web Mercator](https://proj.org/en/stable/operations/projections/webmerc.html)，實作不依賴這些程式庫。
