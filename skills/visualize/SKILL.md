---
name: visualize
description: "用于数据图表、流程/结构图解、看板等说明性可视化；用户要求可视化或需快速讲清问题时使用。按需支持交互探索和比较。"
license: MIT
---

# visualize

- 只用于说明性可视化：数据图表、流程/结构图解、看板、界面示意。自由插画、漫画、像素画直接用 HTML/SVG 手写，不用本 skill。
- 用户明确要求可视化时，确保图文一致、层次清楚、操作顺畅。仅在用户要求精修时额外打磨。
- 用户未要求可视化时，一句话或小表能说清就直接答。附图明显有助理解时，数据备齐后用现成样式争取 20 秒内完成。预计额外用时超过 3 分钟就省略。

沿用用户语言，复用内置样式、控件和导航。默认一张主图、一句结论，只保留必要操作。页面右上角自带亮暗主题切换并记住选择，以及批註工具（点选元素或框选区域、汇出/汇入 JSON）。交付格式以用户要求为准。默认保留 HTML 并附链接。

- **静态图** 也用 HTML 绘制。用 `--png` 代替 `--verify`，在对话中附上 PNG。Pi 终端用 `read` 读取生成的 PNG 一次，并附图片链接。能否直接显示取决于客户端。
- **交互图** 需要切换、筛选、悬停查值或演示过程时，以可操作的 HTML 为主。初始画面能独立说明重点时，可加 `--png` 附预览并注明是初始状态。
- 新建页面一律写片段并用 `render.py` 渲染；不要手写完整 HTML、自写构建脚本或自行 base64 内嵌媒体。已有完整 HTML 的 `--verify`／`--test` 只用于验收。

改稿用副本，保留样式和操作。将 `<skill-dir>` 换成本文件所在目录，按需选一条命令生成并验收。

## 切页与图解

**同图调参** 用 `scene`。控件自动生成，切换时保留其他参数。图形、标尺和标注共用坐标系。

```bash
S="<skill-dir>"
"$S/.venv/bin/python" "$S/scripts/render.py" view.html --kind scene --verify <<'FIG'
{controls:{mode:["间距",["原值","加倍"],0],n:["原值",40,80,50,10," cm"]},
 draw({mode,n},ui){
   const d=ui.paper(200,74), gap=mode?2*n:n
   d.circle(20,20,7)
   d.circle(20+gap,20,7,Viz.tone(0))
   d.dim(20,54,20+gap,54,gap+" cm")
 }}
FIG
```

**切页对比** 用 `--app`。`.viz-compare` 内置页签，支持键盘和触控。各页共用同一显示区域。`--verify` 检查切换和返回。

```bash
S="<skill-dir>"
"$S/.venv/bin/python" "$S/scripts/render.py" view.html --app --verify <<'HTML'
<label>数量 <span data-for="n"></span><input id="n" type="range" min="1" max="8" value="2"></label>
<div class="viz-compare" aria-label="方案">
  <section data-variant="原价">合计 <output id="a"></output> 元</section>
  <section data-variant="折后">合计 <output id="b"></output> 元</section>
</div>
<script>
UI.live(()=>{
  const n=UI.id("n").valueAsNumber
  UI.id("a").textContent=5*n
  UI.id("b").textContent=4*n
})
</script>
HTML
```

- 共用控件放在 `.viz-compare` 外。跨页选择用同一组稳定的 ID 记录，改选时同步更新各页内容，保留各页容器。同类图统一尺度和参照点，突出差异。
- 已有画布用 [dash-tabs](references/runtime-api.md#dash-tabs) 切换参数。手机优先显示全图，确需横滑时给出提示。
- 其他交互也用 `--app` 传 HTML 片段。`.row` 分栏并自动换行，`.panel` 分区。`--app` 和 `--kind` 均可加 `--csv data.csv`，从 `csvRows` 按列名读取字符串。图形和读数共用计算结果。

## 内置图解

`--kind` 从标准输入读取一个 JS 对象。流程、依赖或回路用 `graph`。点击节点查看连线方向。设 `selected:null` 可从全图开始并随时返回。加 `directions:["上游","下游"]` 分列直接相邻的节点，空组显示“无”。静态关系图设 `static:true`。

```bash
S="<skill-dir>"
"$S/.venv/bin/python" "$S/scripts/render.py" view.html --kind graph --verify <<'FIG'
{title:"供水",links:[["水池","滤芯","进水"],["滤芯","水龙头","出水"]],selected:null}
FIG
```

高亮路径时，节点和连线共用一份路径数据。选较远的分支，核对沿途连线是否完整。

其他类型见[配方](references/recipes.md)。分组统计 pivot、流向 flow、堆叠 stacked、增减 bridge、排期 gantt、时序 sequence、请求回放 requests、集合 sets、坐标与运动 scene。统计图层用 `plot`，图表联动用 `echarts`，按需离线嵌入。

## 数据与查询

传入原始 CSV，按表头选列。预处理用代码，不手抄、心算或重录。下例同时输出 HTML 和 PNG。不附 PNG 时把 `--png` 换成 `--verify`。

```bash
S="<skill-dir>"
"$S/.venv/bin/python" "$S/scripts/render.py" view.html --bar data.csv --columns 区域 用量 --sort desc --mark max --unit 吨 --title 本月用量 --png
```

| 需求 | 替换上例中 `view.html` 和 `--png` 之间的参数 |
|---|---|
| 共用纵轴的趋势图 | `--line data.csv --columns 日期 甲 乙`。按时间排序，空值断线。明确逐日或逐月采样时加 `--every day` 或 `--every month`，缺测处留空 |
| 分类比较 | `--bar data.csv --columns 组 值`。分组求和加 `--agg sum`。汇总前逐行扣减另一列加 `--minus 扣除列` |
| 分子、分母分别求和后相除 | `--rates data.csv --columns 组 分子 分母`。交叉表在“组”后插入列字段名 |
| 搜索、组合筛选、排序和分页 | `--lookup data.csv --filter 字段甲 字段乙`。默认保留全部列 |
| 散点图或箱线图 | `--dot data.csv --columns X Y --by 组 --label 编号 --mark max` 或 `--box data.csv --columns 组 读数` |
| 多量纲趋势联动或热图 | `--trend data.csv` 首列为横轴，比较相对趋势可加 `--index`。`--matrix data.csv` 首列为行标签 |

- 小表可将文件路径换成 `-`，从标准输入读取 CSV。按需加 `--where 字段 值`、`--summary "纯文本结论"` 或 `--source 出处`。用 `--columns` 限定要嵌入的列。
- 折线、条形、散点图用 `--mark max` 或 `--mark min` 标极值。折线和散点支持 `last` 标最后一个有效点。折线还支持 `rise`、`drop` 标相邻读数的最大增减量。
- `--line`、`--trend`、`--matrix` 读长表时用 `--long 行 分组 值` 代替 `--columns` 及列名。行与分组重复时指定 `--agg sum|mean|min|max|count`。

## 验收与交付

检查已有的可信 HTML 整页，直接运行 `"$S/.venv/bin/python" "$S/scripts/render.py" view.html --verify`，无需重写。`--verify` 用 Playwright 检查布局、脚本报错和已有的内置交互，不添加交互。自定义交互用 `--test` 代替 `--verify`，验证关键状态和边界。测试函数返回 `true` 或各项均为 `true` 的非空对象，如 `--test '()=>UI.id("b").textContent==="8"'`。仅在要求单页打印时加 `--one-page`。

测试边界时，检查相应控件是否禁用，不要等待点击已禁用的控件。`READY` 仅表示已测项通过。核对数据、单位和结论后交付，不重复开浏览器或重做样式。仅在用户要求或需核对像素时另截调试图。若有对应的 `.fragment.html`，改稿时编辑它再重新渲染。

新建文件未指定位置时，用小写英文文件名并加 `--auto-dir`。未附带 `.venv` 时，改用现有 uv 环境的 Python。图片、动图或视频放片段同目录，用相对路径引用（如 `assets/a.webp`）；渲染时自动内嵌，合计不超过 32 MB。PNG、拖动、绘图和编辑细节见[接口](references/runtime-api.md)。
