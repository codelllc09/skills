# Runtime API 速查

預設使用深色文字、單一墨藍主色和中性背景。第 2 色用於對比或選取，明暗模式自動切換。自訂品牌色時一併覆寫亮暗值，保留標籤和線型。

`render.py` 會把內建樣式與執行程式內嵌進頁面。一般需求直接採用預設，只有具體錯誤才查相關實作。使用者要求精修或提供視覺規範時可自訂樣式，保留主題切換與無障礙操作。

所有 `--kind` 可加 `--summary "結論"`，以純文字設定 takeaway，取代物件內的同名欄位。HTML 或 Markdown 標記會照原文顯示。與標題完全相同時只顯示一次。

## 原生互動

`render.py view.html --app` 從標準輸入讀 HTML 片段。也能指定 `render.py src.html view.html --app`。首次生成保留的 `.fragment.html` 自帶模式標記，修改後直接重繪。`--app --csv data.csv` 可在腳本直接讀 `csvRows`，沿用 `--columns` 限定欄位。資料隨片段保存，重繪時再傳 `--app --csv` 會更新。顯示資料用 textContent。不要與 CSV 快捷圖或 `--kind` 混用。圖表庫按需離線內嵌。

- `.row` 是換行的 Flexbox，直屬 `.panel`、label 和 fieldset 自動分欄。`button.primary` 是主按鈕。畫布預設等比縮小。
- `UI.id(id)` 依 ID 取元素。`const refresh=UI.live(draw)` 同步單一滑桿的 `output[for]` 或 `[data-for]`，可用 `data-digits` 指定小數位。首次呼叫 draw()，後續傳入 input 或 reset 的事件目標。用程式改值後可呼叫 refresh()。複合計算結果另放節點，避免自動回填。
- `UI.drag(canvas, move, hit)` 只在命中後拖動，省略 hit 則整張可拖。兩個回呼都收到畫布像素 x、y 和原始指標事件，支援等比縮放與邊框。旋轉或使用世界座標時自行逆向換算。指標放開或取消即停止。

## 免截圖驗收

現有可信完整頁直接執行 `render.py page.html --verify`，可換成 `--test`。這個用法離線讀取現有檔案，保留樣式、資料與操作，不產生片段。要重繪才傳入兩個路徑，如 `render.py page.fragment.html page.html --verify`。觸控按鈕預設留足間距，若自訂定位要核對實際點擊區。圖寬明顯超出內層容器會提示 partial diagram。scroll 可橫滑，clip 要檢查裁切。驗收會提示相鄰按鈕或選單重疊，略過共用邊框。

本機頁面腳本錯誤會附瀏覽器回報的行、列。若有 `fragment:行:列`，先修留存的片段，再用同一路徑重新生成。

`--one-page` 用 Chromium 離線檢查 A4 印表機的兩種預設方向，沿用 CSS 頁面尺寸。只在一個方向合頁時提示該方向，兩者都超頁則驗收失敗。頁數不保證內容完整。

`render.py` 或 `check_page.py` 的 `--test '()=>{…}'` 只執行你為可信頁面寫的測試。不要傳入外部提供的程式碼。提供測試會自動離線驗收，不將測試寫進成品。800 和 360 像素各在獨立頁面執行一次。可用 async 函數，四秒內返回 true 或非空的具名布林物件，每項必須為 true。未宣告測試時不會點擊未知按鈕。

例如 `--test '()=>{const q=s=>document.querySelector(s),x=q("input");x.value=8;x.dispatchEvent(new Event("input",{bubbles:true}));return {total:q("output").value==="16"}}'`。按操作核對預期值，不能只看 DOM 是否改變。原生事件無法驗證指標命中時，用 Playwright 的實際滑鼠或觸控操作。畫布尺寸不代表像素正確。

## PNG

`scripts/render.py view.html --png` 驗收並保留 HTML，另存同名 PNG，重名自動加序號。也能直接加在生成命令上。取 800 px 淺色頁的初始畫面，輸出兩倍解析度，含標題、圖例和註腳。PNG 在互動測試前擷取，驗收失敗不寫入。Pi 終端用 `read` 讀取輸出的實際圖片路徑一次，保留 PNG 和 HTML 連結。終端不支援圖片時用連結。

`scripts/run.py png view.html view.png 2 --page` 输出整页当前可见状态，保留标题、图例和控件。默认宽 928 CSS 像素，可加 `--width 360` 或 `--dark`。长表只含当前分页，滚动框只含可见部分。只导出内联 SVG 时去掉 --page，可用 `--selector '#chart'` 指定。没有 SVG 且未指定选择器时自动改为整页。离线导出不加载外部资产。

## 離線圖表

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

## 組合與狀態

- `ui.panels(items,(item,p,index)=>{…})` 用相同邏輯並列比較，手機直排。字串或 item.title 顯示為小標。p.width 是每格寬度。格內能混用其餘 ui 方法，共用外層狀態，不能再嵌 panels。
- `ui.actions([[按鈕名,新值物件,停用布林值,列說明],…])` 觸發 ui.set。末兩欄可省。給 scene 加 undo:true 或文字，會記錄最近一次 ui.set 改過的鍵。復原後、重設後停用。請以新物件或新陣列取代變動值，勿原地修改。滑桿、選項不獨佔復原名額。
- `ui.bars({rows,order})` 也接受簡單列格式。index 和 select 用原始列的下標。多組仍用 labels、series。
- `ui.plot({points:[[x,y],…],xLabel,yLabel})` 接受數值 x 和數值或 null 的 y。不連線、不做插值。密集、重複 x 或缺測時補表，可明確給 table:true 或 false。設 line:true 才連線，缺測斷開。多組曲線用 series。
- `d.dim(x,y,X,Y,文字,{side:-1})` 產生雙端尺寸線。預設標上方或右方，side:-1 換邊。省略文字則按畫布座標算直線距離。

## 刚体和时间

用一个数值滑杆控制时间或角度，所有姿态由同一个值推导。这样倒放、跳转、复位都不依赖上一帧。`play:{key:"t",reverse:true,interval:60}` 每 60 毫秒前进或后退一个步长，按钮可暂停。另加 reset:true 回到初值。

- `d.turn(x,y,deg,g=>{…})` 按局部原点平移和旋转，支持嵌套。全局标签留在外层。角度按度数，向右为零，顺时针为正。
- `d.polar(x,y,r,deg)` 返回一对坐标。`d.arc(x,y,r,a,b,style)` 走有向角 b−a，最多一圈。设 sector:true 且给 fill 可画扇面。
- `d.cut(画主体,画孔)` 两个回调各收一支画笔。第二个回调中的封闭形状会挖空，重叠孔取并集。孔内可见底层，不嵌套镂空。

- `d.trace(fn,start,end,{steps:160,stroke:Viz.tone(0)})` 用参数函数画轨迹。fn(t) 返回 [x,y]，null 断开，包含双端，允许反向和零长度。steps 取 1–4096，样式可省。绘图采样只用于显示，读数直接算 fn(t)。

### 平面约束

A、B、O 是 `[x,y]`，角度用度。固定同一个分支，倒放时也一样。

- `d.bearing(A,B,near=0)` 返回 A→B 最接近 near 的方向。重合返回 null。跨越 ±180° 时，near 用基准方向。
- `d.joint(A,r,B,s,side=1)` 两定长杆的交点，离 A 为 r，离 B 为 s。沿 A→B 看，右手侧为 1，另一侧为 −1。
- `d.slide(A,r,O,deg,side=1)` 杆端沿过 O、方向 deg 的直线滑动，离 A 为 r。1 取沿导轨较远的正向解，−1 取另一个。两函数相切返回唯一点，够不到或解不唯一且重合时返回 null。
- `d.sweep(A,r,B,t)` A 的圆周运动从 A→B 起算，半径小于轴距。返回 `{p,reach,offset,limit,near,tangent}`。p 为动点，reach 为 B 至 p 的长度，offset 是 B→p 相对 B→A 的有向角。两条切线相对 B→A 的角度为 ±limit，切线长 tangent。near 表示动点在两切点之间的近侧弧上，含端点。远侧仍跟踪时直接用 offset。
- 做分段运动，先求几何接触区间，再在脱离段保持边界位姿。若几何尺寸已知就从尺寸算角度。反过来，视角半幅为 α 时，圆半径为轴距乘 `Math.sin(α*Math.PI/180)`。保持部件中心、销点、凹口和状态文字使用同一组参数。控制量跨圈时保留完整周数。

```js
const a=[98,120], b=[256,120], p=d.polar(...a,37,t)
const q=d.joint(p,115,b,103,-1)
if(q) {
  d.line(...a,...p)
  d.line(...p,...q)
  d.line(...q,...b)
  d.circle(...q,5,Viz.tone(1))
} else ui.note("当前长度无法连接")
```

时间轴上可用 `ui.actions([["第一帧",{t:0}],["转折",{t:12.5}]])` 停在指定位置，即便步长为 1 也保留 12.5。手动拖动或继续播放时回到常规步长。

在 draw 里写 `ui.check({"余量足够":radius+margin<=available,"长度不变":Math.abs(length-L)<1e-6})`。各项必须为布尔值，名称写明要验证的条件。`--verify` 会检查初始状态、部分中间帧，以及最多八个只改变播放轴的停点。条件不成立会报告名称和位置。需自行定义约束，有限采样不能证明运动全过程正确。

动态文字从当前读数生成。切换模式后若固定示例沿用多项旧读数，自检可能提示核对。若有意保留基准，请写清它对应的条件。

## 自訂形狀

- **非座標圖的特殊形狀** 在 draw 內用 `const d=ui.paper(寬,高,{background,ink,accent})`，左上原點、自動縮放，選項可省。直接 `d.line(x,y,X,Y)`、`d.arrow(x,y,X,Y)`、`d.circle(x,y,r)`、`d.rect(x,y,w,h)`、`d.text(x,y,文字)`、`d.polygon(點陣列)`、`d.path(路徑字串)`。各方法末尾可加 `{fill,stroke,width,size,anchor,opacity,click:()=>ui.set({...})}`。箭頭自動錯開交點和圓周，也可加 at:0.8 指定線段上的位置。畫布可加 `view:[x,y,w,h]` 裁切、`drag:(x,y)=>ui.set({...})` 拖曳。字號、線寬是固定螢幕像素，通常用預設值 13、1.8。勿隨畫布尺寸放大。圓與矩形的同心文字自動縮小，設 fit:false 可關閉。
- 完整 SVG 標記用 `ui.svg(高,SVG內部字串,名稱)`，寬為 ui.width。輸出原始資料時先轉義。

## 內建幾何與比較

- `viewport` 使用 size 和 boxes 的原始座標。ratios 可用字串或 [寬,高]。index 從 0 起。切換比例會恢復最大置中框，置中鍵只還原位置。預設 maxZoom 為 1。image 限內嵌 PNG、WebP、JPEG 或 GIF。預覽預設隱去圖上的區域標示，需要時設 guides:true。回傳 view 有 x、y、w、h。
- `ring` 的 route 與 links 用標籤原值，不用下標。count 的編號從 1 起。angle 以正右為 0 度，預設 −90。clockwise:false 改為逆時針。設 close:true 補回起點，rim:false 省外框，startLabel:false 隱藏起點。若節點過密會略標並列出全名。
- `matchups` 的 rankings 要求每列是同一全集的完整排序和非負整數票數。matches 可含同一對的多筆紀錄，雙方分別加總。缺對以破折號表示，平手有獨立文字。每格正負號從該列看對手。pair 可預選兩名稱，details:false 省去明細。
- `ui.profiles({items,minWidth,unit})` 將每項 points 依序閉合，使用共同的 x、y 邊界並保持等比例。level 是絕對 y 座標，填至該線。stats 是此圖下的標籤值對。不同項目用同一單位，勿自行換算成像素。

## 自訂圖解

- `--auto-dir` 僅配新檔名。專案內使用當前目錄的 visualizations/，其他情況使用文件目錄的會話子目錄。既有檔名自動加序號，編修或指定位置時改用完整路徑。
- `sets` 每個類別給成員陣列。去重後依 ID 字串比對，傳 universe 才顯示皆無區。兩三組的圓面積不代表數量。四至八組只列非空交集。onSelect 接收成員和所屬組名兩個陣列。
- `pivot` 用 data 物件陣列和 group 欄名。metrics 每項給 sum、mean、min、max、unique 或 count 的欄名，count:true 計所有列。ratio:[分子,分母] 只納入兩者都有值的列，先加總再相除，零分母顯示缺測。factor 可覆寫單位 % 的倍率。target 是參考線，ceiling 是縱軸或橫軸上限參考值。
- `pivot` 的 filters 為分類欄名陣列。columns 選明細欄，details:false 隱藏表格。rank 接收原始指標值陣列，按回傳值由大到小排名，越小越好時取負值，null 排除，陣列按順序處理並列。可用 detail:(指標陣列,下標)=>文字 取代入選標籤。
- `ui.traces` 按 cursor 指定的滑桿取樣，所有曲線共用同一橫軸。各列提供 name、fn 和選用的 y 範圍。precision 是讀值小數位。單圖在 ui.plot 給 cursor。
- `ui.matrix` 的 select 只在選取時收到列下標、欄下標、原值。index:[列,欄] 選取格子，format:(值,列,欄)=>文字 自訂讀值。ui.bars 的多單位數列分開縮放，每項可加 unit、max、target。select 接收下標和該組數值。
- matrix 的 min 和 max 固定色階，預設取實際最大值所在格。digits 控制小數位數上限。缺測用 null，整張表都可缺測。Tab 進入後用方向鍵、Home、End 移動，Ctrl 搭配 Home 或 End 跳至首格或末格。

- `border` 可在 edges 任意位置填 [下限,上限,初值,步進]。最大邊寬總和須留有正面積。areaUnit 支援長度 mm、cm、dm、m、km、in、ft、yd 及對應面積單位。自定換算倍率用 areaFactor。回傳 area、edge、corner 是原尺寸單位的平方。
- `draws` 接受有序名對或事件判定函式，compare:false 隱藏另一種抽法的結果。機率為零的路徑不會亮起。每對只計一次。
- `compare` 的 range 為 [起,迄,步進]。series 可給 [名稱,固定量,每單位增量]、{name,fn} 或 {name,data}。直線插值交點與可選的同值點分列。intersections:false 可關。
- `sets` 設 names:true 使用兩圓。multi:true 可多選兩區、交集和圈外。selected 是依此順序從 0 起的下標陣列。全集沒有外部成員時，showEmpty:true 才強制列出空區。
- `slots` 的 coverage:true 分段統計同時在場者，左閉右開。min 和 max 是含邊界的允許人數。可給 lowLabel、highLabel、namesLabel、countLabel、unit 和 days。
- `pick` 用 columns、rows 表示逐列單選。可自訂 preview、confirm、result、reset 文字。全選後才可確認，重來會清空每一列。
- `gantt` 用 tasks 表示含首尾日的任務。前置任務可用名稱或陣列，最多延長天數以 extend 給定。重新排程保留原有空檔，必要時順延。日期按日曆日計。
- `scene` 可用 initial 宣告額外狀態，reset 設 true 或按鈕文字。controls 多選寫成 `[標籤,選項,已選下標陣列,可選上限]`。下標從 0 起。
- 標註預設按實際字框避開邊界和相鄰文字。固定單個標註用 `{fixed:true}`，自訂整張版面用 `{layout:false}`。優先留空間，畫面中文字至少 11px。
- `ui.paper(w,h,選項)` 回傳畫布，座標左上為原點，maxHeight 預設 600。view 可指定 `[x,y,w,h]`，drag 接收畫布座標 x、y 和事件。線寬、箭頭長度 tip 和字級 size 按 CSS 像素。方法見 SKILL.md，文字與圖案可加 click 和 label，拖曳操作另留滑桿供鍵盤使用。
- `ui.table(標頭,資料列,選項)` 的 select 回呼接收原始下標和該列，即使排序仍對應原始資料。index 高亮所選列。sort 允許點表頭排序。maxHeight 可限制表高，pageSize 可分頁。跨頁排序基於整表。
- `--kind` 配 `--csv` 內嵌 UTF-8 物件陣列 csvRows，欄名須唯一，保留字串、空白和前導零。整份片段上限 1 MB。只把可信程式寫入 draw，原始資料作文字傳入。

## 內建圖形

需要自訂時，以 `"$S/.venv/bin/python" "$S/scripts/render.py" view.fragment.html view.html --verify` 合成。HTML 片段小於 1 MB，無 doctype、html、head、body，id 唯一。在 module 腳本內呼叫 `Viz.種類(物件,"#容器")`。資料嵌入並轉義，禁用 fetch、XHR、WebSocket。VizCharts 按需內嵌 ECharts 6.1.0 及來源。

本地圖片、動圖與影音放片段同目錄，用相對路徑引用（如 `assets/a.webp`）；渲染時自動轉為 data URI 內嵌，源片段保持不變。支援 `<img src>`、`<video src>`／`poster`、`<audio src>`、`<source src>` 與 SVG `<image href>`／`xlink:href`；只接受片段目錄內的 PNG、JPEG、GIF、WebP、AVIF、BMP、ICO、SVG 與 MP4、M4V、WebM、OGV、MOV、MP3、WAV、OGG、M4A、AAC、FLAC，合計上限 32 MB。`data:`、`blob:`、`http(s):` 原樣保留；CSS `url()` 與腳本動態產生的 URL 不處理。找不到檔案、越出目錄或副檔名不支援時渲染失敗。

特殊圖形用 `ui.svg(高度,SVG內部字串,描述)`，實寬 ui.width。也可用 `ui.add(DOM節點)`。用 Viz.esc(s) 轉義文字。

`render.py - view.html --kind line --verify` 從 stdin 接收一個 JS 設定物件。既有 HTML 片段則可用 `Viz.line(設定物件, "#容器")`，其餘 kind 同理。無需 import。內建 plot 使用真實 x 座標，null 會中斷路徑。只有等距或類別軸使用 line。數字可用 Viz.num(n,小數位)、文字用 Viz.esc(s) 處理。數據作為 JSON 置入 script 前必須另將「<」換成 `\u003c`。

- scene、sequence 回傳 root、state、update()、dispose()。更新 state 後調用 update()。切換選項傳下標。draw 回傳前用 ui.add() 插入節點。ui.set(部分狀態) 會同步重畫，只在事件處理器中用。ui.svg 與 ui.plot 都回傳已建立的 SVG 節點。
- ui.plot 的 xTicks、yTicks 為數值陣列。xFormat、yFormat 接受軸值。under(X,Y) 和 over(X,Y) 在圖層下方或上方加 SVG。用 `series:[{name,points,dash,step,dots,color}]`，可省 name 等次要欄位。色彩沿用 Viz.tone(0) 起。x、y 指定域須能容納所有資料。
- line 的 index 預設最後一點。事件 onSelect(i,當前各線數值)。matrix 的 index 可給 [列下標,欄下標]，預設第一個最大值。scatter、regions 用 index。flow 的 selected 為節點名。需要交互時，line、scatter、regions 用 choose(i)，flow 用 choose(節點名)，steps 用 jump(i)。
- 要把 Viz 元件換掉時，先呼叫傳回實例的 dispose?.() 釋放寬度監聽。只改數值時沿用原元件，勿複製整張圖。
- 不可傳入來源不明的 JS 或 HTML。物件程式與回呼在瀏覽器執行。CSV 欄位用 textContent 或現成匯入器。

## 預設互動

- graph 的 links 為 [起點名,終點名,短標籤] 陣列。自動分層，虛線為回路，放不下的標籤列在圖下。手動分層用 columns，節點為唯一名稱或 [名稱,圖示,說明]。預設選首節點。selected 可填節點名，填 null 以全圖開始並啟用還原。點節點會分色標示進出與列出相鄰邊。onSelect(name) 還原時傳 null。靜態圖用 static:true。
- line 的 difference 指定第一線減第二線的單位，differenceLabel 改差值欄名。axis 給選單標題。範圍 y 應納入所有資料與目標。序列及讀值已自動列出。
- ui.cells(data,options) 將離散資料依下標列出。range 兩端皆含，mark 是索引或索引陣列，tags 是以下標為鍵的簡短文字物件。index:false 隱藏下標，start 可平移顯示用的下標。區間外劃去，區間內的 muted 索引用淡字和虛框。
- steps 的共用陣列用 array，每步可改用自己的 array。每步提供 stats、note 或格列標記即可，傳入 draw 時則由它負責繪製。
- 使用 paths 時，鍵為選項名稱，值為步驟陣列。每步的 range 是目前區間，next 是下步區間，交界均包含。明確提供 next 時，區間內下步移除的值會淡化，焦點仍為深色。markLabel 可改「指向」的名稱。動態步驟用 controls 加 `steps:狀態=>步驟陣列` 和可選的 `draw(當前步,ui,索引,狀態){…}`。
- 收縮區間優先只給 keep。left 留下標記左側，right 留右側，at 只留標記。第一步預設全長，之後承接上步範圍。標記預設下中位，middle:"upper" 改上中位，明示 mark 可用任意位置。start 只移動顯示下標。空區間後不能再切分。元件只負責範圍與排版，路徑決策由作者提供。
- 曲線自動取樣時保留連續線條。密集採樣仍需逐點標記可設 `dots:"all"`，點圖直接用 line:false。若驗收提示曲線重合，檢查函式有沒有真正使用輸入樣本。
- flow 預設由 links 推導層級，只支援相鄰層之間的流向。自訂順序可給 columns 二維陣列，節點名稱唯一。流向不推定未提供的分配。
- timeline 的 zones 是 [名稱,固定 UTC 小時偏移,可選的當地工作區間] 陣列。第一區的 date 為基準。當地區間可用 [起,迄] 或多個區間的陣列，跨午夜可逆序，採左閉右開。各區預設共用 hours，單區給 [] 可略過。status 指定兩個狀態的名稱。step 單位小時，必須是整分鐘且整除一天。focus 應在有效刻度上。未處理夏令時間。
- scene 用 play:{key:"u",interval:160,loop:false} 讓一個數值滑桿按步長播放。steps 用 play:true 或 play:{interval:500}。interval 單位毫秒，最小 50。點擊才開始，隱藏頁面或手動改值時暫停。
- Viz.clock(hours,day) 將數值小時四捨五入至分鐘，輸出 time 為 HH:mm、hour 為 0–24 小時內的小數、days 為相對天數。可選 day 為 YYYY-MM-DD，傳入時另回傳 date。採固定偏移，不自動推定夏令時間。
- ui.plot 的 under、over 回呼須回傳 SVG 字串，沒有內容時回傳空字串。

## 幾何圖

- scene 的 ui.plot 中，series 的 labels 可為編號字首或與 points 等長的名稱陣列。點自己的第三欄優先。圖上 mark 為 [x,y,可選名稱]，使用強調色與光圈，先選標籤位置。
- 拖動時固定 x、y 座標範圍。給 ui.plot 一組 handles。每個把手是 {x:"u",y:"v"}，u 和 v 是數值滑桿的鍵。任一座標給數字即可鎖軸。角度改用 {angle:"a",origin:[0,0],radius:2}，單位為度，從正 x 軸逆時針量，半徑為座標單位，宜用 equal:true。兩類把手均由原滑桿同步範圍、步長和鍵盤操作，color 可省。
- 輸入資料足夠時沿用預設值。只在明確指定風格時自訂顏色、筆畫和圖層。

## 資料圖與時間帶

所有設定式圖均用 `--kind 名稱` 或 `Viz.名稱(設定, 容器)`。標示圖名和單位，用數值而非帶單位的字串傳座標。

- `line` 的 labels 對應 series 各組的 data，缺測填 null。static 關閉互動，showValues 標值，單一序列八點內預設標值。flat 標出相鄰相等的區段，可給字串自訂說明。窄版讀數會自動轉為圖下清單。遞增的 ISO 日期（YYYY-MM-DD）改用日期欄與前後日按鈕，選到缺測日會吸附到最近的資料點。
- `paired` 的 rows 每列為 [名稱, 原值, 新值]。better 為 lower 時以原值減新值決定改善順序，畫面增減一律為新值減原值。未給 better 時依增減量排序。totals 給兩期分母，自動換算百分比與百分點。可設 labels、sorted、sortName、unit、digits。
- `bridge` 用 start 和 changes 產生餘額。每個變動為 [名稱, 帶符號數值]，可跨零。索引 0 為期初，1 為第一個變動。choose(i) 選取，onSelect(row,i) 的 row 有 name、from、to、delta。總量欄從零起算。
- `histogram` 用原始樣本。series 各組為 {name,data}，過濾 null 後計算中位數與樣本量。widths 為正數陣列，start 須不大於所有觀測。左閉右開，最多 400 箱，每組用相同的計數尺度。
- `timeline` 用 domain、rows、focus、step、axis、unit。domain 以 HH:MM 給出時，時間軸與游標自動將時刻顯示為 HH:MM，step 和回呼傳入的 t 採分鐘。rows 也可提供函數，依目前游標值回傳 [名稱, [[起點,終點],…], 右側短註] 的陣列。stats 函數可回傳摘要。cycle 為 true 時開始大於結束的時段會拆在兩端，預設游標最大值為終點減一步，可設 max。ui.bands() 只畫軸，適合由 scene 的控件驅動。
- ui.plot 的 series 可給 `fn:t=>[x,y]` 或 `fn:x=>y`，各自支援 domain 和 samples，預設 120 段。函數未給 domain 時採圖的 x 範圍或 [0,1]。離散點 [x,y,標籤] 會標註，擁擠時省略。可設 radius、width、opacity、dash、color、dots 或 line:false。標示要保留的 xPriority 和 yPriority 數值，可避免門檻值在窄屏被省略。
- `calendar` 專為真實日期與事件。通用時間區間用 timeline，具父子關係的請求時間用 waterfall，累計增減用 bridge。
- 驗收回報的 DOM changes 是試操作後結構或讀值有變化的次數。數值剛好相同的情況可能不變。仍須獨立查核題意、算式、資料與控件結果。

## 主题与常用类

- CSS 变量：`--background`（页面）、`--foreground`、`--card`、`--card-foreground`、`--popover`、`--primary`、`--primary-foreground`、`--secondary`、`--muted`、`--muted-foreground`、`--accent`、`--accent-foreground`、`--destructive`、`--border`、`--border-strong`、`--input`、`--ring`、`--blue`/`--orange`/`--green`/`--red`/`--purple`/`--yellow`、`--viz-series-1`…`6`、`--font-sans`、`--font-mono`、`--radius`。
- 全部用 `light-dark()` / `var(--…)` 定义颜色，不写死亮暗色值，不引 Google Fonts（runtime 已用本机字体栈）。
- 页面右上角自带主题切换按钮：预设跟随系统，点击后切到明亮/黑暗并记在 `localStorage`（`visualize:theme`）。`VizTheme.theme` 读当前主题，`VizTheme.preference` 为 `light`/`dark`/`auto`；`VizTheme.set("light"|"dark"|"auto")`、`VizTheme.toggle()` 控制。切换或系统主题变化时 `document` 派发 `viz-theme-change`（`detail: {theme, preference}`）；自订 ECharts 或缓存过颜色值的画布要监听它重绘，内建 Plot、ECharts 助手、图解与表格已自动处理。
- 类：`.card`、`.widget`、`.viz-grid`、`.viz-stat`、`.viz-stat-value`、`.viz-row`、`.viz-controls`、`.viz-tile`、`.viz-badge`、`.nav.nav-pills` + `.nav-link`、`.progress`/`.progress-bar`、`.table`/`.table-sm`/`.table-responsive`、`.btn`/`.btn-primary`/`.btn-ghost`/`.btn-sm`、`.form-label`/`.form-control`/`.form-select`/`.form-range`/`.form-check`/`.form-switch`、`.text-small`/`.text-muted`/`.text-destructive`/`.tabular-nums`/`.sr-only`、`.cursor-interaction`。
- 工具提示：`data-tooltip="…"`（可选 `data-tooltip-placement`）；图标：`<i data-lucide="search" aria-hidden="true"></i>`，动态新增后调 `window.vizRefreshIcons()`。

## 批註

頁面右上角工具列有「批註」按鈕：點擊進入批註模式，底部出現精簡模式列（不会自动展開清單面板）；點選元素、圖表點位或拖曳框選區域後，在點擊位置旁浮出輸入卡片，儲存即新增編號圖釘。模式列的「清單」按鈕才展開批註清單（可編輯、刪除、匯出、下載/匯入 JSON、清除全部）；圖釘也可隨時點擊編輯。按 `Esc`、「完成」或再次點擊工具列按鈕退出。

- 批註按頁面自動存在 `localStorage` 的 `visualize:annotations:<pathname><search>`，重新整理仍保留；元素錨點用 CSS 選擇器加相對座標重定位，元素被重繪或找不到時退回最後記錄的文件座標。舊版把表單外層 `<label>` 當目標的批註，載入時會自動轉到對應控制項並清理標籤。
- 面板的「匯出批註」開啟可編輯 Markdown 草稿（與現有帶回對話草稿相同，複製後貼回對話）；「下載 JSON」另存 `{version, page, exportedAt, annotations}`；「匯入 JSON」可還原批註繼續編輯（會先確認是否取代現有批註）。
- PNG 匯出與列印自動隱藏工具列、批註圖釘與面板；物件本身仍可正常互動。

## VizCharts（ECharts 6.1.0 助手）

`render.py` 内嵌 ECharts 和来源。`mount` 设置主题、提示框、图例与网格，随容器宽度和明暗主题（含手动切换）重绘。

```html
<div id="trend" style="height:320px" role="img" aria-label="每日营收趋势"></div>
<script type="module">
const chart = await VizCharts.mount(document.getElementById("trend"), {
  xAxis: { type: "category", data: days },
  yAxis: { type: "value" },
  tooltip: { trigger: "axis" },
  series: [{ name: "营收", type: "line", smooth: true, areaStyle: { opacity: .12 }, data: values }],
});
chart.update({ ...nextOption });   // 切换度量/筛选时重绘
</script>
```

- `await VizCharts.mount(el, option, { renderer: "canvas" | "svg" })` → 返回 `{ update(option), resize(), dispose(), instance }`。
- 自己 option 里的 `color`、`tooltip`、`legend`、`xAxis/yAxis` 会覆盖默认值；`series`、`data` 等原样使用。
- `VizCharts.fmt`：`number(n,digits)`、`compact(n)`、`currency(n,digits)`、`percent(0.18,1)`、`signedPercent(0.18,1)`。
- `VizCharts.tokens()`：返回 `{ background, card, ink, red, muted, border, ring, series[6], font }` 已解析的实际颜色；需要自己画 Canvas/SVG 时用。
- 直方图可用 Plot.binX。瀑布与迷你图见 `charts-echarts.md`。

## 控件与布局元件

### `<dash-date-range>`

```html
<dash-date-range id="dates" default-range="30d"></dash-date-range>
```
`dates.bounds = { start, end }`（ISO 日期）；`dates.value` → `{start,end}` 或 `null`。`default-range` 支持 `7d` / `14d` / `30d` / `all`（滚动窗口以 `bounds.end` 为终点，默认 `14d`）。用户改范围派发 `change`，`detail.value` 为新范围（手动日期点「应用」才提交）。代码设 `value` 静默，改完自己重绘。

### `<dash-filters>`

```js
const scope = document.getElementById("scope");
scope.items = [{ id: "region", label: "区域", options: [{ value: "华东", label: "华东" }] }];
scope.value; // { region?: "华东" }，未选 = 不限制
scope.addEventListener("change", e => draw(scope.value));
```
`change` 事件 `detail.value` 为当前选择对象；`scope.value = {}` 重置（静默）。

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
渲染标签 + 数值/单位 + 涨跌 chip（数字 `delta` 按比例显示百分比，`±` 与 good/bad 色按 `betterWhen`）+ 内联 sparkline；`trendValues` 支持 `null` 缺口。`delta` 也可传字符串（如 `"−1.2 pp"`）；`deltaFormat: "number"` 时数字不乘 100。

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

## 状态、Tweak 与微件

- 状态：`window.visualizeState.get()` / `.set(obj)`（`localStorage`，≤16 KiB）；兼容 `window.openai.widgetState` / `setWidgetState` 及 `openai:set_globals` 事件。獨立頁的 `sendFollowUpMessage({prompt})` 會開啟本機草稿並回傳 `{sent:false}`，不會送訊息。也可在按鈕事件中呼叫 `visualizeState.draft(text)`。
- `Tweak`：`new Tweak({ container, onChange })`，`addSlider` / `addColorPicker` / `addToggle` / `addSelect`，自动生成悬浮 Design 面板；最多 12 控件/组件。见 `mockups.md`。
- 轮播：`.viz-carousel` + `section[data-variant]`，运行时生成控件，无需 JS。
- 微件：`<viz-calendar>`、`<viz-waterfall>`、`<viz-flame-chart>`、`<viz-stack-trace>`；API 见 `widgets/*.md`。

## 验证命令

```bash
"<skill-dir>/.venv/bin/python" "<skill-dir>/scripts/render.py" fragment.html dashboard.html --verify   # 合成并检查
"<skill-dir>/.venv/bin/python" "<skill-dir>/scripts/render.py" fragment.html --check          # 离线结构/JS 检查
"<skill-dir>/.venv/bin/python" "<skill-dir>/scripts/run.py" check dashboard.html              # 浏览器检查（console/360px/明暗）
```

只有精修或定位版面錯誤時才在 render.py 加 `--shots 目錄`，會儲存桌機、手機與暗色畫面。READY 代表頁面和支援的操作通過內建檢查，資料與公式仍需自行核對。

### threshold

以 data 加 labels 或 rows 的 [名稱,數值] 配對供應資料。target 是初值，range 可省，整數初值預設步長 1，小數按初值精度推定。缺值填 null，另列缺測，不計入有效樣本數。支援正負數，零點和全程共用尺度固定。
```js
{title:"Nitrate",rows:[["East",0.7],["Hill",1.5],["West",null]],op:"<=",label:"Limit",target:1.5,range:[0,2,0.1],unit:" mg/L"}
```

### 兩組具名成員

sets 的 names:true 在小型兩組集合中直接顯示成員。options 是四個選項的文字陣列，依序為第一組獨有、第二組獨有、交集和聯集。index 為預選下標。如有 universe，另顯示圈外成員和選項。大量成員用預設計數模式。

### layers

分格圖給 panels:[[標題,形狀陣列,選填短註],…]。size 為單格尺寸。base 可重用背景形狀。horizon:[y,下半部顏色,線色] 畫所有格共用的水平線。最小格寬 minPanel 預設 64 像素，空間不足可橫向捲動。標題與短註隨螢幕調整，圖案等比對齊。

size 給 [寬,高]。layers 可給陣列或 (state,ui)=>陣列，非圖形的空項、false 和 0 自動略過。介面控制和 scene 相同，支援背景 background、前景 ink、色表 palette、自動重設 reset、stats、caption。style:"pixel" 提供銳利像素邊緣、深底和等寬字。scene 也可調用 ui.layers({size,layers})。
- `["circle",cx,cy,r,樣式]`、`["ellipse",cx,cy,rx,ry,樣式]`、`["rect",x,y,w,h,樣式]`。
- `["line",x1,y1,x2,y2,樣式]`、`["polygon",點陣列,樣式]`、`["polyline",點陣列,樣式]`、`["path",路徑字串,樣式]`。
- `["text",x,y,字串,樣式]`。size 使用螢幕像素。樣式為色碼、系列編號，或 {fill,stroke,width,rx,opacity,title,id,click:(s,ui)=>…}。線條以 stroke、其餘以 fill 為主。
- `["group",x,y,子圖形陣列,{scale,rotate,opacity}]`。多個形狀可共用位移、旋轉和縮放。角度單位為度。
- `["pixels",x,y,格寬,像素字串,對照色表]`。字串各行以 / 分隔，也能傳字串陣列。點與空格透明。色表可省略，沿用整圖 palette。


### 標高與幾何

threshold 可加 layout:"height"。每筆高度必須位於 range，至多 12 筆，少量較清楚。圖示用單字元或 / 分行的像素圖，. 透明，a、b、c、d 各自代表標記色、前景、次線與背景，可加 palette 自訂。hit 代表通過 op 比較的資料。例為壓力感測。

```js
{title:"Pressure",layout:"height",label:"Limit",range:[0,14],target:6,op:">",rows:[["P",3],["Q",11]],unit:" bar",style:"pixel",icon:".aa./abba/.aa."}
```

ui.plot 可用 schematic:true 隱藏坐標線、刻度與圖例。grid 設為正數時按該間距繪方格，每軸最多 81 條，過密時自動簡化。series 可設 closed:true 關閉路徑，fill 和 fillOpacity 設定面積色與不透明度。

### breakdown

用 `--kind breakdown --csv data.csv` 載入長表。group 是列表主體，by 是多選分組，period 是明細行，value 是可相加數值。空白跳過，沒有觀測的格子顯示缺測。只有 zero:true 將缺漏當零。同一格有多行則求和，期間預設自然排序，order:"input" 保留出現次序。預設排名為 1、1、3，指定 rank:"dense" 時為 1、1、2。混合正負時改用以零為軸的總量條。

### lineage

以 families 或 links 描述同代共同父項的無環譜系。上下游只沿有向連線遍歷，多條路徑抵達同一節點仍計一次。labels 可改為三個標題。用 onSelect(name,ancestors,descendants) 接收選取。需要跨多代配對或多個互相交錯的家庭時，請另行檢查連線。

### plane

用 x、y 表示可拖動範圍。points 每項 [x,y,可選點名]。step 是步長，預設 1，從各軸起始值起算。grid 指格距，預設跟隨 step。mirror 接受 ["x",k]、["y",k] 或 [a,b,c] 表示 ax+by=c。也可給 map:([x,y],i)=>[u,v]。變換超出範圍仍提供座標。stats:(points,mapped)=>標籤值對。用方向鍵調整座標按鈕，或展開滑桿操作。

### walk

Turtle commands 用 F/B/L/R 加距離或角度，或 [指令,數字,說明]。正 y 朝上，角度從正上方順時針計。也可直接給 frames:[[x,y,angle,note],…]。範圍預設以起點為中心，支援 x、y、grid、unit 和 play。

### blend

blend 畫布座標從左上起算，大小為 640×464。預設 RGB 加法可換 mode:"subtract" 模擬理想 CMY 濾片相乘。可用 lights:[[name,[r,g,b],x,y,radius,on],…]、probe:[x,y]、reset:true。每通道為 0 到 255 之間的整數，讀值和顯示共用同一像素。點畫布選取，按方向鍵移動取色點。聚焦開關後按方向鍵移動光斑，Shift 加速。

### field

用 size:[rows,cols] 加 seeds:[[row,col,id],…] 或用二維 grid 指定初始狀態。位置 1 起算，狀態 0 起算。states 可傳名稱或 [名稱,顏色,單字標記]。rule(value,neighbors,[row,col],stepIndex) 回傳狀態 id 或 [id,原因]，必須為確定性函式。每格只讀前一整步。鄰居依上右下左排列，diagonal:true 再加右上、右下、左下、左上。可設 outside、wrap、selected、unit、limit。

### folds

每步用 left、right、up 或 down 表示收合方向，需能從當下長度對半摺起。showOrder:true 加上摺完後層序。在完成所有摺疊後可多次點選上色，後色覆前色。追蹤模式只選取，不改顏色。展開和再摺不清除顏色，重設清空。

### share

rows 用 [名稱,非負數或 null,可選顏色]。可設 index、unit、digits 和百分比小數位 precision。已知量合為分母，總量零時百分比留空。預設五項以內顯示堆疊條，超過五項用同尺度逐列條形圖。明確指定圓形時用 mode:"pie" 或 "donut"。按圖形或用鍵盤選列。

### 同類量與比例差

- bars 的 rows 是 [名稱, 數值, 可選單位] 陣列。單位直接接在數字後，省略時採 unit。可用 order:"asc"、"desc" 或 "input"。零保留，null 標缺測，排序時置末。只用同一量綱，不能把日期和溫度放到同一軸。
- paired 加 totals:[原總數,新總數] 時，rows 填原始計數。兩個分母必須大於零，分子介於零和分母之間。已經是百分數用 unit:"%" 且不填 totals。增減以未捨入的新比例減舊比例，單位為百分點。靜態圖加 static:true。

### route

靜態方格地圖。stops 依行走順序填 [名稱,向東格數,向北格數]，landmarks 只是標記。起點可為任意格點。scale 為每格長度，預設 1。unit 帶自己的空格。距離取直線段長，可用 distances:[字串,…] 覆寫或 false 隱藏。total:true 加總長度。north:false、grid:false 可隱藏北向或格線。每段需有足夠空間放箭頭。擁擠時標註移至圖下。

### angles

angles 以度為單位，依陣列順序畫相鄰角。三個角預設先畫三角形，內角和應為 180°。給 null 可補一個未知角。非三角形設 triangle:false，補未知角另給 sum。labels、colors、captions 可覆寫。cut:false 取消剪裁虛線。

### projection

angles 給一至八個介於 0 和 90 之間的仰角，height 是共用高度或等長的高度陣列。影長或水平距離為高度除以角度正切。同一繪圖比例，光線預設來自左上。未指定高度時只標示相對高度的倍數，忽略 unit。標準直桿可用 object 自訂名稱。labels 覆寫各圖的補充說明，label 是陰影或水平距離的標籤。

### slots

start、end 及 rows 中的時刻用 HH:MM 或距離零點的分鐘。rows 各列是 [資源名, [[起,迄,短標籤], …]]。step 為格線間距，預設 15 分鐘。日內或跨夜、左閉右開，連續工作視為無空檔。疊單另開一層。free:false 取消共同空檔，freeLabel 覆寫名稱。加 overlap:true 改求所有列皆有活動的時段與時長，先合併各列相接或重疊的時段，跨夜也適用。每列單一時段可以寫成 [名稱,開始,結束]。指定 overlapLabel 改標題，另加 free:true 同時列出空檔。窄格讀不到標題時給編號並在下方列出細節。

### seating

rows 逐排給姓名，從前到後，每排從左到右。null 和空字串為空席，false 是不設座位的位置。aisles 以 1 起算，例 [2,5] 在每排第 2、5 席後各留一條走道。front 是前方文字，false 隱藏。empty、aisleLabel 可覆寫空位和走道標籤。summary:true 由資料自動計算人數與空位。

### rates

每筆記錄以 row 和 col 指定欄名或函式。rows、cols 可限定要列出的組別及順序。latest:[主鍵,時間欄] 先按數字或 ISO 字串取較大者，遇最新並列不同內容會停下，不猜測順序。filter 篩選有效資料，然後按 pass:r=>布林 逐筆計數。彙總資料可改傳 ratio:[分子,分母] 欄名或 ratio:r=>[分子,分母]，回傳 null 跳過一筆。整列加總重新計算。total:false 隱藏末欄。threshold 為百分點數，精確低於門檻才標記。digits 預設一位。分母為零只顯示 empty。

### border

矩形邊帶的寬度用 edges，四個數字按上右下左排列，給單一數字表示等寬。size 是原始長寬。只算一次的交會面積以斜紋標記。outer、inner 是兩區名稱，colors 依序給色。areaUnit 可指定面積單位。圖面非地圖時用 north:false。

### stacked

Use labels and 1–6 named series of equal length with nonnegative data. One shared unit. Totals and segment values are automatic. Values too small to fit move under the category with a matching key. No artificial minimum bar height.

### draws

`counts` is an object or [name,count,optional color] pairs, 2–5 distinct groups with positive integer counts. `event` accepts "different", "same", "all", a list of ordered name pairs, or (a,b) => boolean. `label` describes the event. `replace:false` starts without replacement. `static:true` locks the selected rule. Conditions retain the original denominator, outcomes are reduced fractions.

### compare

Use range [min,max,step], axis, two series [name,constant,slope] or {name,fn} or {name,data}. A numeric cursor updates both highlighted points, values, ties and margin. `better` is "higher" by default. `prefix`, `unit`, `xUnit`, `focus`, `digits`, `margin`, `format(value)` and `summary(winningName,absoluteDifference,x)` are optional. Values are sampled at each step and joined with straight segments.
