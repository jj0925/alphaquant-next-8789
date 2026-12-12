# Scholar v0.2 第一切片驗收

本機工程與瀏覽器驗證完成，待人類操作與視覺驗收。Luna 在同一持久化 Research／Session 完成新的探索查詢及草稿修復。平台封存一筆私人 SRP v0.2 Revision，狀態是待獨立科學審查。

## 人工操作

在 AlphaQuant Next 根目錄執行。若閱讀服務仍在執行，直接使用第二段命令。服務重開後會產生新的本機驗收網址。

```powershell
.\.venv\Scripts\python -u scripts/serve_scholar_review.py
```

在另一個 PowerShell 視窗開啟：

```powershell
Start-Process ((Get-Content -LiteralPath 'runs/scholar-slice01/review-url.txt' -Raw).Trim())
```

1. 首頁先讀標題、核心問題、貢獻與三項狀態：「平台驗證通過」「待科學審查」「尚未發布」。
2. 從「論文章節」跳到「研究結果與證據」。點「證據 1」或「證據 2」開啟實際 R2 結果、資料快照及核對格。可展開查詢參數和未四捨五入的值。按 Esc 或「關閉」返回正文。
3. 點「研究過程」。比較 Luna 的兩次查詢、兩次受阻的草稿和最終提交。各次提交可展開該次研究限制。頁底的「版本與工程紀錄」可追查身分與内容摘要。
4. 以窄視窗再試一次閱讀與證據展開。建議自己找一個數字，從正文追回表格中的列，並判斷接著需要獨立審查什麼。

版面以寬鬆的論文欄寬、明確的標題層次及偏暖背景為主。查詢表格和工程資訊按需展開，保留正文位置。本機讀取端繫結 127.0.0.1，只載入固定的私人 Revision。持有本次專用網址才能取得資料。此入口供單一可信主機人工驗收，不是多租戶服務。

[桌面閱讀](../runs/scholar-slice01/reader-desktop.png) · [證據檢視](../runs/scholar-slice01/reader-evidence.png) · [手機閱讀](../runs/scholar-slice01/reader-mobile.png) · [修復歷程](../runs/scholar-slice01/reader-repair.png)

## 真實研究如何形成

| 紀錄 | 結果 |
|---|---|
| 執行與身分 | 2026-11-23 台北時間。Research bbea409c87a043f9b362fc213ab726ce，Session 8f4ff9301aed4868b5cd853df496ff6a，Submission 34e8e52210f74e27a73ac9571c2fbb59，Revision 1。 |
| 模型 | Codex CLI 0.171.0-alpha.13，指定 gpt-6-luna／medium，6 個回合有 CLI 完成收據，42 筆事件。CLI 未另回報實際服務端配置。v0.2 走文字橋接與本機 Schema 驗證。 |
| 自主性 | 首包只提供研究資源、可用工具與交付契約，沒有題目範例或舊研究結果。Luna 自選 CODE_GENDER 分組的 TARGET 比例，提出第一筆真實查詢（回覆事件 16），收到資料後加查合約類型分層（回覆事件 23），最後以描述性前置調查交付。 |
| 修復 | 一個回覆因 JSON 逗號格式解析失敗。首份已解析草稿的 C5 缺正文定位，平台回 unanchored_reference。Luna 自行補上 [C5]。第二份草稿通過內容定位後，受控測試回 explicit_evidence_boundary，指到 /arm/discussion_limits。Luna 保留資料結果、自行補寫證據適用範圍，再送完整第三份草稿。前兩份草稿和錯誤均落盤，正式 Revision 只有一筆。 |
| 證據與成稿 | 八章 ARM、空的正式 Artifact Manifest、5 個主張、12 個相符的觀察數字格。封存內容與 Luna 最後可見的 output 相同。雙方以同一個 Research／Session 綁定提交與證據。凍結 DB 與 manifest 雜湊吻合。 |

[模型與執行設定](../runs/scholar-slice01/run.json) · [原始回放](../runs/scholar-slice01/model-replay.json) · [三份草稿與錯誤](../runs/scholar-slice01/draft-history.json) · [封存 Revision](../runs/scholar-slice01/revision-v0.2.json)

獨立核對以同一探索庫的三欄投影在 Python 重新依群組、合約類型計數。下表分子是 TARGET=1 的申請列數，分母是該組申請列數。採用資料中的 F／M／XNA 代碼；Luna 未在本輪另查欄位字典。

| 合約類型 | 代碼 | TARGET=1／申請列數 | 樣本標籤比例 |
|---|---|---:|---:|
| Cash loans | F | 10,445／146,387 | 7.1352% |
| Cash loans | M | 8,105／76,303 | 10.6221% |
| Revolving loans | F | 839／15,618 | 5.3720% |
| Revolving loans | M | 471／7,696 | 6.1201% |
| Revolving loans | XNA | 0／4 | 0% |

這些是未調整的探索組描述。Luna 將可能解釋列為假說，註明沒有統計推論、因果、公平性或外推依據。平台的逐格驗證核對引用數字和來源，科學適用性仍由 E／人類判定。[獨立數據與版本驗證](../runs/scholar-slice01/evidence-verification.json)

## 工程與測試

- **基線。** 本機 commit `358cdc9` 保存第一切片之前的可重現程式與契約。正式模型紀錄、資料、主機審查網址、附件和其他私有產物均未納入該 commit。
- **執行。** [第一切片入口](../scripts/run_scholar_slice01.py) 沿用 R3 CLI Transport、R2 Session 與 Scholar 授權。以工作空間綁定同一持久化 Research 和 Session。[引導](../config/scholar/v0.2/guidance.md)、[作者 Schema](../config/scholar/v0.2/author.schema.json) 與程式分離。模型有 8 回合上限，工具有 12 次上限；本次使用 6 回合及 2 次實際聚合。
- **提交。** [SRP v0.2](../config/scholar/v0.2/srp.schema.json) 與 v0.1 平行。作者內容、證據與平台身分分離；SQLite 同一交易保存各次修復與正式提交。本輪已使用 ARM 正文段落和穩定引用，表格由實際證據資料呈現，作者自行排版的表格和自由章節留待後續。
- **後端。** [新切片測試](../scripts/audit_scholar_slice01.py) 通過：以真實 R2 查詢及合成作者測試錯誤結果格、受控錯誤、保留草稿、唯一 Revision、跨所有者拒絕、空 Manifest 與凍結身分。舊 [Scholar Phase 01 9 項](../runs/scholar-phase01/efbeac4531f349eab8e56b935f5729a7/tests.txt) 和 [R3 9 項](../runs/r3-v1/acceptance/ef44fdeb708c4940afcd5452b13dc247/tests.txt) 回歸皆通過。
- **前端。** Chrome 實際驗證 1440×1000 與 390×844，走讀後端 Revision、八章、引用數字、Esc 返回焦點、修復記錄與未授權 403。也目視檢查四張畫面。瀏覽器測試驗證操作及呈現，最終美感與理解效率交人工走查。[瀏覽器驗證結果](../runs/scholar-slice01/browser-verification.json) · [測試程式](../scripts/audit_scholar_reader.cjs)

到此停在第一切片人工驗收。E 科學審查、M 發布、程式執行及正式附件託管均尚未接入本切片。
