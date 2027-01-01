# 儀表板

`make_explorer.py` 預設輸出片段，加 `--standalone` 直接輸出單頁及同名片段，`--verify` 再驗收單頁。

一般 CSV 優先使用離線探索頁。用 `--label` 提供沒有「總」字的顯示名。沒有單位就省略 --unit。多欄篩選相交；預設包含全部日期。日期需為 ISO，需合計的欄位使用數字或留空。按天補齊日期，缺測斷線。僅嵌入選用的日期、篩選及數值欄位。匯出前核對選用欄位可供分享。

```bash
python3 "$S/scripts/make_explorer.py" source.csv view.fragment.html --date day --filter group --sum units cost --trend units --count units --label group=分組 day=日期 units=件數 cost=成本 --unit cost=元 --lang zh-Hant
python3 "$S/scripts/render.py" view.fragment.html view.html --verify
```

`--count` 為非空數值筆數。空白不當零。分母為 0 時顯示不可計算，金額結算須先用原資料精度核對。--lang 可用 zh-Hant、zh-CN 或 en。

只有需要完整銷售分析且表頭含 date、region、channel、orders、revenue、refunds 時，才用 `make_dashboard.py orders.csv view.fragment.html`。該範本有前期比較、渠道分析和退款瀑布，預設簡體、CNY，拒絕空白數值。用 render.py 合成時自動內嵌 ECharts。其他語言、幣種或簡單需求用 make_explorer。

銷售儀表板的迷你趨勢線顯示所選期間最後 30 天，缺日斷線。PNG 保留日期、篩選條件、圖例及當頁明細，窄螢幕分行顯示七欄。
探索頁用 `<dash-table wrap>`，欄寬超出容器才分行。

## 布局部件

- `<dash-layout>`：12 列网格（窄屏 6 列）。
- `<dash-block id="sales" heading="月度销售" span="6">`：块容器，`span` 为该块占的 12 列比例（默认 12）；`variant="prose"` 做文字块；带头部的块把操作放 `slot="header-actions"` 内容里，由你自己放进块头。
- `<dash-metric id="orders">`：KPI 数值、涨跌幅和趋势线。设置 `.config = { label, value, unit, delta, deltaLabel, betterWhen, trendValues }`；缺失周期用 `null`；每个对比从同一过滤后历史计算。
- `<dash-table id="records">` 可排序分页，默认每页 10 行。`.config = { columns, rows, rowKey, pageSize, rowDetail }`。用 `rowDetail(row)` 返回文本或 DOM 节点，详情紧接所选行，翻页自动收起。跨图联动监听 `row-select`。

```html
<dash-layout id="grid">
  <dash-block span="12" heading="">
    <dash-filter-bar id="filters">
      <div class="viz-controls">
        <dash-date-range id="dates" default-range="30d" live></dash-date-range>
        <dash-filters id="scope"></dash-filters>
      </div>
    </dash-filter-bar>
  </dash-block>
  <dash-block id="kpi" span="4" heading="周订单">
    <dash-metric id="orders"></dash-metric>
  </dash-block>
  <dash-block id="trend" span="8" heading="趋势">
    <div id="chart" style="height:280px" role="img" aria-label="周订单趋势"></div>
  </dash-block>
  <dash-block id="detail" span="12" heading="记录"><dash-table id="records"></dash-table></dash-block>
</dash-layout>
<script type="module">
  // 1. 读 dates.value / scope.value 过滤原始行
  // 2. 更新 #orders.config、图表 setOption、#records.config
  // 3. 监听 #filters 的 change（含重置）与 #records 的 row-select
</script>
```

图表用 `await VizCharts.mount(el, option)`（自动处理 ECharts 加载、主题 token、响应式与明暗重绘）；不要在 dashboard 里再手抄 token 解析代码。每天/每期一行明细时，KPI 与图表必须从同一份过滤后行集计算，验证总值与分项之和一致。

- 筛选器放在顶部一个块内的 `.viz-controls`；图表宿主用独立空 `<div id>`，`setOption`/`replaceChildren` 前不要让控件或图例挂在会被清空的容器里。
- 保持块 `id` 稳定；改布局只改 `span`/顺序；`row` 属性可加但当前按 DOM 顺序排。
- 指标卡只用能解释当前行为的指标（≤3 个）；用 `trendValues` 给微小趋势，不编造状态卡或次级事实网格填充空白；缺失周期保持 `null`。
- 表格数字列 `number?` 自动右对齐；`rowKey` 用于选择与详情；表格可作为图的精确值附表，但不要重复图里已清楚的每个数字。
- 联动：日期/筛选变更时重算图、指标、表格；表格行选中时高亮图上对应项或更新详情块；筛选后检查各块口径一致（同一天/同一分组）。
- 状态：筛选、选中、排序、块显示选择可用 `window.visualizeState` 保存（≤16 KiB）；恢复时先校验数据里还存在这些选项。
- 已有 Codex 风格的 Dashboard import/`dashboard.js` 代码不能在本页运行；把布局与图表用上面的部件 + ECharts 重写。
- 窄屏：`span≤3` 的块折成两列（KPI 2×2），其余堆叠整宽；控件换行；图表高度不变、标签省略次要项；表格用 `overflow-x: auto` 或减少列。
- 交付前跑 `python3 "<skill-dir>/scripts/run.py" check dashboard.html`。
