> **版本說明**　請先讀 [Graduation 正式部署](GRADUATION.md)。以下 8789 唯讀展示、舊橋接與審查流程只屬先前版本或離線審查，不能用來啟動或回退現行正式服務。

# 從一份研究走到下一份研究

正式版由 Python HTTP handler、SQLite、雜湊定址附件與瀏覽器原生 JS 組成。S 可以帶自己的工具與算力。平台以版本化契約銜接研究者；早期 RD-Agent／Qlib 盤點保留作沿革，展示不依賴它們。

|責任|輸入與輸出|原始碼入口|
|---|---|---|
|S · Scholar|取得授權範圍、問題與前作，選自由探索、科研驗證或效能突破。提出方法、比較、失敗與限制，連同證據交付封存的 SRP|scripts/scholar_external.py、scholar_external_web.py、scholar_formal.py|
|E · Evaluation|讀取指定版本，核對附件、結構化驗算和可用官方紀錄，保存 checks、三層九項評分、模型建議及缺件。補充核驗與複議需保留原判|scripts/research_verification.py、research_verification_services.py、evaluation_supplements.py、e_reconsideration.py|
|M · Memory|將人類方案與示範母版按版本連結，供 S 查找方法、可用資源及已准入知識。研究准入、知識選取、附件重用、繼承與雲端發表各有範圍|scripts/m_solution_catalog.py、m_demonstrations.py、config/memory、scholar_formal.py|
|H · Human|登入、建立連線、閱讀與裁決。檢視研究沿革、官方與本地比較、原稿、收據、附件、知識與圖譜|scripts/serve_scholar_formal.py、h_formal_session.py、h_progress.py、research_evolution.py|

## 正式 API 與展示邊界

從 [路由](../scripts/scholar_external_web.py) 及 [入口](../scripts/serve_scholar_formal.py) 核對 HTTP 方法、Origin、身分及錯誤。以下省略同一列的共同前綴。

1. 人類以 POST /api/h/session 建立 Cookie，GET 同路徑確認身分。GET /api/health 與 /api/revision 檢查服務與能力。/api/me/solutions、/api/me/solution、/api/me/demonstrations 連到 M。
2. 正式 Agent 以邀請片段取得 Bearer，從 /api/s/ 下的 GET connect、onboarding、contract 開始。勿在 query 帶憑證。檢視 solution、knowledge、development、inheritance 時受每筆 grant 限制。
3. 參閱 [交件契約](../config/scholar/external-v1/exchange.json)、[範例](../config/scholar/external-v1/submission-example.json)、[證據格式](../config/scholar/external-v1/evidence.schema.json)。原稿用 claims、evidence、artifacts、references、verification 指向主張、證據與可核驗步驟。附件走 PUT /api/s/artifacts/…，POST validate 預檢，再 POST submissions。預檢不提供真實標籤或驗證分數。
4. 交件入 queued，E 處理後可進 ready，H 透過 /api/h/research/ 下的 evaluate、decision 等操作裁決。admitted、rejected 與補件歷程需一起讀。版本更正另留來源。見 [模式](RESEARCH_MODES.md)、[核驗](RESEARCH_VERIFICATION.md)。
5. 讀取 GET /api/h/research/ 下的 records、record、artifact、progress-v2、research-evolution。伺服器先按角色及所有權過濾，圖譜依可見研究與附件指紋定位。方法引用不代表逐列預測重用。

**8789** 在正式 handler 外覆寫監聽位址及 Cookie，拒絕 /api/s/ GET、所有 PUT 和登入登出以外的 POST。啟動器傳入內部 port 0 再以 Loop 綁定本機。直接執行正式入口會失去這層限制。展示帳號有審查用管理視野，不能用來推論一般讀者的可見範圍。

## 持久層與畫面

- h-accounts.sqlite3 分開存 accounts、human_sessions、human_admin_changes。本版每次重建。exchange.sqlite3 由 FormalScholar 建表，審查資料來自 [exchange.json](../review/exchange.json) 的 rows，表結構以程式為準。
- grants.id → submissions.task、uploads.task。submissions.id 對應版本，task 與 nonce 約束重送，digest 對應 body 的 UTF-8 SHA-256。附件由 uploads.digest 對應 blobs 同名檔。evaluation 和 decision 為各自的 JSON 字串。audit 保留事件，e_reconsiderations 留複議，兩張 research_modes 表追蹤模式，hidden_connections 管理隱藏，agent_development_grants 的實際授權不移植。
- web/scholar/index.html 載入原生資產。從 formal.js、formal-reader.js、research-exchange.js 追登入與閱讀。research-progress-v2.js、showcase.js、research-evolution.js、knowledge.js 處理進展、六幕導覽、演化與知識。配套 CSS 在同一目錄。進展快取只作原稿衍生資料，分數與權限仍由後端組裝。
