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
| 2026-12-27 | 本機迭代 | SKILL.md、assets、scripts、templates、references | 新增十四種設定式圖解、離線 CSV 探索、亮暗配色、互動驗收。修正瀑布自耗、火焰圖權重、日曆重疊、外部堆疊切換、減少動態效果下的取色與 SVG 匯出選圖。 |
| 2026-12-27 | 本機迭代 | SKILL.md、assets、scripts、references | 加入成對比較、累積增減、分布和區間帶。支援函數、參數曲線、命名點、門檻刻度與小型堆疊預設展開。強化實機視窗的操作驗收與手機讀值。 |
| 2026-12-27 | 本機迭代 | SKILL.md、assets、scripts、references | 預設套用元件並驗收一次。新增流程圖、滑桿與步驟播放、拖動把手、離散格列、跨日時間、差值、疊圖標註。收斂窄屏排版與停用提示。 |
| 2026-12-27 | 本機迭代 | SKILL.md、assets、scripts、templates、references | 簡化逐步圖、固定時差與流向輸入。預設辨別焦點色、淡化和排除狀態。一次驗收回傳日曆、排序、分支讀值與成品連結。 |
| 2026-12-27 | 本機迭代 | SKILL.md、assets、scripts、references | 分支逐步圖可直接填狀態與前後範圍。連續函數預設不密排圓點。驗收檢查多次取樣都重合的曲線。自訂版面說明移至進階參考。 |
| 2026-12-27 | 本機迭代 | SKILL.md、assets、scripts | 優先用設定式步驟和表單。修正 SVG 文字色與字級優先順序，避免重複時差。驗收涵蓋表單跨版狀態及模擬按鈕回饋。 |
| 2026-12-27 | 本機迭代 | scripts/make_explorer.py、SKILL.md | CSV 標籤、單位、總量、筆數和篩選可分次給定，合併後保留欄位次序。 |
| 2026-12-27 | 本機迭代 | SKILL.md、assets/figures.js、references/runtime-api.md | 區間步驟可用 keep 表示保留方向。自動計算各步範圍、標記與排除區間，驗證矛盾的輸入。 |
| 2026-12-27 | 本機迭代 | SKILL.md、assets、scripts、references | 新增逐列選擇、日曆日甘特圖、互動 SVG 畫布、多選、復位、可排序明細及 CSV 內嵌。 |
| 2026-12-27 | 本機迭代 | SKILL.md、assets、scripts、references | 新增自動存檔路徑、集合圖、分組統計、共用讀數線、混合單位條形圖和表格分頁。修正縮放後的座標、鍵盤焦點與排序狀態。 |
| 2026-12-28 | 本機迭代 | assets/figures.js、assets/figures.css、scripts/check_page.py | 固定色階按資料峰值預選，熱圖保留空值與長列名，加入方向鍵與定位。單點、全缺測折線停用選單並明示檢查範圍。 |
| 2026-12-28 | 本機迭代 | SKILL.md、assets/figures.*、scripts | 新增視窗取景、環形連線、兩兩比較與同尺度剖面。優先按目的選元件，圓框及矩形內的文字隨空間縮小。 |
| 2026-12-28 | 增量 | SKILL.md、references/runtime-api.md | 指定顏色或 SVG 時沿用可匹配的專屬元件。自繪參考移到進階文件。 |
| 2026-12-28 | 增量 | SKILL.md | 靜態圖納入預設流程。將元件速查置於指令末尾，解釋以原始輪廓與數值驅動剖面圖。 |
| 2026-12-28 | 增量 | SKILL.md、assets/figures.*、scripts、references | 新增門檻、比例、疊圖、分類排名、鏡像、家譜、路徑、混色、方格演化與摺疊。靜態流程圖自動排版。驗收覆蓋更多預設和缺圖提示。 |
| 2026-12-28 | 增量 | assets/figures.*、scripts/check_page.py | 流程連線避讓文字，窄版按實測字寬換行。方格符號按主題調整底色。內建檢查核對步進計數、摺疊位置、展開及復位。 |
| 2026-12-28 | 增量 | SKILL.md、assets/figures.*、scripts、references | 新增方向路線、角度組合、投影、座位、共同空檔與分組比率。折線支援逐點標值與持平註記，配對圖可自算百分點。 |
| 2026-12-28 | 增量 | assets/figures.js、SKILL.md、references | 投影缺少高度時一律用倍數，依實際空間決定角標與外引線。保留題目的語言和單位。 |
| 2026-12-28 | 增量 | SKILL.md、assets/figures.*、scripts、references | 新增邊帶面積、抽樣樹、堆疊柱圖與雙線比較。支援具名集合、排班交集、時鐘軸和連續分格。改善分支標籤。 |
| 2026-12-28 | v19 | SKILL.md、assets/figures.*、references | 新增自動回路、多選名單、線段交點、可調邊界、跨日分段人數和機率差。 |
| 2026-12-28 | v20 | SKILL.md、assets/figures.js、scripts/check_page.py | 排班優先顯示整點，改善分支合流和曲線、尺寸標註。檢查標籤裁切及無效讀值。 |
| 2026-12-28 | v21 | SKILL.md、assets、scripts、references | 新增箱形、區間、漏斗、經緯度及聯動圖，支援選擇性記憶與本機追問草稿。驗收增查 320px，修正隔離匯入、CSV 欄位和觸控。 |
| 2026-12-28 | v22 | SKILL.md、assets、scripts/check_page.py、references | 支援長條極值、逐步損耗、指針鐘、多方案計價與可調投影。改善控制項名稱和文字對比檢查。 |
| 2026-12-28 | v23 | SKILL.md、assets、scripts、references | 新增逐筆點圖、非同步請求、任務調序和等候佇列。改善密集格子觸控、窄柱選取及條外標籤檢查。 |
| 2026-12-28 | v24 | SKILL.md、references、assets、scripts/check_page.py | 共用場景支援自適應分欄、按鍵狀態、單步復原、標尺寸與按真實座標出圖。詳細配方移到附件。 |
| 2026-12-28 | v24a | assets/figures.js | 修正場景分欄及舊片段用 ui.layers 時的作用域。 |
| 2026-12-28 | v25 | SKILL.md、assets | 在描述中列明何时主动附图、何时直接回答与耗时边界。隔离分栏样式并补全通用墨色。 |
| 2026-12-28 | v25a | SKILL.md | 描述只留主动使用原则，具体场景与时间预算留在正文。 |
| 2026-12-28 | v26 | scripts/render.py、assets、SKILL.md | 趋势和查询表直接读取 CSV，复用现有图表，支持搜索、分类筛选、排序与分页。 |
| 2026-12-28 | v27 | assets、SKILL.md | 密集标注仅在局部横向滚动，宽表窄屏按行显示，货币符号前置。 |
| 2026-12-28 | v28 | SKILL.md、assets、tests | 触发描述压缩到一句。修复浅色文字、表头断词和筛选状态残留。 |
| 2026-12-28 | v30 | scripts/render.py、assets/linked、SKILL.md、references、tests | CSV 支持长表、标准输入、测量点和热图，原值与共同基准走势可切换。 |
| 2026-12-28 | v31 | scripts/render.py、assets、SKILL.md、references、tests | 支持实际时距、断线、阈值与相对差异，修正来源参数。画布支持局部旋转、圆弧和镂空，场景可倒放。 |
| 2026-12-28 | v32 | SKILL.md | 缩短入口，统一简体说明，将可运行的互动示例放在接口说明之前。 |
| 2026-12-28 | v33 | assets/figures.js、scripts/check_page.py、SKILL.md、references/runtime-api.md、tests | 双杆关节、直线滑轨、切线与圆周视角。自检抽查中间姿态，忽略蒙版编号变化。 |
| 2026-12-28 | v34 | scripts/render.py、assets/figures.js、SKILL.md、references/runtime-api.md、tests | CSV 条件筛选、显式分组聚合与比率，参数轨迹复用动点函数。 |
| 2026-12-28 | v35 | SKILL.md、scripts/render.py、assets/figures.*、tests | 各类 CSV 视图可附结论，来源另列。精简首版步骤，核对指标和单位。 |
| 2026-12-28 | v36 | scripts/export_png.py、scripts/run.py、SKILL.md、references/runtime-api.md、tests | 离线整页 PNG，保留组合图、表格、标题和读数。可指定视口宽度与暗色。 |
| 2026-12-29 | v37 | assets/figures.js、scripts/check_page.py、SKILL.md、references/runtime-api.md、tests | 保留滑杆步长之间的指定停点，抽验布尔约束与切换选项后可能过期的固定说明。 |
| 2026-12-29 | v38 | SKILL.md、assets、scripts、references、templates、install-files.txt、NOTICE.md、tests | 按需内嵌 Plot、D3 和 ECharts。增加常规 CSV 入口、指定列筛选和单页离线检查。优先沿用原稿与上下文。 |
| 2026-12-29 | v39 | SKILL.md、assets、scripts、references、tests | 复用聚合、比例与相邻变化。窄屏查询压缩为双列，验收打印实际横轴刻度，图形和说明共用计算。 |
| 2026-12-29 | v40 | SKILL.md、assets/charts.*、scripts、references、tests | 计算后直接绘图，窄屏保留类别名，并列极值同时标记，多系列兼用点形。Playwright 一次核对布局、读值及可选操作断言，默认不截图。 |
| 2026-12-29 | v42 | SKILL.md、assets/figures.js、scripts、references、tests | 瀑布图常显净变化，配置式图支持 --summary。页面报错定位到 HTML 与源片段。 |
| 2026-12-29 | v42.1 | scripts/check_page.py、tests | 识别同排 SVG 标签横向重叠超过 2 像素的情况，保留异行间距容差。 |
| 2026-12-29 | v43 | SKILL.md、assets/app.*、scripts/render.py、references、tests | --app 复用原生布局、控件读数与画布拖动。修复显式 --lib d3 在重绘时遗漏依赖。 |
| 2026-12-29 | v43.2 | SKILL.md、scripts/check_page.py、references、tests | 恢复数据图优先，明确交付条件。成对的富文本标记在纯文本摘要中显示时提示复核。 |
| 2026-12-29 | v44 | SKILL.md、assets/figures.*、scripts、references、tests | 交互图自动排回路并支持返回全图。--app 复用 CSV 输入。自动核对查询筛选与还原。--one-page 按需检查单页打印。 |
| 2026-12-29 | v44.1 | SKILL.md、assets/figures.js、scripts/check_page.py、tests | 全图模式区分传入与传出，验收核对直接关系、切换和还原，报告已测范围。 |
| 2026-12-30 | v45.1 | SKILL.md、assets、scripts、references、tests | 直接验收完整页面。改进触屏按钮和控件遮挡检查。折线和趋势可按日或月补齐缺测，横条图可逐行相减再汇总。流程图可分列上下游并标明空组。 |
| 2026-12-30 | v46 | SKILL.md、assets/runtime.*、scripts/check_page.py、references、tests | 复用页签原位比较多页，保留控件与焦点。检查页签、面板、整体高度与返回。 |
| 2026-12-30 | v46.1 | SKILL.md、references、scripts/check_page.py、tests | 提供可直接运行的多页对照和同图切换示例。验收检查次页的遮挡、裁切和无效读数。 |
| 2026-12-30 | v46.2 | SKILL.md、scripts/check_page.py、references、tests | 同一张图切参数直接用 scene。检测内层容器只露出部分图形，区分可横滑与裁切。 |
| 2026-12-30 | v46.3 | assets/figures.css、scripts/check_page.py、tests | 图上方的读数按容器宽度分栏。切换同一画布时提示纵向跳动。 |
| 2026-12-30 | v46.4 | SKILL.md | 三分钟只计顺手附图的额外用时。明确要图时优先保证图意、交互和可读性，按需精修。 |
| 2026-12-30 | v46.5 | SKILL.md、scripts、references、tests | 以解释和帮助理解为使用条件。保留 HTML。静态图用 --png 在同一次验收中另存图片并在回复中展示。互动图按需附首屏预览。 |
| 2026-12-30 | v46.6 | SKILL.md | 触发描述补充按需交互，便于探索和比较。 |
| 2026-12-30 | v46.7 | SKILL.md | 明确按需使用交互、附图和验收的条件，校正命令说明。 |
| 2026-12-31 | v47 | assets/runtime.*、assets/charts.js、assets/figures.js、templates/dashboard.html、scripts/check_page.py、scripts/export_png.py、references、SKILL.md、tests | 页面右上角新增手动亮暗主题切换并记忆本机选择；VizTheme API 与 viz-theme-change 事件联动图表重绘。 |
| 2026-12-31 | v48 | assets/figures.*、scripts/check_page.py、references/runtime-api.md、tests | 折線圖 ISO 日期軸改用日期欄與前後日按鈕取代長選單，缺測日吸附最近資料點。 |
| 2026-12-31 | v49 | assets/runtime.*、scripts/check_page.py、scripts/export_png.py、references/runtime-api.md、SKILL.md、tests | 右上角新增批注模式：点选元素/图表点位或拖框区域，编号图钉与面板可编辑删除，自动存本机；可导出可编辑 Markdown、下载及汇入 JSON；PNG/打印隐藏批注层。 |
| 2026-12-31 | v50 | assets/runtime.*、references/runtime-api.md、tests | 批注交互改版：点击批注只进入模式不展开面板，底部精简模式列；输入改为点击处浮卡，清单面板按需展开，图钉可随时点击编辑；旧批注自动迁移表单控件锚点。 |
| 2027-01-01 | v51 | scripts/render.py、scripts/check_page.py、SKILL.md、references/runtime-api.md、tests | 渲染時自動內嵌片段同目錄的圖片與影音並補 `media-src` CSP；`--png` 改原子覆寫同名預覽；界定說明性可視化範圍。 |
| 2027-01-01 | v51a | scripts/check_page.py、scripts/render.py、SKILL.md | 預覽 PNG 權限跟隨 umask；`--png` 說明補同名預覽覆寫；SKILL 明確新建頁面走片段渲染，不手寫整頁或自行 base64。 |
| 2027-01-02 | v52 | assets/runtime.js、assets/runtime.css、scripts/render.py、SKILL.md、references/charts-echarts.md、references/charts.md、tests/visualize.py | 瘦身：runtime 按頁面需求注入功能並保守壓縮（典型 app 頁 195→72 KB）；figures 按 `Viz.<kind>` 依賴裁剪（`Viz.line` 頁由 ~600 KB 降到 ~150 KB）；ECharts 頁加體積警告；SKILL 明確常規頁不讀 scripts/assets 源碼。 |
| 2027-01-02 | v53 | templates/app-starter.html、SKILL.md、scripts/render.py、tests/visualize.py | 依實測反思減流程浪費：新增 80 行 `--app` 長表折線 starter；SKILL 明確優先內建圖表、不准為裝飾重寫 SVG、不要整份讀 dashboard/runtime-api/recipes；`--check` 對成品 HTML 給出改用 `--verify` 提示；`Viz.esc/num/tone/signed` 等純 helper 不再帶入 61 KB figures.css。 |
| 2027-01-02 | v54 | SKILL.md、references/charts.md、references/charts-echarts.md、templates/app-starter.html | 文件釐清 Plot+D3 約 0.5 MB、峰值標註用 `Viz.line` 的 `index`／讀值列／摘要即可，不要改用 Plot 自繪；實測兩模型均回到無 vendor 的 `Viz.line`。 |
| 2027-01-02 | v56 | SKILL.md、references/charts.md、references/charts-echarts.md、templates/app-starter.html、CHANGELOG.local.md | 依實測回退規則式說明與禁止讀源碼條文，改為直接指出源碼入口（figures.js／runtime.js／charts.js）與 starter；保留 runtime 裁剪、壓縮、helper CSS 及 `--check` 提示等程式層優化。 |
| 2027-01-02 | v57 | templates/app-starter.html、references/runtime-api.md、references/runtime-api-advanced.md、SKILL.md、tests/visualize.py | 降低探索成本：starter 補齊峰值徽章、摘要與月份讀值卡；`runtime-api.md` 拆成 15 KB 核心與進階兩檔，SKILL 直接指出 CSV 長表趨勢頁複製 starter 改 FIELDS 即可；保留源碼入口與所有程式層優化。 |
| 2027-01-02 | v58 | templates/app-starter.html、SKILL.md | starter 補上峰值徽章、月份讀值卡、資料表與簡潔標頭插畫，SKILL 給出 `cp app-starter.html report.fragment.html` 的最小流程；實測 DeepSeek 以 48 秒、$0.0081 完成（成本近歷史最低）。 |
| 2027-01-02 | v59 | scripts/render.py、templates/app-starter.html、assets、SKILL.md | 長表用 `--series` 和可重複的 `--metric` 一次產生片段、靜態檢查及離線頁。切換指標和篩選時保留系列色，重算峰值與期初差值。 |
| 2027-01-02 | v60 | templates/app-starter.html、assets、scripts/render.py、SKILL.md、references/runtime-api.md、tests | 自動辨認時間欄、逐期變化及並列最大增量。單獨使用折線圖時省去其他圖種的樣式，未用圖示時省去 Lucide 載入器。 |
| 2027-01-02 | v61 | templates/app-starter.html、assets、scripts、references/runtime-api.md、tests | 介面保留中性色，資料改用六種高區辨配色與折線標記。移除固定插畫，放大刻度、收緊版面，PNG 保留當前讀值並隱藏操作項。修正 CSS 壓縮遺失後代選擇器空格。 |
| 2027-01-02 | v62 | assets/figures.css、assets/runtime.css、tests | PNG 收緊表格行距，隱藏空白查詢欄與操作按鈕，保留篩選條件、筆數與頁碼。 |
| 2027-01-02 | v63 | assets、templates、scripts、references、tests | 收緊儀表板、探索頁和互動元件。寬表自動分行，PNG 保留篩選和讀值。修正淨營收趨勢、缺日、漲跌幅、圖例狀態與隱藏分頁的驗收。 |
| 2027-01-02 | v64 | SKILL.md、assets、templates、scripts、references、tests | 加入即時日期、可展開的篩選摘要、重設與行內明細。穩定圖表位置和鍵盤焦點，保留最後一條系列。滑桿支援逐格調整和直接輸入，時間與座標沿用顯示單位。 |
| 2027-01-02 | v65 | SKILL.md、assets、scripts、references、tests | 設計控件依方案顯示，分開重設並可預覽初值。支援數值、HEX、修改草稿和選用的 Pi 編輯器回填。工具列統一為圖示按鈕。驗收輪播和面板，PNG 隱藏控件。 |
| 2027-01-02 | v66 | SKILL.md、references、scripts/render.py、tests | 單款與多款設計預設提供外觀調參。分析、演示與試算的操作留在內容旁。自訂片段按需載入 UI 輔助函式，保留原樣式。 |
| 2027-01-02 | v67 | SKILL.md、assets、templates、scripts、references、tests | 保留手選日期，峰值獨立重算。調參時顯示作品，可選分頁暫存。驗收試調與還原、日期及短螢幕遮擋。支援 UI 別名與中括號。 |
| 2027-01-02 | v68 | assets、references、scripts/check_page.py、tests | 預覽跟隨目前調整的元件。條件式控件可提示啟用方式。逐組驗收短螢幕定位，檢查外觀與畫布變化及還原。 |
