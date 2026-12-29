# 參數速查

命令、繪圖、分欄和狀態操作見 [SKILL.md](../SKILL.md)。

- **scene 自訂座標、移動與互動圖解** `{controls:{t:["時間",0,10,3,1,"s"]}, reset:true, draw({t},ui){const d=ui.paper(320,76); d.line(20,36,300,36); d.circle(20+28*t,36,6,Viz.tone(0)); ui.stats([["位移",2*t+" m"]])}}`。播放加 `play:{key:"t",reverse:true}`。更複雜的繪製見[接口](runtime-api.md)。

### 指定形狀或版面

- **border 矩形分區、周邊步道、框邊面積** `{size:[寬,高],edges:[上,右,下,左],unit:"m",outer:"邊帶",inner:"中央"}`。四邊依北東南西填寬度，無填 0。等比例、標尺寸、交角去重。可調邊直接改填 [最小,最大,初值,步長]，多邊可同時調整。areaUnit:"m²" 自動換算公制，north:false 隱藏北向。
- **seating 座位圖、會場、觀眾席、教室** `{front:"講台",aisles:[3],rows:[["甲",null,"乙","丙","丁","戊"]]}`。每排從左到右，前排在上，朝前。null 空椅，false 無椅。aisles 給走道前有幾列，summary:true 自計人數。
- **projection 日照、影長、棒高、仰角、斜坡** `{angles:[40,55]}`。角度相對地面。靜態以 angles 同尺度並排。可調角改用 `{range:[下限,上限,步幅],focus:初始角度,height,unit,digits:2}`，自動畫光線、影子並鎖定比例。未給高度只填角度和 object 名稱。已知高度才給 height 數值或陣列和 unit。光從右側來加 from:"right"。斜坡加 mode:"ramp"。
- **angles 角度、三角形內角、剪拼、角和** `{angles:[75,60,45]}` 自動畫三角形、配色、虛線、對應字母與相鄰拼角。labels 依序給名。一項可填 null 自算。單畫扇形組加 triangle:false。
- **route 步行地圖、方格路線、地標** `{stops:[[名稱,x,y],…],landmarks:[[名稱,x,y],…],scale:50,unit:" m"}`。東右北上，依 stops 自動連箭頭和標每段距離。landmarks 不連線。
- **blend 色光疊加、三原色、取色** `{title:"加色法"}` 即有 RGB 開關、拖光斑、固定取色點與分量。CMY 用 mode:"subtract"。自訂 lights:[[名稱,[r,g,b],x,y,半徑],…]，640×464。
- **plane 拖點、座標變換** `{x:[-4,4],y:[-4,4],points:[[-3,2],[1,1]],mirror:["y",0]}`。含拖曳、鍵盤、格線、原圖、變換圖和座標。鏡線 x=k 用 ["x",k]，ax+by=c 用 [a,b,c]。其他變換改用 map:([x,y])=>[-y,x]。預設 step:1，開放折線加 closed:false。
- **layers 連環圖、分格插畫** `{size:[每格寬,高],panels:[[格名,形狀陣列,短註],…],base:共用形狀陣列,horizon:[地面y,底色]}`。短註、base、horizon 可省。自動排成一行、等比對齊。每格座標都從左上角開始。
- **layers 組合插畫、換裝** 左上原點，後畫的在上面。例 `{size:[120,90],controls:{k:["造型",["素","點"],0]},reset:true,layers:({k})=>[["rect",15,10,90,70,"#225577"],k&&["circle",60,45,9,"#edba63"]]}`。可用 ellipse、line、polygon、text、path，末項填色碼或 {fill,stroke,width}。像素風加 style:"pixel"，圖塊用 `["pixels",x,y,格寬,".a./aba/.a.",{a:"#efd485",b:"#b04e32"}]`。數值用 stats:s=>標籤值對。
- **ring 圓周穿線** `{count:5,route:[2,4,1],background:"#f5f2ea",ink:"#24364a",accent:"#8b422c"}`。正上方起順時針均分，編號 1 起，自動加箭頭。用 labels 代 count，散連線用 links，閉合加 close:true，無向用 directed:false。
- **geo 地理位置、經緯度** `{points:[[站名,經度,緯度,數值],…],unit,source}`。數值可省，連路線加 connect:true。真實區域加 `--geojson area.geojson`，預設只讀 properties.name 和 value。外部統計可給 values:{地名:數值}。自動投影，沒有邊界檔勿虛構輪廓。
- **regions 可選平面地圖** `{regions:[{name,value,points:[[x,y],…]}],unit,north:true,distanceUnit:"m"}`。y 向上。等比、北向、色階、缺測紋理和圖例內建。經緯度用 geo。
- **viewport 取景、比例裁切、原圖與預覽** `{size:[寬,高],ratios:["3:2","2:3"],boxes:[[名稱,x,y,寬,高],…]}`。左上原點。比例、置中、平移、拖曳和面積保留率內建。可加 unit、digits、maxZoom 和 image 資料網址。
- **matchups 兩兩關係、勝負矩陣、偏好排序** `{matches:[[名稱A,名稱B,A數值,B數值,可選來源],…],unit}`，可加 `better:"lower"`。若有加權排名則改用 `{rankings:[[["A","B","C"],4],[["B","C","A"],2]]}`，填每組完整排序和票數。自算差額、勝負、平手與逐筆歸屬。
- **容器、剖面** scene 內 `ui.profiles({items:[{name,points,level,stats},…]})`。實際輪廓點、y 向上，level 是填色高度，stats 為標籤值對。自動等比並排。

### 資料檔

- **rates 交叉表、分組比率、達標率、分子／分母** 加 `--csv data.csv`。例 `{data:csvRows,latest:["ID","時間"],filter:r=>r.有效==="是",row:"組別",col:r=>r.日期.slice(0,7),pass:r=>r.結果==="通過",threshold:90,total:"全年",empty:"無紀錄"}`。先取最新再篩選。rows、cols 指定順序。每筆已給件數則用 ratio:["分子","分母"] 取代 pass。
- **breakdown 分類勾選、排名和逐期分項** 加 `--csv data.csv`，僅填 `{data:csvRows,group:"球隊",by:"項目",period:"輪次",value:"得分",unit:"分"}`。全選、並列、重排保留選取和每日分項合計內建。可加 selected、better:"lower"。
- **pivot 分組統計與明細** 加 `--csv data.csv`，填 `{data:csvRows,group:"品項",filters:["門市"],metrics:[{sum:"金額",unit:"元"},{name:"比率",ratio:["分子","分母"],unit:"%",target:60}]}`。也有 count:true、unique、mean、min、max。ratio 以成對有效列加總相除，% 自乘 100。點組名看明細。只在要推薦時加 `rank:([a,b])=>a!=null&&a>=0?[b,a]:null,rankLabel:"優先"`，原值降序多鍵比較，null 排除，並列皆選。
- **每日趨勢** 含篩選、總計及明細。 `"$S/.venv/bin/python" "$S/scripts/make_explorer.py" input.csv view.html --verify --lang zh-Hant --title 標題 --date 日期欄 --filter 分類欄 --sum 欄1 欄2 --trend 欄1 --label 欄1=名稱 欄2=名稱 --unit 欄1=單位 欄2=單位`。非空筆數才加 --count 欄名。
- 所有 `--csv` 可加 `--columns 欄1 欄2` 限制嵌入欄位。含無關個資時務必指定。
- **其餘 CSV** 給 scene 加 --csv，draw 內直接使用物件陣列 csvRows，每欄為字串，判空再轉數字。勿轉抄資料。

### 資料與比較

- **compare 滑桿比較 2–24 個方案、費率總價、價差** `{range:[0,20,2],axis:"數量",series:[["一般",0,8],["預付",25,3]],better:"lower",prefix:"$"}`。每組 [名稱,固定項,單位增量] 或 {name,fn:x=>…}。range 是 [最小,最大,步幅]，初值給 focus。兩組畫交點，多組或 layout:"totals" 並列總價、差額，突出最低或最高（含並列）。可加 unit、xUnit、bestLabel。
- **stacked 堆疊柱圖、stacked bars** `{labels:["春","夏"],series:[{name:"甲",data:[7,3]},{name:"乙",data:[4,8]}],unit:"件"}`。自算柱頂合計，數字在各段內。
- **share 占比、圓餅、環圖** `{rows:[["甲",4],["乙",6]],unit:"件"}`。預設少類堆疊、多類橫條。指定圓餅加 mode:"pie"，甜甜圈用 "donut"。只計已知非負量。
- **threshold 調整目標、門檻與逐項達標** `{data:[數值,…],labels,target,unit,range:[下限,上限,步長]}`。逐一標記和合計內建。預設 >=，可改 op、hit、miss、label、countUnit。
- **水位、升降、遮沒** 用 threshold 加 `layout:"height",label:"水位",rows:[[名稱,高度],…],range:[下限,上限,步長],target:初值,op:">"` 計算嚴格高於線者。label 是滑桿標籤，hit、miss 定義狀態。像素風加 style:"pixel" 和 icon 像素字串，/ 換行、點透明、a b c d 為內建色。
- **line 折線** `{labels,unit,series:[{name,data}],target,targetName,index}`。內建選單、點選、缺測斷線。只需看圖加 static:true，標各點加 showValues:true，標出持平區段加 flat:true。y 是範圍。difference:"百分點" 算第一線減第二線。extra:(各線值,i)=>標籤值對。
- **paired 前後、兩組比例、百分點差** `{rows:[[名稱,原值,新值],…],labels:[前期名,後期名]}`。件數轉率只加 totals:[原分母,新分母]，已是百分數則 unit:"%"。自算百分點和持平。可加 static:true、better:"lower"。
- **bridge 增減瀑布** `{start,changes:[[名稱,帶正負的變動量],…],unit}`。輸入絕對值時先求相鄰差。自算期末和淨變化，常駐圖上方。
- **linked 多圖聯動、不等距日期、不同單位** `{dates:["2025-01-01","2025-01-04"],panels:[{name:"讀值",data:[6,4],unit:"m"}]}`。各圖共用選單、拖曳游標與鍵盤。數值軸換 x，等距換 labels。可加 index、compare:"first"、各圖 target。缺測填 null。
- **process 多階段依次扣減、損耗、良率試算** `{input:[最少,最多,預設,步幅],stages:[[名稱,0.05],…],unit,startName,endName,lossName}`。各步按當前餘量計算，比例 0–1，自帶各步開關、流向條與改善量。固定量用 input 數字，固定損耗用 switches:false。
- **funnel 漏斗、轉化與流失** `{rows:[[階段名,數量],…],unit}`。依序填數量或 null，自算相對起點、上一步、流失與回升。
- **dots 點圖、原始觀測與中位數** `{series:[[組名,[數值,…]],…],unit}`。一筆一點，重複值垂直堆疊，共用刻度，標出中位數。可設 domain:[最小,最大]。
- **box 箱形、箱線與離群值** `{series:[{name,data:[原始樣本,…]}],unit}`。預設 1.5 IQR，改全距加 whiskers:"minMax"。已知摘要用 {name,summary:[下鬚,Q1,中位數,Q3,上鬚],outliers:[],n:樣本數}。
- **interval 誤差線與區間** `{rows:[[名稱,下限,中心值,上限],…],unit,reference:基準值}`。無中心填 null，reference 可省。可加 intervalLabel 或 centerLabel。
- **histogram 分布** `{series:[{name,data:原始樣本陣列}],widths:[各可選箱寬],start,unit,countUnit}`。左含右不含，自算中位數。
- **bars 統計圖、排行、長條** 單列用 `{rows:[[名稱,數字,單位],…],order:"desc"}`，單位可省。強調極值、升降時加 `highlight:["max","drop"]`，只選題意需要的 max、min、rise、drop。自算相鄰差與並列，用雙色加標籤。另註用 annotations:[[下標,文字]]。名稱只寫分類。asc 遞增，省略保留原順序。分組改用 labels、series、unit，可加 `sort:[按鈕名,(各線值陣列,i)=>升序鍵]` 和 `detail:(各線值陣列,i)=>字串`。
  - 各 series 可有自己的 unit、target、max。scene 內 ui.bars 另傳 index:i、select:i=>ui.set({i})。
- **sets 集合交集** `{sets:{"類別 A":[成員編號,…],"類別 B":[…]},universe:[所有編號],unit,memberLabel}`。內建文氏圖或交集矩陣。無全集省 universe。兩圓標姓名用 names:true，單選 options:[僅甲,僅乙,交集,聯集] 可改文字。多選用 multi:true，自動點選各區、名單、人數、全選清除。給 universe 可選圈外。
- **matrix 熱圖** `{rows,cols,data:二維數值,unit}`。選格、缺測、圖例。scene 內 ui.matrix 另傳 index:[r,c]、select:(r,c)=>ui.set({r,c})。
- **scatter 散點** `{points:[[名稱,x,y],…],axes:[橫軸名,縱軸名],units:[橫單位,縱單位],area:{x:[下限,上限],y:[下限,上限],label:區名}}`。area 可省。含邊界，無界填 null。
- **flow 流向** `{links:[[來源名,目的名,數值],…],unit}`。同名共用節點。給相鄰層流量即可。
- **clocks 指針鐘與經過時間** `{times:["08:10","08:30"]}`。24 小時輸入，自動並排，箭頭顯示相隔分鐘，可跨午夜。加 format:"12h" 顯示上下午，labels 自訂鐘下文字，legend:true 顯示圖例。無須箭頭用 elapsed:false。
- **requests 非同步請求、回應亂序、競態、舊結果** `{domain:[起,迄],rows:[[請求名,送出時間,收到時間,結果],…],unit:" ms"}`。自帶時間拖曳、全部回應和僅最新請求切換、待回應清單、顯示結果。可加 modes:[兩個策略名稱]、step、focus、empty、resultLabel。
- **timeline 游標時間軸** `{domain:[起,迄],rows:[[名稱,[[起,迄],…],短註],…],focus,step,unit,axis}`。起迄用數值或 HH:MM，字串時刻的 step 用分鐘。左閉右開，數值跨午夜加 cycle:true。動態用 rows:t=>列、stats:t=>標籤值對。
- **timeline 固定時區** 只填 `{date:"YYYY-MM-DD",zones:[[地名,UTC偏移小時],…],hours:[當地上班,下班],focus:起始小時,step:1}`。首區為基準。沒有工時省 hours。不處理夏令時間。

### 機制、排程和介面

- **draws 兩次抽樣、機率樹、放回與不放回** `{counts:{"甲":4,"乙":6},event:"different"}`。切換兩制，顯示條件、各路機率、零機率、兩個總率和差距。event 可用 "same"、有序名對陣列或 (a,b)=>條件。label 改事件名。
- **order 任務排程、調換順序與休息** `{start:"08:30",items:[[任務名,分鐘],…],gap:5}`。每列上下移，依序重算起迄及間隔，支援跨日。可加 gapLabel、up、down。
- **queue 排隊、叫號、完成、過號回隊尾** `{items:[號碼,…],actions:["叫號","完成","過號"]}`。current 缺省為空，按鈕依狀態停用。可加 currentLabel、queueLabel、empty、done、reset:true。
- **slots 值班、交集、共同在場、預約、共同空檔** `{start:"08:00",end:"11:00",step:30,rows:[["甲",[["08:30","09:30","課程"]]],["乙",[]]]}`。step 為分鐘，每人單班可簡寫 [姓名,開始,結束]。逐段名單和人數加 coverage:true。只有問全部人同時在場才加 overlap:true。min、max 設人數下限、上限，自動標出不符區間和合計分鐘。跨日可給 days:[起日,次日]。一般預約預設算空檔。
- **folds 方格摺紙、摺疊、逐層上色和展開** `{size:[6,4],folds:["down","left"],colors:[["青","#216d63"],["赭","#99512a"]]}`。size 為行、列。沿中線往指定方向翻摺。原位置、層數、染色、覆色、追蹤、展開和再摺皆內建。
- **field 方格演化** `{size:[行數,欄數],states:["空","亮"],seeds:[[行,欄,1]],rule:(v,N)=>[新狀態,短原因]}`。座標從 1 起，狀態 0 表空，各項可填 [名稱,顏色,字形]。N 依上右下左，域外 0。unit 是步數的單位。自動處理深淺色對比。同步更新、前後步、計數和點格查上步四鄰原因內建。
- **walk 方格路徑、轉向、移動與軌跡回放** `{commands:["F3","L90","B2"],start:[1,1,0]}`。F 前進、B 後退、L 左轉、R 右轉。預設 [0,0,0] 置中朝上，順時針為正。也可用 frames:[[x,y,朝向度數,短註],…]。
- **lineage 家譜、譜系、祖先與後代** 只填 `{families:[[["甲","乙"],["丙","丁"]],[["丙"],["戊"]]],selected:"丁"}`。每組 [父母陣列,子女陣列]。含共同親代、選點、遞迴追溯和去重計數。
- **graph 流程、分支、依賴、回路、架構** `{links:[["來源","甲","即時"],["來源","乙","排隊"]],selected:null}`。第三項為箭頭標籤。自動分層、回線與手機轉向。點節點區分進出，按全圖還原。加 `directions:["直接前置","直接後續"]` 自訂兩組標題，分列直接相鄰名稱，空組顯示「無」。可直接讀 CSV，如 `links:csvRows.map(r=>[r.來源,r.去向])`。靜態圖改用 static:true，自動區分判斷與終點。
- **sequence 訊息時序** `{actors:[["用戶","phone"],["服務","server"]],paths:{"傳送":[[0,1,"送出"],[1,0,"收到",true]]}}`。依次為起點、終點、動作、回程虛線。圖示 phone/screen/server/store/stack。可加 summary:(訊息陣列,路徑名)=>標籤值對。
- **gantt 專案排程、甘特圖** `{month:"YYYY-MM",tasks:[[任務名,起日,末日,前置名稱陣列],…],extend:[可延長的任務名,最多天數]}`。含首尾，跨月全用 ISO 日期。前置與 extend 可省。
- **calendar 排程** `{view:"week",date:"YYYY-MM-DD",workweek:true,start:"HH:MM",end:"HH:MM",events:[[日期,開始HH:MM,結束HH:MM,標題,詳情],…]}`。重疊並排。view 也有 day、month。
- **waterfall 請求耗時** `{spans:[[唯一名稱,起始毫秒,結束毫秒,父名稱],…]}`。根省父。
- **flame 火焰圖** `{tree:[名稱,含子層總量,子陣列],unit}`。子項同結構。
- **stack 錯誤堆疊** `{error:{name,message},frames:[[名稱,檔名,行,列],…],runtimeLabel}`。外部層第 5 項為 "runtime"。
- **pick 並排選擇、逐欄選來源、組合方案、合併衝突** `{columns:[["方案 A","原有"],["方案 B","新版"]],rows:[["配送","自取","宅配"],["包裝","簡裝","禮盒"]]}`。內建選齊後確認、即時預覽和重設。
- **form 對話框、介面原型與方案比較** 內建跨版保留狀態。variants 首版下拉，其後選項按鈕和 hint。只描述要求的行為，勿增加權限或欄位。
  - hint、reason、summary、回饋、停用或隱藏條件可用 `(s,v)=>結果`。s.鍵 是所選文字，預設第一項，v 從 0 起算。action 為 [按鈕,回饋,可選停用條件]，只顯示文字。另支援 value、type:"text"/"checkbox"、hidden:s=>布林、actions 陣列。

```js
{title:"排程",variants:["基本","含說明"],fields:{
 mode:{label:"啟動",options:["手動","自動"],hint:"手動立即執行，自動依時段執行"},
 hour:{label:"時段",options:["上午","下午"],disabled:s=>s.mode==="手動",reason:"先開啟自動"}
},action:["確認",s=>"已模擬儲存 · "+(s.mode==="自動"?s.hour:s.mode)]}
```

- **steps 演算法逐步動畫** 多路徑給 array、paths:{"模式甲":[{mark:0},…],"模式乙":[…]}。單一路徑用 steps 陣列代 paths。各步可改 array、mark、tags、note。要求播放才加 play:true。
  - 二分查找每步只給 `{keep:"left"}`、right 或 at。前兩者排除中點，at 為命中。自推閉區間、下中位、排除範圍和索引。上中位加 middle:"upper"。
  - 其他區間移動可逐步填 `{range:[起,迄],mark:索引,next:[新起,新迄],note:"動作"}`，不和 keep 混用。

### scene 多元件與自訂運算

自訂運算或組合用 --kind scene，常數與函式放在 draw 裡。滑桿 [標籤,下限,上限,初值,步長,單位]，選項 [標籤,[文字…],初始下標] 回傳下標。播放用 play:"滑桿鍵"。

```js
{title:"圓面積",controls:{r:["半徑",1,10,3,1," cm"]},
 draw({r},ui){
  ui.stats([["面積",(Math.PI*r*r).toFixed(1)+" cm²"]])
  ui.plot({x:[0,10],series:[{fn:x=>Math.PI*x*x}],focus:r,xLabel:"半徑 cm",yLabel:"面積 cm²"})
 }}
```

- 只在要求保留控制項時加 `remember:"名稱"`。要帶回對話可加 `followUp:s=>"請解釋 "+s.r`，開本機草稿，使用者複製後貼到 Pi。
- `initial:{鍵:初值}` 存額外狀態，`ui.set({鍵:新值})` 後重繪。加 `reset:true` 即可復位所有初值。多選用 `controls:{ids:["標籤",["A","B","C"],[0],2]}`，值為勾選下標陣列，末項為可選上限。
- `ui.table(欄名陣列,二維陣列,{sort:true,index:當前下標,select:i=>ui.set({i}),maxHeight:320})`，選項可省。簡單按鈕組用 `ui.choices(標籤陣列,當前下標,i=>ui.set({i}))`。
- `ui.cells(陣列,{range:[起,迄],mark:索引,tags:{0:"頭"}})` 同 steps。
- `ui.stats([[標籤,顯示值],…])`、`ui.split([[組成,非負數,顯示值],…])` 比例條、`ui.note(短註)`、`ui.bars(同 bars)`、`ui.bands({domain,rows,focus,cycle})` 同 timeline。
- `ui.plot({x:[起,迄],y:[下,上],series:[{name,points:[[x,y,短點名],…]}]})`。範圍可省。曲線用 fn:x=>y 或 fn:t=>[x,y] 加 domain。可加 dash、dots、line:false、labels、closed、fill。mark:[x,y,點名] 突出焦點，equal:true 等比。
- **光線、投影示意** ui.plot 用 schematic:true 隱去刻度與圖例。給端點座標、短標籤與 width 線寬。省略範圍自動貼合。方格紙加 grid:1,equal:true。
- **多軸與共享讀數** `ui.traces({cursor:"t",series:[{name,fn:t=>值,y:[下,上]},…],precision:2})`。t 是滑桿名。單圖 ui.plot 可加 cursor。
- 滑桿本身即可拖動。明確要求圖上拖動時，給 ui.plot 加 `handles:[{x:"u",y:"v"}]` 或 `handles:[{angle:"a",origin:[0,0],radius:2}]`。字串是 controls 中滑桿的鍵，角度用度數。內建拖曳會同步滑桿。
