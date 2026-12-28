---
name: visualize
description: "用户要图，或能快速做出明显有助理解的图表或交互页时，主动使用。"
license: MIT
---

# visualize

普通问答先给结论。小表够用、证据不足或用户只要文字时直接回答。顺手附图以数据齐后 20 秒为目标，预计超过 3 分钟就省略。

**先交可用首版。** 本页就是完整的快速调用说明。S 换成本文件所在目录，view.html 换成目标文件。

1. 有数据文件先读需要的列。核实分母、单位和缺测。推算结果沿用原指标，不能换成没有依据的量。
2. 数据齐或题面自足时，下一次工具调用直接运行下面的一条命令。**首版之前不查环境、帮助、源码或样式。** 套用预设。普通图无需自建 HTML 或 CSS。
3. `--verify` 会检查桌面、窄屏、暗色和交互。看到 READY 且读数符合题意就结束。仅失败时查对应接口修正。给 `[文件名](file:///绝对路径)` 和一句结论。

## 数据直接出图

```bash
S="<skill-dir>"
"$S/.venv/bin/python" "$S/scripts/render.py" view.html --trend data.csv --lang zh-CN --verify
```

将 `--trend data.csv` 换成所需选项。解释、建议和假设可以直接加 `--summary "结论与依据"`，不必另写页面。可加 `--title 标题 --source 来源`。

- 趋势 `--trend data.csv` 首列为日期、时刻或位置。其余各列数值。相对变化加 `--index`，首期须为正，可查原值。
- 超限点与最长连续段 `--trend data.csv --above 上限 --gap 最大间隔`，低于用 --below。严格比较，空值或超间隔即断开。时刻按分钟，日期按天。
- 比率 `--rates data.csv --columns 行 列 分子 分母`，非负整数按组求和后相除，自动给分数、比例、条形与行合计。
- 两列实测散点 `--points data.csv`，热图 `--matrix data.csv`，可搜索筛选排序的资料表 `--lookup data.csv`。

可加 `--where 字段 值` 等值筛选或 `--columns 列名1 列名2` 选列。趋势、热图支持 `--unit 单位` 和 `--long 横轴或行 分组或列 数值`，同格多行指定 `--agg sum` 或 mean、min、max、count。无文件用 `-` 代替 data.csv，命令末加 `<<'CSV'`，下方写有表头的 CSV，最后一行写 CSV。

## 交互与原理图

直接用下方命令，首版只写控件、几何和读数。滑杆、正反播放、暂停、复位、布局和配色已配好。轨迹、动点、讲解数字共用同一计算，切换参数时同步更新。

```bash
S="<skill-dir>"
"$S/.venv/bin/python" "$S/scripts/render.py" - view.html --kind scene --lang zh-CN --verify <<'FIG'
{title:"轨迹",controls:{t:["时间",0,100,50,1,"s"]},
 play:{key:"t",reverse:true,interval:60},reset:true,
 draw({t},ui){
   const d=ui.paper(400,220)
   const pos=u=>[20+3.6*u,180-.06*u*(100-u)]
   d.trace(pos,0,t,{stroke:Viz.tone(0),width:3})
   d.circle(...pos(t),7,Viz.tone(1))
   ui.stats([["时间",t+"s"],["高度",(180-pos(t)[1]).toFixed(2)]])
   ui.actions([["起点",{t:0}],["中点",{t:50}]])
 }}
FIG
```

- 机构先验尺寸、接触和避让。在 draw 里写 `ui.check({"直径不超过间距":2*r<=gap})` 这类布尔条件，自检会抽查中间帧和指定停点。
- 静态只留 title 和 draw。controls 用 `[名,最小,最大,初值,步长,单位]` 或 `[名,选项数组,初始下标]`。interval 为每步毫秒。加 `initial:{n:0},undo:true` 可复原动作。
- 左上为原点，向右、向下为正。度数从右顺时针计。画布接口 `d.line(x,y,X,Y,样式)`、`d.arrow`、`d.rect(x,y,w,h,样式)`、`d.circle(x,y,r,样式)`、`d.text(x,y,文字,样式)`、`d.polygon(坐标对数组,样式)`。样式可省，如 `{stroke:Viz.tone(0),fill:"var(--muted)",width:2}`。
- 局部旋转 `d.turn(x,y,角度,g=>{…})`，圆弧 `d.arc(x,y,r,起角,终角,样式)`，镂空 `d.cut(画主体,画孔)`，极坐标 `d.polar(x,y,r,角度)`。双杆 joint、滑轨 slide 见[平面约束](references/runtime-api.md#平面约束)。`d.sweep(A,r,B,t)` 给出绕 A 旋转的点 p、从 B 看的偏角 offset、相切极限 limit 和近弧判定 near，A、B 用坐标对。
- 文字 `ui.note("注")`，表格 `ui.table(列名,二维数组,{sort:true,search:true})`，曲线 `ui.plot({x:[0,10],series:[{name:"面积",fn:x=>x*x}],focus:t})`。加 `--csv data.csv` 用 csvRows 读取字符串字段。

## 其他图形

将 scene 换成所需名称。流程 graph 用 `{title,static:true,links:[[来源,目标,条件],…]}`，排行 bars 用 `{title,rows:[[名称,值,单位],…],order:"desc"}`。专用图形可直接查[配方](references/recipes.md)。状态和组合见[接口](references/runtime-api.md)。

语言可选 zh-CN、zh-Hant、en。未指定位置用小写英文文件名并加 `--auto-dir`。无随附 .venv 时用现有 uv 环境。只交付所需格式。指定 PNG 时用 `"$S/.venv/bin/python" "$S/scripts/run.py" png view.html view.png 2 --page`，只要单个 SVG 时去掉 --page。仅用户要求预览时打开。
