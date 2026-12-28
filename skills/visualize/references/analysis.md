# 離線統計與地圖

用 `render.py - view.html --kind 名稱 --lang zh-Hant --verify`，標準輸入給一個 JS 物件。可加 title 和 note。static:true 關閉選取。

## box 與 interval

- box 每組填 `{name,data:[1,2,3,null,4,22]}`。null 不計，保留 0。分位數按排序後的 (n−1)p 線性內插。鬚線預設停在 1.5 IQR 界內最遠觀測值。可改 `whiskers:"minMax"` 或 `whiskers:[.05,.95]`。
- 已給摘要改填 `{name,summary:[低鬚,Q1,中位數,Q3,高鬚],outliers:[…],n}`，後兩項選填。摘要不重算。所有組共用一條軸。
- interval 每列填 `[名稱,下界,中心值,上界]`。只有範圍時中心填 null。給 intervalLabel 說明區間含義。reference 和 referenceLabel 標出基準。區間未必是信賴區間。

## funnel

依原順序給 rows，每列為階段名與數量。分母為零或缺測顯示破折號。缺測不跨階段補算。回升會標成增加。預設選中流失量最大的階段。index 可改初選，percentDigits 控制百分數小數位。

## linked

日期用 dates，數值用 x，須嚴格遞增。等距分類給 labels。panels 每組有 name、data、unit，可加 y、zero、step、target、targetName、deltaUnit。各組資料長度須與橫軸相同。compare 預設 previous，可換 first 或 none。index 從 0 起，預設選最後一項。缺測留 null。

加 `indexed:true, compare:"first"` 可在同一张图比较 1–6 组相对走势。共用首期为 100，保留每个时点的数值和相对变化。首期为零、负数或缺测时用普通分图。

## CSV 直接生成

```bash
"$S/.venv/bin/python" "$S/scripts/render.py" view.html --trend - --index --lang zh-CN --title "变化幅度" --verify <<'CSV'
时间,甲,乙
2025-01-01,120,4500
2025-01-07,144,4185
CSV
```

- 宽表用 `--columns 时间 甲 乙` 指定要保留的列。长表用 `--long 时间 名称 读数`，两者择一。趋势图按实际日期或数值间距，分类按出现顺序。
- 热图长表用 `--matrix data.csv --long 行名 列名 读数`。纯数值与 ISO 日期排序，其他分类按出现顺序。宽表保持传入顺序。趋势与热图都可加 `--unit " kg"`。
- `--points data.csv --columns "时间(s)" "高度(m)"`。重复横坐标按原始观测保留。缺测纵值保留在附表，不补零。
- 仅传可信的原始数据或可追溯的汇总。`--source` 为纯文字。使用 UTF-8 CSV，首行为唯一列名，空值表示缺测。若需按维度加总再画图，先确认分母与汇总规则。

## 时间和阈值

- 同日 HH:MM 用分钟，YYYY-MM 用月，YYYY-MM-DD 用天。跨日或带时区的记录先换成统一的时间轴。空白断线，`--gap N` 仅在相邻横轴值相差大于 N 时额外断开。
- 趋势图可加 `--above N` 或 `--below N`。严格比较，菱形标出符合的观测。最长段按首尾实测位置的差计算，分类轴按记录数。并列最多显示三段并注明总数。与相对指数模式择一。按旁注可定位。
- `linked` 对应参数为 maxGap、durationUnit，各组可给 target 和 highlight:"above" 或 "below"。指数模式仅在两条序列同时有值时比较，按未舍入绝对差取最大，点选旁注可定位首个最大差距。

## geo

- 經緯度順序固定為經度、緯度。points 每筆為 `[名稱,經度,緯度,數值]`，數值可省。connect:true 只連輸入點，連線為投影平面的直線。
- `--geojson file.geojson` 接受 WGS84 Feature 或 FeatureCollection，支援點、線、多邊形、內環及各自的 Multi 類型。自動填入 geojson，保留 name、value 屬性。欄位不同時加 `--geo-fields 地名 讀數` 並指定 `{name:"地名",value:"讀數"}`。數值須為數字，缺測填 null。顯式給 values 可依名稱覆蓋。
- 一般範圍用 Web Mercator。高緯度自動改用等距圓柱，亦可指定 `projection:"equirectangular"`。自動調整換日線附近的小範圍。全球資料請先按換日線切開幾何並加 wrap:false。投影圖不可直接量距、量面積。
- source 標示來源，showValues:true 加數值。可加 grid:false 或 labels:false。未提供底圖不使用網路圖磚。輸入與展開後片段各限 1 MB。

## 數值與圖解

- bars 的 highlight 按原順序比較相鄰值，缺測不跨過，並列全標。各列單位須一致。
- process 用 [名稱, 流失比例, 啟用與否]，按每步流入量計算，最後才捨入。比例填 0–1。投入為零時不計良率。
- compare 的 range 是 [最小, 最大, 步幅]，focus 在範圍內。兩組預設畫交點，多組按輸入順序排總量和差額。可用 layout:"totals" 讓兩組也只看總量。
- projection 可用 range 和 focus 代替 angles。極值與每次拖曳共用比例，digits 指定小數位。clocks 的 times 按順序向前，時刻變小表示次日，elapsed:false 取消時差。

- dots 保持原始橫座標，碰撞時向上錯開。null 不計入樣本。domain 必須覆蓋所有數值。
- requests 依回應抵達順序計算畫面。相同時間先送出後接收，同類按輸入順序。僅最新模式在收到時判斷。再次送出保留前次結果，clearOnSend:true 改為清空。
- order 用分鐘表示時長和間隔，跨日標記天數。queue 的過號把當前項移到隊尾，不自動叫下一位。兩者可用 onChange 讀取狀態。

## 本機續用

scene 指定 remember 字串才會在該頁保存 controls 選項。重設會清除，改變控制項定義會忽略舊值。勿用於敏感欄位。followUp 接受文字或取狀態的函式，按鈕開啟可編輯草稿，使用者手動貼回 Pi。
