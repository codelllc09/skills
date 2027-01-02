---
name: visualize
description: "用于数据图表、流程/结构图解、看板和交互式 UI 原型，含 CSV 趋势、指标切换、筛选、设计方案比较与调参。"
license: MIT
---

# visualize

- 自由插画、漫画、像素画直接手写 HTML/SVG。用户未要求可视化时，一句话或小表能说清就直接答。附图有明显帮助时，数据备齐后用现成样式争取 20 秒内完成，预计超过 3 分钟则省略。
- 沿用用户语言。默认一张主图、一句结论和必要操作。页面自带亮暗切换与批注。仅在要求精修时额外打磨。改稿用副本，保留样式和操作。
- 新建页面用 `render.py`。CSV 快捷命令先生成可编辑的 `.fragment.html`，自动执行与 `--check` 相同的静态检查，再输出内嵌数据、样式和脚本的独立 HTML。只要求静态检查时到此即可。自定义页面传片段，不手写整页。
- 下文 `S` 是本文件所在目录。没有 `.venv` 时用现有 uv 环境的 Python。未指定位置时用小写英文文件名加 `--auto-dir`。

## 按任务选控件

- **设计与精修** 做 UI 原型、探索排版或打磨图表外观时，先看[设计控件](references/mockups.md)。即使用户没提调参，也默认为每款新设计（含单款）用 `Tweak` 绑定少量效果直观的属性。面板默认收起。对照原稿、忠实复刻或只交付定稿时跳过。
- **分析、演示与试算** 把筛选、指标或假设参数放在结果旁，普通报告不加设计面板。两种需求并存时，内容操作留在页面，外观调整放进面板。

## CSV 趋势与比较

**长表多系列折线** 用 `--series`。按表头填横轴、分组列和各指标的「字段 显示名 单位」，无单位填 `''`。支持 1–6 组、动态结论、悬停读值和明细表。默认定位峰值。切换指标或筛选系列时重算峰值，保留手选日期。

```bash
S="<skill-dir>"
"$S/.venv/bin/python" "$S/scripts/render.py" report.html --series data.csv --columns month region \
  --metric sales 营收 元 --metric orders 订单 笔 --title "各区销售趋势" --lang zh-CN
```

这一条命令生成 `report.fragment.html` 和离线 `report.html`，打印静态检查结果与各指标峰值。结论随筛选重算首尾变化和最大增幅，`--summary` 仅用于固定结论。繁中用 `--lang zh-TW`，英文用 `--lang en`。

传原始 CSV，按列名取数。预处理用代码，不手抄。其他需求替换 `report.html` 后的参数。

| 需求 | 参数 |
|---|---|
| 宽表折线，共用纵轴 | `--line data.csv --columns 日期 甲 乙 --mark max` |
| 分类比较 | `--bar data.csv --columns 区域 用量 --sort desc --unit 吨`。分组求和加 `--agg sum`，汇总前逐行扣减加 `--minus 扣除列` |
| 分子、分母分别求和后相除 | `--rates data.csv --columns 组 分子 分母`。交叉表在“组”后插入列字段名 |
| 搜索、筛选、排序和分页 | `--lookup data.csv --filter 字段甲 字段乙`。默认保留全部列 |
| 散点或箱线 | `--dot data.csv --columns X Y --by 组 --label 编号 --mark max` 或 `--box data.csv --columns 组 读数` |
| 多量纲联动或热图 | `--trend data.csv` 首列为横轴，比较相对趋势加 `--index`。`--matrix data.csv` 首列为行标签 |

- `--line`、`--trend`、`--matrix` 读单指标长表用 `--long 行 分组 值` 代替 `--columns`。`--long` 和 `--series` 遇到重复组合时指定 `--agg sum|mean|min|max|count`。
- 空值断线。明确按日或月采样时加 `--every day|month` 补缺口。折线、条形、散点用 `--mark max|min`，折线和散点另有 `last`，折线还有 `rise|drop` 标相邻最大增减。
- 小表可用 `-` 从标准输入读取。按需加 `--where 字段 值` 或 `--source 出处`。详见[接口](references/runtime-api.md)。

## 图解与交互

**多款设计** 用 `.viz-carousel`，有原稿时留作对照。各款独立保留调整，支持重设与修改草稿。

**同图演示与试算** 用 `scene`。滑杆可拖动、逐格加减或点读值输入。更新时保留焦点和其他参数。

```bash
"$S/.venv/bin/python" "$S/scripts/render.py" view.html --kind scene --verify <<'FIG'
{controls:{mode:["间距",["原值","加倍"],0],n:["基础间距",40,80,50,10," cm"]},
 draw({mode,n},ui){
   const d=ui.paper(200,74), gap=mode?2*n:n
   d.circle(20,20,7)
   d.circle(20+gap,20,7,Viz.tone(0))
   d.dim(20,54,20+gap,54,gap+" cm")
 }}
FIG
```

**流程、依赖与回路** 用 `--kind graph`，同上从标准输入传 `{title:"供水",links:[["水池","滤芯","进水"],["滤芯","水龙头","出水"]],selected:null}`。加 `directions:["上游","下游"]` 列出相邻节点。静态图设 `static:true`。高亮与连线共用路径数据。

**切页对比** 用 `--app`。共用控件放在 `.viz-compare` 外。各页统一尺度、共用稳定 ID，保留容器。`--verify` 检查切换和返回。

```bash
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

- 自定义片段用 `render.py src.fragment.html out.html --app`。`.row` 自动换行，`.panel` 分区。图片和影音用片段目录下的相对路径，自动内嵌，合计 ≤32 MB。`--app` 和 `--kind` 均可加 `--csv data.csv`，从 `csvRows` 按列名读字符串。
- 其他图解见[配方](references/recipes.md)，几何与 scene 见[进阶](references/runtime-api-advanced.md)。源码入口为 `assets/figures.js`（Viz）、`assets/runtime.js`（控件）、`assets/charts.js`（Plot+D3 约 0.5 MB，ECharts 约 1.1 MB）。

## 验收与交付

- 交互图默认附 HTML 链接。渲染时加 `--verify` 检查布局、脚本和内置交互。已有可信整页用 `render.py out.html --verify`。单独检查来源片段用 `render.py src.fragment.html --check`，不产出文件。
- 自定义交互用 `--test '()=>UI.id("b").textContent==="8"'` 代替 `--verify`。返回 true 或各项均为 true 的非空对象。边界检查禁用状态。仅要求单页打印时加 `--one-page`。
- 静态图用 `--png` 代替 `--verify`，覆写同名预览。Pi 终端用 `read` 读取 PNG 一次并附图片链接。其他截图仅用于像素核对。`READY` 只代表已测项通过，核对数据、单位和结论后交付。
