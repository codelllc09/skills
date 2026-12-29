---
name: visualize
description: "用户要图，或能快速做出明显有助理解的图表或交互页时，主动使用。"
license: MIT
---

# visualize

普通问答先给结论。小表够用、证据不足或只要文字就直接答。顺手附图以数据齐后 20 秒为目标，预计超过 3 分钟就省略。沿用用户语言。默认墨蓝与明暗主题，要求精修时再定制。

**先选能完整表达的最短路径。** S 是本文件所在目录。改稿只改副本相关处，同时验证新效果和原操作。新稿先用 CSV 或 `--kind`。能表达就沿用默认样式，只有缺少关键行为才写 `--app`。主图靠前，结论只说一次。

## 数据图与查询表

**计算复杂也可以一张图说清。** 先按题意计算，若结果是类别和数值、序列或明细，直接把结果交给 CSV 命令。无需另写 HTML、加面板或做未要求的交互。

```bash
S="<skill-dir>"
"$S/.venv/bin/python" "$S/scripts/render.py" view.html --bar - --sort desc --mark max --title 本月用量 --unit 吨 --summary "北区用量最高。" --lang zh-CN --verify <<'CSV'
区域,用量
东区,18
北区,26
西区,13
CSV
```

有文件就直接读，勿抄行。路径代替 `-`，默认保留所有列。`--summary` 只写纯文本。按需加 `--where 字段 值`、`--source 简短出处`。只嵌入必要字段。

| 目的 | 选项 |
|---|---|
| 排名、比较 | `--bar data.csv --columns 组 数值 --sort asc`，重复组才加 `--agg sum` |
| 同轴趋势，日期和时间自动排序 | `--line data.csv --columns 日期 甲 乙` |
| 合计分子分母再相除 | `--rates data.csv --columns 组 分子 分母`，交叉表在组后加列名 |
| 散点、分布 | `--dot data.csv --columns X Y --by 组 --mark max --label 编号` 或 `--box data.csv --columns 组 读数` |
| 不同量纲联动、热图 | `--trend data.csv` 或 `--matrix data.csv`，首列为轴。相对趋势加 `--index` |
| 查资料、找示例 | `--lookup data.csv --filter 字段甲 字段乙`，跨列搜索、筛选叠加、完整明细、排序分页 |

- `--mark max|min` 标柱、线或点。线和点也可用 last。折线 rise、drop 标最大相邻增减，空值断开，逐日比较先补齐缺日空行。
- line、matrix、trend 长表用 `--long 行 分组 值` 代替 columns。重复格明确 `--agg sum|mean|min|max|count`。

## 特殊图与交互

`--kind` 读一个 JS 对象，可加 `--summary "结论"`。它和 `--app` 都能用 `--csv data.csv` 直接读入 `csvRows`，按列名访问，数值需转换。

- 流程、依赖、回路用 `--kind graph` 和 `{links:[["来源","去向","标注"]],selected:null}`。点节点区分进出，可回全图。静态改用 `static:true`。
- 先按目的在[配方](references/recipes.md)里搜一行。不通读或查源码。分组明细 pivot、方案 compare、流量 flow、占比 share、堆叠 stacked、增减 bridge、直方图 histogram、日历 calendar、排期 gantt、时序 sequence、异步回放 requests、集合与多选 sets。

```bash
S="<skill-dir>"
"$S/.venv/bin/python" "$S/scripts/render.py" - view.html --kind scene --verify <<'FIG'
{title:"位置",controls:{t:["时间",0,10,3,1,"s"]},reset:true,
 draw({t},ui){
   const x=2*t, d=ui.paper(320,76)
   d.line(20,36,300,36)
   d.circle(20+x*14,36,6,Viz.tone(0))
   ui.stats([["位移",x+" m"]])
   ui.check({"位移范围":x>=0 && x<=20})
 }}
FIG
```

- 图形、数字、说明共用一次计算，写清倍率与单位。播放加 `play:{key:"t",reverse:true}`，按钮用 `initial` 和 `ui.actions`。见[接口](references/runtime-api.md)。
- 统计图层用 `--kind plot` 与 `{title,marks:[...]}`，布局、投影用 d3，日期轴核对时区。多轴、联动用 `--kind echarts` 与 `{title,option}`。按需离线嵌入。

## 自定义交互

需要自定义控件或布局时，用 `--app` 把原生 HTML 片段打包为离线单页。按钮、表单、画布缩放和明暗色已预设。`.row` 换行，`.panel` 分区。直接写所需控件与逻辑，CSS 只补指定差异。

```bash
S="<skill-dir>"
"$S/.venv/bin/python" "$S/scripts/render.py" view.html --app --test '()=>{const x=UI.id("n");x.value=6;x.dispatchEvent(new Event("input",{bubbles:true}));return UI.id("total").textContent==="18"}' <<'HTML'
<div class="row panel">
 <label for="n">数量 <span data-for="n"></span><input id="n" type="range" min="1" max="8" value="2"></label>
 <strong>合计 <span id="total"></span> 元</strong>
</div>
<script>UI.live(()=>UI.id("total").textContent=3*UI.id("n").valueAsNumber)</script>
HTML
```

`UI.live(draw)` 初始、输入、表单重置时同步滑杆读数并调用 draw。读数可用 `data-digits="2"` 固定小数位。画布用 `UI.drag(canvas, (x,y)=>{...}, (x,y)=>是否命中)`，鼠标和触摸均返回画布像素坐标。

## 验收后交付

`--verify` 用 Playwright 检查桌面、窄屏、暗色的布局、标注和内建操作。自定义操作用 `--test` 代替 `--verify`，返回 true 或具名布尔值对象。要求单页打印才加 `--one-page`，窄屏规则限 `@media screen`。已有可信页面用 `"$S/.venv/bin/python" "$S/scripts/check_page.py" view.html --offline`，也可加 `--test`。

核对行数、读数、单位和结论。对关键交互测一次操作和一个易错边界，如跨过初始范围或重置。已有检查覆盖的操作不重复测。收到 READY 且符合题意就交付当前链接和一句结论。只修具体错误，有留存片段就局部改。仅用户要求或像素细节无法通过数据与布局判断时截图。

`--lang` 可选 zh-CN、zh-Hant、en。未指定位置用小写英文文件名加 `--auto-dir`。无随附 .venv 时用现有 uv 环境。指定 PNG 用 `"$S/.venv/bin/python" "$S/scripts/run.py" png view.html view.png 2 --page`，只导单个 SVG 去掉 --page。按要求交付和打开。
