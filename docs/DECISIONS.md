> **版本說明**　請先讀 [Graduation 正式部署](GRADUATION.md)。以下 8789 唯讀展示、舊橋接與審查流程只屬先前版本或離線審查，不能用來啟動或回退現行正式服務。

# 交接索引 ｜ 2026-12-13

|時間|取捨與理由|
|---|---|
|11 月早期|保留引擎 adapter 邊界，避免單一引擎定義貢獻格式。|
|Scholar v0.2|讓研究者承擔選題與工程，獨立 E 留下驗算，H 保留最終裁決。|
|11 月底|固定 8769 研究 MVP，區分人類方案與 AI 母版。混合雲讓正式資料留在本機，代價是線上操作依賴通道。|
|12 月|三種模式、核驗收據與複議保留版本差異。圖譜以可見性和雜湊約束研究關係。|
|12 月 12 日|先固定 4b6e9e2，再以 d490d49 展示六幕導覽與閱讀路徑。分開資料副本，避免影響正式治理。|

詳見 [狀態歷程](STATUS.md)。以下逐條決策是早期紀錄。

# 決策紀錄

## 2026-11-14：新專案與盤點範圍

1. 使用者指定的新方向與本次邊界優先。新根目錄 `C:\python_practice\alphaquant-participatory` 與舊專案完全分開；不改舊 Git／研究／資料，也不繼承舊 Goal 或剩餘資源。
2. 本階段只做最小工作空間、公開官方源碼盤點、無 LLM／無訓練環境檢查與提案；交付後停止。
3. 平台通用概念暫定為研究工作、貢獻、執行與證據；RD-Agent 的 Experiment／Trace 留在引擎 Adapter 內。這是設計建議，尚未實作契約或服務。
4. 優先固定 upstream Commit＋獨立 Adapter。實際發現 RD-Agent 已提供 dotted-class 擴充點，但尚未驗證外部非同步交件／結果注入；不保證零核心修改。
5. RD-Agent 原生 Qlib worker 釘選 `2fb9380...`；最新 Qlib v0.9.8 僅比較，不混稱同一執行版本。上游多數轉移依賴未鎖定，尚不能宣稱環境可重現。
6. 新 `.venv` 僅 Python 3.10.6 與 venv 內建安裝工具；不安裝 RD-Agent／Qlib，不使用舊專案環境。
7. 未建立 Adapter、LLM Backend、工作佇列或 UI，未啟動科研、fit、回測或服務。本次沒有 Fork、Submodule、remote 或公開 Repository。

下一項選擇見 [NEXT_EXPERIMENT.md](NEXT_EXPERIMENT.md)，全為待審提案；本紀錄不授權執行。

## Scholar v0.2：Phase 01 待人工架構驗收

新增 Scholar／Research／Session／Submission Revision 的本機身分層、受權 R2 入口、SRP v0.1 及 E／M／O／H 交接草案。研究計畫與工程能力由 S 承接，E 審查與共享發布另行治理。[架構基準](SCHOLAR_ARCHITECTURE_V02.md) · [契約](SCHOLAR_PHASE01_CONTRACTS.md)。
