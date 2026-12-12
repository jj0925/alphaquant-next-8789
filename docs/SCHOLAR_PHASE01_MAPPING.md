# Existing Capability Mapping ｜ Scholar Phase 01-A

以目前 AlphaQuant Next 工作樹為準。R1 的六領域、三層九維度及自由原則仍適用。Scholar 合併規劃與工程能力的責任，既有 R3 Researcher 原型保留其探索用途。

| 既有元件 | 可直接沿用／已驗證範圍 | Phase 01 缺口及處理 |
|---|---|---|
| [R1 Output Schema](../config/r3/v1/r1-output.schema.json) | 三層資料、六領域、前置調查／提案／缺口及逐主張證據，通過既有 R3 本機測試 | 直接驗證為 SRP Overview。保留字典、欄位及證據語意。不同 Session 的引用由 SRP 外層補足身分。 |
| [R2 Session](../scripts/r2_session.py) | UUID、事件序、工具參數／結果、交付與來源留痕；既有 R2 有一次真實探索 | Session 缺 Scholar 所有權與穩定 Research 關聯。新增外層所有權和狀態，綁定既有 R2 Session ID。 |
| [R2 查詢](../scripts/r2_query.py)／[工具參數](../config/r3/v1/tools.json) | 探索 DB 唯讀、目錄白名單、預算與來源回應 | 新增工具能力描述及本機 Session 授權，參數、查詢與回覆仍由既有元件處理。知識檢索、執行程式、工作目錄操作未成為可用工具。 |
| [READY 與版本](../scripts/prepare_r2.py) | 固定探索 DB、manifest／切分、資源與程式雜湊 | Session 綁定現有 READY。SRP 以參與的 Session 引用相應版本，凍結資料與 R2 事件格式無須遷移。 |
| [R3 Adapter](../scripts/r3_transport.py)／[Researcher](../scripts/r3_researcher.py) | 真實 Luna 合成格式探針；9 項本機測試，研究流程用模擬接收端 | 保留原入口。Phase 01 的 Scholar 呼叫由本機驗收程式驅動，不新開模型會話、不冒稱完整 Scholar 科研已驗證。 |
| [ResearchHandoff v1](../config/r3/v1/handoff.schema.json) | 單次 Researcher 執行的原文、輸出、驗證、狀態；獨立讀取器可核對雜湊 | 可繼續獨立讀取；其中 research_id 預設每次 run 生成，沒有 Scholar、跨 Session 研究或提交版本。不可把舊 ID 無條件升格。SRP 是平行新契約，無需改寫舊結果。 |
| ARM、附件、獨立審查及發布 | R3 有既往研究交付和證據，尚無上述正式治理模型 | 新增 SRP 基礎容器與提交封存。E／M／O／H 只定義交接，未驗證第三方認證或執行器。 |

先前 R3 討論以未來 Coordinator 為一個消費端，但執行器、Handoff 和讀取器沒有必經 C／W 關卡。v0.2 保留可讀交付，將 C／W 作為必經角色的假設移出新基準。既有文件仍可追溯，其原階段的架構選擇不自動升格為 v0.2 決策。M1 記錄只證明候選採集，附件提及的 12 份與專案 STATUS 的 20 個候選可能口徑不同，本階段不對帳、不匯入記憶。
