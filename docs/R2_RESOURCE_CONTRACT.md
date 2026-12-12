# R2 研究環境介面與驗收 ｜ 2026-11-17

## 使用入口

在 Next 根目錄使用 .venv 中的 Python。初始資訊由 brief、map 兩個回應組成。研究員按需讀取其餘內容。

| 命令（接在 scripts/research_resources.py 後） | 回應 |
|---|---|
| brief | 與 docs/R22_RESEARCH_BRIEF.md 相同的 Markdown 內容及來源 |
| map | 七張探索表的粒度、列數、父表與關聯鍵；三個其他來源檔的用途／邊界；五種可用操作 |
| table bureau_balance | 該表欄位清單、父表 bureau，及共同鍵 SK_ID_BUREAU |
| field bureau_balance STATUS | 實際儲存型態、字典對照狀態、官方原文、Special 備註、字典條目編號 |
| gaps | 缺少或重複對照的實際欄位，以及未能對應到探索庫的官方條目 |

所有表與欄位名稱區分大小寫。parent 格式為 [父表, 同名關聯鍵清單]，多鍵需同時成立。rows 指 R2.1 探索組可見紀錄數。官方字典依原列名保留來源，對照時只去除欄名前後空白並展開官方申請表別稱。未知或不可存取的資源不接受路徑查詢。

## 共用契約與實際依賴

每個有效工具呼叫回傳 UTF-8 JSON：version（契約版本 1）、snapshot（r21-v1）、tool、source_refs，以及 data 或 error。成功 exit 0，資源查無或不可用 exit 1，error 提供 code 和下一個查閱提示 hint。命令語法或缺少目錄屬 CLI 啟動錯誤（stderr，exit 2）。來源引用可為官方 URL、本機文件、切分／字典雜湊或快照表結構定位。欄位條目另附 entry，可在相同雜湊的字典內定位。

| 消費者 | 需要的輸入與邊界 |
|---|---|
| R2.2 簡報 | 官方競賽說明、官方字典、凍結範圍卡。與 R2.3 共用快照及來源引用。 |
| R2.3 目錄 | 操作者以凍結庫的實際 schema、manifest 及雜湊吻合的字典建置本機目錄。研究 CLI 只讀發布的 metadata 和簡報。 |
| R2.4 查詢（預留） | 接收 snapshot 及受限查詢，表名／欄名取自目錄，實際權限由查詢執行端執行。沿用共用回應；data 擬包含 columns、rows、grain、truncated，source_refs 指向參與運算的資源。 |
| R2.5 準備（預留） | 依賴凍結快照、字典來源、簡報及目錄建置命令。就緒條件含簡報、目錄及未來的真實查詢入口可用。 |
| R2.6 追蹤（預留） | 在呼叫邊界接收有序的 request（tool＋實際參數）、原樣 response 及交付狀態。事件／會話 ID 由未來記錄端管理；source_refs 本身不能證明模型已收到或引用資訊。 |

## 重做與實測

```powershell
$dict = 'C:\python_practice\alphaquant-commons\.alphaquant\home-credit-real-20261031\official-csv\HomeCredit_columns_description.csv'
.\.venv\Scripts\python scripts/build_resource_catalog.py $dict
.\.venv\Scripts\python scripts/audit_research_resources.py $dict
.\.venv\Scripts\python scripts/research_resources.py field bureau_balance STATUS
```

本次在真實 r21-v1 上建置並執行稽核，退出碼 0。逐表核對七張表的實際列數、欄位順序、型態與關聯鍵；218 個欄位中 216 個有官方說明，2 個缺對照。219 條字典原文均可定位為已對照或待核對。CLI 已讀回簡報、地圖、七張表、代表性欄位與缺口，並驗證四個錯誤請求（官方 test、成員表、私有路徑、未知欄位）。

人工核對重點：bureau、bureau_balance 的 SK_ID_BUREAU 在字典中可能對應 SK_BUREAU_ID；previous_application 的字典條目 NFLAG_MICRO_CASH 未出現在實際欄位中。保留以上差異。出現 documented 表示名稱與字典對應成功，欄位意義、資料品質、預測時點仍須視研究問題核對。

本機發布目錄位於 data/r2-resources/catalog.json，由操作者重建；命令針對 r21-v1，尚無跨版本相容承諾。此階段的來源引用僅定位資訊，完整互動紀錄留待 R2.6。
