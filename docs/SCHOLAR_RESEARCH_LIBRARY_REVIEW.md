# Scholar 科研成果總覽｜人工驗收

## 開啟本機總覽

讀者預設只監聽 127.0.0.1:8769。從 Windows CMD 進入開發工作樹，再讀取當次的私人入口。

```cmd
cd /d "C:\Users\REVIEWER\.codex\worktrees\scholar-architecture-goal\alphaquant-next"
for /f "usebackq delims=" %U in ("runs\scholar-architecture-goal\review-url.txt") do start "" "%U"
```

若顯示拒絕連線，在同一目錄用另一個 CMD 啟動服務並保持視窗開啟，然後重跑開啟指令。每次啟動會產生新的私人入口。匿名 API 與附件回傳 403。

```cmd
.venv\Scripts\python.exe -B scripts\serve_scholar_goal.py --port 8769
```

## 顯示及導覽

- 首頁用雙欄卡片呈現私人封存成果，窄螢幕改為單欄。標題與摘要為主，領域、交付類型、標籤、科學審查、證據和產物數位於卡片的固定位置。有獨立的核心貢獻文字才並列顯示。
- 關鍵字可搜尋標題、摘要、核心貢獻、領域名稱、類型及標籤。領域、主要或次要標籤和科學審查狀態可疊加篩選。返回研究總覽會保留條件。
- 卡片直接進入既有 ARM 閱讀器，繼續可開啟原始 Evidence、Artifact 預覽和下載、時間線、Prompt Inspector 與自主修復紀錄。
- 八張卡片是八份真實 SRP v0.2.3，含七份前置調查、一份研究提案，合計 21 項 Evidence、6 份 Artifact。作者正式分類分布於四個 Research Area，與部分驗收 Brief 指定的領域不同。頁面從 Research Overview 讀取實際分類。八份均為私人、已封存、待科學審查，現有資料沒有次要標籤。

## E／M 接入邊界及科研品質待審

卡片資訊由既有 SRP、Research Overview、Contribution、Evidence 及 Artifact Manifest 投影。授權資料帶研究與 Revision 識別，可作為未來接入 E 與 M 的查找鍵。科學審查狀態目前來自正式 SRP。E 尚未回傳評分及審查結果，M 尚未回傳知識准入，畫面對這些缺項維持省略。

人工初步觀察到研究深度與價值仍有改善空間。縮短的 Prompt 可能減少科研查證、深入探索或寫作引導，這是待 E 審查驗證的假說。本輪的 Prompt Design & Review 結論是無 Prompt 變更，沿用既有模組及版本。Core、Exchange、研究預算及 Author Schema 均沿用。E 回傳後再判斷調整模型、科研引導、研究工具或預算。

## 驗收與回滾

Browser 回歸使用真實封存資料，覆蓋 1440×1000 與 390×844、八張卡片、搜尋與篩選、空結果與清除、返回後的條件還原、八章 ARM、匿名 403、Evidence、6 份附件的預覽及下載 SHA-256、Prompt Inspector 與局部修復。美感與閱讀節奏保留人工驗收。執行結果與截圖存於 Git 忽略的私人研究目錄。

本輪未呼叫模型。既有資料版本及回滾標籤保留。上個介面使用 `scholar-goal-checkpoint-07`（`218a4a7b626aff8808bc9ce77a6ebe88cd4143e9`），可從獨立 checkout 還原並以既有本機備份啟動。

[版本保護與回滾指令](SCHOLAR_GOAL_ROLLBACK.md) · [瀏覽器測試](../scripts/audit_scholar_library.cjs) · [私人回歸紀錄](../runs/scholar-architecture-goal/library-browser-verification.json)
