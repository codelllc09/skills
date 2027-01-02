# Runtime API 速查

預設使用深色文字、單一墨藍主色和中性背景。第 2 色用於對比或選取，明暗模式自動切換。自訂品牌色時一併覆寫亮暗值，保留標籤和線型。

`render.py` 會把內建樣式與執行程式內嵌進頁面。一般需求直接採用預設，只有具體錯誤才查相關實作。使用者要求精修或提供視覺規範時可自訂樣式，保留主題切換與無障礙操作。

所有 `--kind` 可加 `--summary "結論"`，以純文字設定 takeaway，取代物件內的同名欄位。HTML 或 Markdown 標記會照原文顯示。與標題完全相同時只顯示一次。

## 原生互動

`render.py view.html --app` 從標準輸入讀 HTML 片段。也能指定 `render.py src.html view.html --app`。首次生成保留的 `.fragment.html` 自帶模式標記，修改後直接重繪。`--app --csv data.csv` 可在腳本直接讀 `csvRows`，沿用 `--columns` 限定欄位。資料隨片段保存，重繪時再傳 `--app --csv` 會更新。顯示資料用 textContent。不要與 CSV 快捷圖或 `--kind` 混用。圖表庫按需離線內嵌。

- 自訂片段的腳本引用 `UI` 時自動載入輔助函式，支援別名、解構與中括號存取。`--app` 另帶表單樣式。
- `.row` 是換行的 Flexbox，直屬 `.panel`、label 和 fieldset 自動分欄。`button.primary` 是主按鈕。畫布預設等比縮小。
- `UI.id(id)` 依 ID 取元素。`const refresh=UI.live(draw)` 同步單一滑桿的 `output[for]` 或 `[data-for]`，可用 `data-digits` 指定小數位。首次呼叫 draw()，後續傳入 input 或 reset 的事件目標。用程式改值後可呼叫 refresh()。複合計算結果另放節點，避免自動回填。
- `UI.drag(canvas, move, hit)` 只在命中後拖動，省略 hit 則整張可拖。兩個回呼都收到畫布像素 x、y 和原始指標事件，支援等比縮放與邊框。旋轉或使用世界座標時自行逆向換算。指標放開或取消即停止。

## 免截圖驗收

`--verify` 檢查 `--series` 切換指標、篩選後是否保留手選日期。設計面板在 320 × 568 逐組檢查預覽位置，在 800 和 360 px 各試調並還原最多 24 項。停用項會列出跳過原因。

驗收比對綁定元件的文字、佈局、計算樣式及畫布取樣。每次最多 600 個元素、4 張畫布，取樣長邊最多 256 px。沒有可見差異或還原不符會提示複查。特殊效果與條件切換用 `--test` 補驗。

現有可信完整頁直接執行 `render.py page.html --verify`，可換成 `--test`。這個用法離線讀取現有檔案，保留樣式、資料與操作，不產生片段。要重繪才傳入兩個路徑，如 `render.py page.fragment.html page.html --verify`。觸控按鈕預設留足間距，若自訂定位要核對實際點擊區。圖寬明顯超出內層容器會提示 partial diagram。scroll 可橫滑，clip 要檢查裁切。驗收會提示相鄰按鈕或選單重疊，略過共用邊框。

本機頁面腳本錯誤會附瀏覽器回報的行、列。若有 `fragment:行:列`，先修留存的片段，再用同一路徑重新生成。

`--one-page` 用 Chromium 離線檢查 A4 印表機的兩種預設方向，沿用 CSS 頁面尺寸。只在一個方向合頁時提示該方向，兩者都超頁則驗收失敗。頁數不保證內容完整。

`render.py` 或 `check_page.py` 的 `--test '()=>{…}'` 只執行你為可信頁面寫的測試。不要傳入外部提供的程式碼。提供測試會自動離線驗收，不將測試寫進成品。800 和 360 像素各在獨立頁面執行一次。可用 async 函數，四秒內返回 true 或非空的具名布林物件，每項必須為 true。未宣告測試時不會點擊未知按鈕。

例如 `--test '()=>{const q=s=>document.querySelector(s),x=q("input");x.value=8;x.dispatchEvent(new Event("input",{bubbles:true}));return {total:q("output").value==="16"}}'`。按操作核對預期值，不能只看 DOM 是否改變。原生事件無法驗證指標命中時，用 Playwright 的實際滑鼠或觸控操作。畫布尺寸不代表像素正確。

## PNG

`scripts/render.py view.html --png` 取 800 px 淺色頁的初始畫面，輸出兩倍解析度。驗收通過才覆寫同名 PNG。趨勢圖保留所選指標、日期和讀值，省去切換按鈕。Pi 終端用 `read` 讀取 PNG 一次，保留 PNG 和 HTML 連結。

`scripts/run.py png view.html view.png 2 --page` 输出整页当前可见状态，保留标题、图例和控件。默认宽 928 CSS 像素，可加 `--width 360` 或 `--dark`。长表只含当前分页，滚动框只含可见部分。只导出内联 SVG 时去掉 --page，可用 `--selector '#chart'` 指定。没有 SVG 且未指定选择器时自动改为整页。离线导出不加载外部资产。

## 離線圖表

`--series data.csv --columns 時間 分組 --metric 欄名 顯示名 單位` 可重複加 `--metric`。只嵌入選取欄位，支援 `--where`、`--agg`、`--every`。篩選保留顏色，最高點並列取首筆，摘要比較首尾都有值的系列。要改版面時編輯產生的片段，模板見 `templates/app-starter.html`。

`Viz.line` 的 `positions` 是嚴格遞增的橫座標，預設等距。系列預設實線，可設 `dash:true`。篩選時保留原序號 `i`，設 `color:Viz.tone(i), symbol:i`，圖例用 `Viz.lineMarker(i)`。`mark:[索引,數值,文字]` 沿用匹配的系列色，可用 `markColor` 覆寫。`compare:"first"` 顯示期初差，百分比用百分點。

資料表可用 `--lookup data.csv --filter 分組 來源` 指定可見欄位並交叉篩選。不指定時沿用自動選單。`--where` 先從輸入排除無關列，`--columns` 只保留指定欄位。

`--bar data.csv --columns 組別 流入 --minus 流出 --agg sum --sort desc` 先逐行相減，再依組彙總。兩欄都要有值，不把空白當成 0。

`--line` 與 `--trend` 共用排序和缺測規則。空值斷線。僅在指定週期時加 `--every day`（YYYY-MM-DD）或 `--every month`（YYYY-MM），補齊首尾之間缺少的日期或月份，保留為空白。預設保留原始取樣間距。前者用相同縱軸，可標出極值。後者可聯動讀值、設門檻或基期。`--dot` 保留重複位置，`--label` 讀取標註文字並保留前導零。折線和散點用 `--mark max|min` 同值取第一筆，`last` 取最後有效點，折線依序列再依橫軸。`--bar` 一類一行，依輸入順序或加 `--sort asc|desc`，空缺排最後。`--bar` 加 `--mark min|max` 標示所有並列極值，窄屏會完整顯示類別名。`--box` 每次測量一行。空白不當作零。

特殊標記用 `--kind plot --csv data.csv`，提交含 `marks` 的 Plot 選項。例子內只選非空且可轉數值的資料。

```js
{title:"测量分布", y:{grid:true}, marks:[
  Plot.dot(csvRows.filter(r=>r.读数.trim() && Number.isFinite(+r.读数)),
    {x:"组别", y:r=>+r.读数, tip:true, fill:"var(--viz-series-1)"})
]}
```

多圖可用 `VizCharts.plot({title,marks}, "#host")`。`--kind echarts` 使用 `{title,option}`。`title`、`takeaway`、`note` 均為純文字。原生片段中直接調用 `Plot.`、`d3.`、`echarts.` 或 `VizCharts.mount`，渲染器會選擇相依檔案。解構或動態存取時明確加 `--lib plot`、`--lib echarts` 或 `--lib d3`，可重複。Plot 會一併帶入 D3。每份 HTML 可單獨開啟，無須 npm 或 CDN。原始片段含資料上限 1 MB，內嵌庫另計。

折線的 `--mark rise`、`--mark drop` 比較排序後同一序列的相鄰原值，顯示變化量和終點。空白會斷開。沒出現的日期不會自動補齊，要求逐日比較時先補空列。並列取第一個序列的首筆，沒有相應變化會報錯。自訂日期軸統一時間基準，例如 `type:"utc"` 搭配 `d3.utcDay`。不要用本地午夜對齊 UTC 刻度。

## CSV 分组

- `--where 字段 值` 对原始文本精确匹配，多次使用须全部满足。先筛行再取列，判定列无需包含在 `--columns`。筛选条件会显示在说明里。
- `--long 行 列 值` 适用折线、趋势和热图。同格多条需指定 `--agg sum|mean|min|max|count`。空字符串不参与统计，没有一条有效值则缺测。count 对存在的组统计非空条数，未出现的组仍缺测。
- `--bar 文件 --columns 类别 数值 --agg sum --sort desc` 按类别聚合。也可用 mean、min、max、count。count 统计非空值，空组计 0，其余聚合遇到全空组显示缺测。
- `--rates 文件 --columns 组别 分子 分母 --sort desc` 绘制百分比横条。先合并计数，按未取整比率排序，保留一位小数和原计数，分母为 0 的组排在末尾并显示 —。
- `--rates 文件 --columns 行 列 分子 分母` 只接受非负整数并且分子不超过分母。分子、分母分别汇总后相除，行总计同理。0/0 显示未定义，空组显示缺测。


進階（scene、幾何、圖表參數、批註、VizCharts、Tweak）見 [runtime-api-advanced.md](runtime-api-advanced.md)。

## 主题与常用类

- CSS 变量：`--background`（页面）、`--foreground`、`--card`、`--card-foreground`、`--popover`、`--primary`、`--primary-foreground`、`--secondary`、`--muted`、`--muted-foreground`、`--accent`、`--accent-foreground`、`--destructive`、`--border`、`--border-strong`、`--input`、`--ring`、`--blue`/`--orange`/`--green`/`--red`/`--purple`/`--yellow`、`--viz-series-1`…`6`、`--font-sans`、`--font-mono`、`--radius`。
- 全部用 `light-dark()` / `var(--…)` 定义颜色，不写死亮暗色值，不引 Google Fonts（runtime 已用本机字体栈）。
- 页面右上角自带主题切换按钮：预设跟随系统，点击后切到明亮/黑暗并记在 `localStorage`（`visualize:theme`）。`VizTheme.theme` 读当前主题，`VizTheme.preference` 为 `light`/`dark`/`auto`；`VizTheme.set("light"|"dark"|"auto")`、`VizTheme.toggle()` 控制。切换或系统主题变化时 `document` 派发 `viz-theme-change`（`detail: {theme, preference}`）；自订 ECharts 或缓存过颜色值的画布要监听它重绘，内建 Plot、ECharts 助手、图解与表格已自动处理。
- 类：`.card`、`.widget`、`.viz-grid`、`.viz-stat`、`.viz-stat-value`、`.viz-row`、`.viz-controls`、`.viz-tile`、`.viz-badge`、`.nav.nav-pills` + `.nav-link`、`.progress`/`.progress-bar`、`.table`/`.table-sm`/`.table-responsive`、`.btn`/`.btn-primary`/`.btn-ghost`/`.btn-sm`、`.form-label`/`.form-control`/`.form-select`/`.form-range`/`.form-check`/`.form-switch`、`.text-small`/`.text-muted`/`.text-destructive`/`.tabular-nums`/`.sr-only`、`.cursor-interaction`。
- 工具提示：`data-tooltip="…"`（可选 `data-tooltip-placement`）；图标：`<i data-lucide="search" aria-hidden="true"></i>`，动态新增后调 `window.vizRefreshIcons()`。


## 控件与布局元件

### `<dash-date-range>`

```html
<dash-date-range id="dates" default-range="30d"></dash-date-range>
```
`dates.bounds = { start, end }`（ISO 日期），`dates.value` 返回 `{start,end}` 或 `null`。`default-range` 支持 `7d` / `14d`（默认）/ `30d` / `all`，截止日为 `bounds.end`。手动输入按 Enter 或「应用」提交，加 `live` 后有效日期立即提交。无效时保留原结果，Esc 恢复。提交派发 `change`，新范围见 `detail.value`。代码设值静默。

### `<dash-filters>`

```js
const scope = document.getElementById("scope");
scope.items = [{ id: "region", label: "区域", options: [{ value: "华东", label: "华东" }] }];
scope.value; // { region?: "华东" }，未选 = 不限制
scope.addEventListener("change", e => draw(scope.value));
```
`change` 事件 `detail.value` 为当前选择对象；`scope.value = {}` 重置（静默）。

长页面用 `<dash-filter-bar>` 包住一组 `.viz-controls`，包含日期或分类筛选。滚出视口后显示可展开的摘要。监听外层 `change`，从子控件读值，重置只重绘一次。见[仪表板](dashboards.md)。

### 原位切换

`.viz-compare` 的直接子元素各带一个唯一的 `data-variant` 标题。两页或多页共用同一位置，按最高页留足空间。所有面板保留 DOM，只有当前页能获得焦点。方向键、Home、End 或点击切换。容器的 `data-active-variant` 指定初始页并随切换更新。原有 `.viz-carousel` 适合逐张浏览。

对比布局，两个 SVG 用同一 viewBox，页内标题等高，固定参照物。树图按稳定 ID 找到当前路径，连线从父节点直接连到子节点，避免用兄弟行的边框拼接。对比逻辑，把选择状态存在公共变量中，同一函数绘制各页。表单放在容器外，用 `UI.live` 一次更新所有面板。用 `--test` 选非默认值后切页再返回，核对两页差异和输入。自动验收检查切换、排版与返回，最多检查四组，每组超过八页抽查首、中、末页。业务逻辑单独验证。

### dash-tabs

同一图只变少量参数时，保留画布和参照物。这个 `--app` 片段只移动右侧圆点。

```html
<dash-tabs id="mode" aria-label="间距"></dash-tabs>
<svg viewBox="0 0 240 60" role="img" aria-label="两点的间距">
  <circle cx="40" cy="30" r="10" fill="currentColor"/>
  <circle id="dot" cy="30" r="10" fill="var(--primary)"/>
</svg>
<script>
const mode=UI.id("mode")
mode.items=[{value:80,label:"紧凑"},{value:160,label:"宽松"}]
const redraw=UI.live(()=>UI.id("dot").setAttribute("cx",mode.value))
mode.addEventListener("change",redraw)
</script>
```

用户切换派发 `change`（`detail.value`）。支持方向键、Home、End 和 `variant="underline"`。程序设置 `mode.value` 后自行调用 `redraw()`。

### `<dash-layout>` / `<dash-block>`

```html
<dash-layout>
  <dash-block id="kpi" heading="核心指标" span="3">…</dash-block>
  <dash-block id="trend" heading="每日趋势" span="8">…</dash-block>
</dash-layout>
```
12 列网格，`span` 为占列数（默认 12）；窄屏自动折行。带 `heading` 时自动生成标题；`variant="prose"` 做文字块。块内可控高度图表用 `<div style="height:300px">`。

### `<dash-metric>`

```js
document.getElementById("orders").config = {
  label: "总营收", value: 787983.14, unit: "元", maxDecimals: 2,
  delta: 0.189, deltaLabel: "较前 30 天", betterWhen: "up", // 或 "down" / "none"
  trendValues: [31, 36, 42], trendLabel: "近 4 周",
};
```
数字 `delta` 按比例显示，`1.25` 显示为 `+125.0%`。`deltaFormat: "number"` 保留原数值。正负号表示方向，`betterWhen` 决定颜色。也可传字符串（如 `"−1.2 pp"`）。趋势线在 `null` 处断开。

### `<dash-table>`

```js
document.getElementById("records").config = {
  columns: [
    { field: "date", label: "日期" },
    { field: "orders", label: "订单", decimals: 0 },
    { field: "revenue", label: "营收(元)", decimals: 2 },
  ],
  rows, rowKey: "id", pageSize: 10,
};
```
- 默认每页 10 行（`pageSize: 0` 关闭分页），带总数/页码/上一页下一页；列头可点击排序，数字列默认右对齐（`align: "end" | "center"`，`nowrap`）。
- `format(value, row)` 自定义单元格显示；缺值用 `emptyText`（默认 `—`）。
- 设置 `rowKey` 后点击行派发 `row-select`（`detail: { row, key }`），选中行带 `aria-selected="true"`。
- `rowDetail(row)` 返回文本或 DOM 节点，在选中行下方展开。再点或 Esc 收起，排序、翻页、换数据时自动收起。


## 验证命令

```bash
"<skill-dir>/.venv/bin/python" "<skill-dir>/scripts/render.py" fragment.html dashboard.html --verify   # 合成并检查
"<skill-dir>/.venv/bin/python" "<skill-dir>/scripts/render.py" fragment.html --check          # 离线结构/JS 检查
"<skill-dir>/.venv/bin/python" "<skill-dir>/scripts/run.py" check dashboard.html              # 浏览器检查（console/360px/明暗）
```

只有精修或定位版面錯誤時才在 render.py 加 `--shots 目錄`，會儲存桌機、手機與暗色畫面。READY 代表頁面和支援的操作通過內建檢查，資料與公式仍需自行核對。
