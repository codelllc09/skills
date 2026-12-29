# 難題留測

2026-12-30，基線 `5d724d7`。[分組](formgym.csv)先固定再開發。只存題號和統計。原圖、個人資料、作答和評分標註留在倉外私有目錄，用後清理。

| 來源 | 初篩 | 較容易 | 練習 | 留測 |
|---|---:|---:|---:|---:|
| Auto Loans | 10 | 0 | 5 | 5 |
| FUNSD | 39 | 23 | 8 | 8 |
| XFUND | 100 | 21 | 39 | 40 |
| Form-NLU | 66 | 60 | 3 | 3 |
| 合計 | 215 | 104 | 55 | 56 |

依 [FormGym 541d276](https://github.com/mtoles/FormGym/tree/541d2761326d9738dc82444d8ebffba49aa4b0b4) 重建。貸款表用原題，Form-NLU 用驗證集非空值框，未取得作者最後的合成欄位清單。[預處理](https://github.com/mtoles/FormGym/blob/541d2761326d9738dc82444d8ebffba49aa4b0b4/tool/process.py)未固定兩組掃描件的切分種子。[FUNSD](https://guillaumejaume.github.io/FUNSD/) 與 [XFUND v1.0](https://github.com/doc-analysis/XFUND/releases/tag/v1.0) 依題號排序，各用 NumPy 2.5.3 RandomState(42) 重新抽至訓練和測試欄數均吻合，分別取第 411、108541 次。題號可能與論文不同。

頁寬歸一至 612 pt。任一條件列難題：至少 20 欄、任一框短邊不足 8 pt、掃描件至少 4 欄涉及多層標籤、各中心放 7 pt 字母 X 時含邊距的框重疊。這些初篩統計不供作答。按題組、語言、欄數與難點平衡分組。曾填過的兩份放練習組。

## PDF 處理驗收

- 只考已知位置的靜態填表。兩邊同一份空白 PDF、欄值和框，按各自介面排版。貸款表用第 0 組虛構人物，其餘用非空原值。排除 OCR、語義匹配和找框。這是重建樣本，不能當成官方榜單成績。
- 只用練習組開發。凍結工具、轉接與評分程式後，再構建留測輸入。先封存兩邊成品，再評分。禁止依題號、版型、語言組別特判或依留測結果回調。
- 沿用[論文 §6.2](https://aclanthology.org/2026.eacl-long.175.pdf#page=6) 的空欄排除與中心點規則。重開輸出，文字須完整、中心在框內、螢幕與離線列印均可見。額外記兩種視圖的成績。錯值、漏填、錯位、截斷或不可見均為零，無成品整題零分。
- 每題按正確欄數除以應填欄數計百分制，56 題等權平均，另報合計欄準確率。以未四捨五入的均分至少 80 且嚴格高於同題對照為達標。

## 單頁複核

僅限無文字層的空白圖頁。用 `overlay` 同格式的非空欄清單，列印端需有 `pdftops` 與 `gs`。評分依賴只供測試。

```bash
uv run --isolated --frozen --no-build --no-python-downloads --project skills/pdf --with pymupdf==1.28.2 python -B tests/office/pdf/score.py blank.pdf fields.json filled.pdf
```

[評分器](score.py)按字心歸到框內，重疊時取相對中心最近者。核對 Unicode 正規化後的值，容許折行。216 dpi 比較 MuPDF 畫面和 Poppler 轉 PostScript 後的 Ghostscript 列印圖。每個非空白字形區須有新增墨跡（灰度降低至少 32，紙面容差 1 px）。`both` 為兩者都通過的欄數。`any_ink` 僅看紙面框內有無新增墨跡，不判對錯。墨跡不能證實筆畫完整，仍須目檢。此測試不含實體印表機。
