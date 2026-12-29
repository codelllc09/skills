# Office 修復清單

2026-12-29 · 先修實測缺陷，再核對公開案例。小改只回讀目標與鄰近內容，定稿或改共用設定才擴大驗證。保留來源檔，以合成文件驗收。

| 順序 | 項目 | 驗收 |
|---|---|---|
| P0 | PPTX 母版與結構 | 已分離主題、補備註位置。原生 PowerPoint 重存待驗 |
| P0 | 既有缺陷 | 已驗局部對比分列新舊，`--final` 仍攔截原有缺陷 |
| P1 | PPTX | 已驗座標軸、標籤、形狀 ID、指定合計與動態頁碼 |
| P1 | DOCX | 已驗註腳、章節附註、批註、內容控制項、圖表、交叉引用 |
| P1 | XLSX | 已驗輸入試算、固定陣列、共用公式及快取 |
| P1 | PDF | 已驗欄位樹、控制項、填寫及列印外觀 |

## 公開調查

Codex [舊技能庫](https://github.com/openai/skills) 已標記停用，歷史提交可查 [簡報、試算表](https://github.com/openai/skills/commit/fdf90d652aea00d3fa57803a348744b1d7670fcb) 與 [Word](https://github.com/openai/skills/commit/228962adea8205e27e5381ff07929623be83ccb2)。[現行外掛庫](https://github.com/openai/plugins) 未找到本機 `26.1221.11919` 整套同版原始碼。下列無連結的 # 編號屬 GitHub 公開倉 `1061953414`，快照 `719bc4d7`。只採用問題描述及驗收條件。

| 案例 | 證據 | 最小驗收 |
|---|---|---|
| P01 | [母版](https://github.com/gitbrent/PptxGenJS/issues/1443#issuecomment-6079408164) · #2231、PR #2243 | 檢查順序、獨立主題、縮圖、備註和頁碼。原生重開、另存後重查 |
| P02 | [軸](https://github.com/gitbrent/PptxGenJS/issues/1534) · [混合圖標籤](https://github.com/gitbrent/PptxGenJS/issues/1546) · [位置規則](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-oi29500/e2b1697c-7adc-463d-9081-3daef72f656f) · PR #1918 | 每個子圖獨立檢查，區分系列和圖級標籤 |
| P03 | [圖表資料遺失](https://github.com/scanny/python-pptx/issues/379#issuecomment-391399266) | 更新圖表，額外工作表與原格式不變 |
| P04 | #2338、PR #2337、#2394、#2015 | 提示替代內容、公式、SmartArt 和未定位圖片。避免錯改分節 |
| P05 | [表格物件 ID](https://github.com/gitbrent/PptxGenJS/pull/1533) · [多頁宣告](https://github.com/gitbrent/PptxGenJS/pull/1462) | 第一頁標題加表格，四頁只用一份母版。JPEG 類型須為 `image/jpeg` |
| W01 | [回覆不可見](https://github.com/openai/codex/issues/53077) · [錨點](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.commentreference?view=openxml-3.0.1) · #1733、#2012 | 父子批註均有正文引用，保留點批註，沿關係讀取非標準檔名 |
| W02 | [超連結](https://github.com/openai/codex/issues/65399) · [編號](https://github.com/openai/codex/issues/40814) · #570 | 比對實際連結與編號定義，檢查註腳引用，容許特殊分隔項 |
| W03 | [整段重寫](https://github.com/python-openxml/python-docx/issues/1604) · [合併儲存格](https://github.com/python-openxml/python-docx/issues/1663) · [整稿渲染](https://github.com/openai/codex/issues/38313) | 避免遺失批註、超連結與修訂，長稿按頁預覽 |
| X01 | [形狀遺失](https://openpyxl.readthedocs.io/en/stable/tutorial.html#loading-from-a-file) · [長 ID](https://github.com/openai/codex/issues/64626) · [字級](https://github.com/openai/codex/issues/42394) | 局部改值後保留文字框、19 位文字、富文字和填色 |
| X02 | #2154、#2237、PR #2217、#2238、#2423 | 共用和陣列公式按範圍處理，模擬運算表不誤寫，布林值與數字分開 |
| X03 | [公式字串](https://github.com/jmcnamara/XlsxWriter/issues/1212) · PR #2221 | 外部資料不執行，檢查外部檔案參照 |
| F01 | [單選](https://github.com/py-pdf/pypdf/issues/3273) · [頁引用](https://github.com/py-pdf/pypdf/issues/4397) · [繼承](https://github.com/py-pdf/pypdf/pull/4679) · #1024 | 核對間接陣列、欄位樹、頁面位置和繼承限制，重名不可猜 |
| F02 | [分格裁切](https://github.com/py-pdf/pypdf/issues/4743) · #2285、#1469、PR #2310 | 核對字元位置、單選外觀、下拉選單顯示名和匯出值 |

## 實測紀錄

| 用例 | 結果 |
|---|---|
| P01、P05 | 新稿的備註與投影片主題分離。四頁標題、表格、圖片、備註通過結構檢查。另驗舊稿分離主題後可重開 |
| P02、P04 | 三維折線圖 1/2/3 通過，1/2/1 和 1/2/999 被攔截。識別遺失動畫目標和圖片定位。替代內容提示讀取不完整，分節重排保守拒絕 |
| P03 | 圖表末值從 2.5 改為 2.4，額外工作表仍保留 257。重排後標明圖表所在頁及形狀 ID。起始頁碼為 7 時備註與投影片同為 7、8 |
| W01、W02 | 非標準批註路徑可回覆和清除。缺單端錨點、類型宣告錯誤、整組批註消失、連結被換及註腳 97 不存在均報錯。點批註通過 |
| W03 | 右格只有連結時合併仍保留內容。三頁文件只轉第二頁與完整渲染的第二頁一致 |
| X01、X02 | 改單價後正確合計 126，錯表仍為 120。未碰的資料表部件逐一比對。共用公式關係保留，固定陣列兩格均得 60。動態陣列、模擬運算表和無法計算的公式不產生成品 |
| X03 | 字串開頭含等號、陣列公式文字和網址均未被執行。發現本機檔案引用會在轉換前停止 |
| F01、F02 | 失聯欄位可回填，間接陣列可扁平化。同名衝突拒填，`code` 不影響 `dept.code`。互動和列印版皆顯示 5 位數、正確勾選及下拉顯示名 |

回歸入口見 [Office 測試](tests/office.test.mjs)、[正反樣本](tests/office_regression.py)。樣本在臨時目錄建立，依賴版本按鎖檔安裝。

本機 Node.js 22.23.4、uv 0.12.10、Python 3.14.7、LibreOffice 26.8.3.1。啟用重算、渲染、XML 結構、中文和 OCR 測試後，整倉 156 項通過、0 失敗、5 項跳過。Office 無跳過。

## 待原生驗收

- [ ] PowerPoint 開啟、另存、重開無修復提示，確認備註縮圖、頁碼與可編輯資料。
- [ ] Word 開啟確認回覆可見，更新題注和交叉引用，再驗證文字與錨點。

本機已驗 XML、重讀資料及 LibreOffice 渲染。跨產品版面差異和簡報審美另案。
