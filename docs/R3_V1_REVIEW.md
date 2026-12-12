# AlphaQuant Next ｜ R3 v1 第一階段人工審查

R3 v1 的本機入口、版本化指示、工具交換及 ResearchHandoff 已完成。9 項本機測試通過。CLI 合成探針呼叫 Luna 3 次，資料研究呼叫為 0。探針與本機測試分開記錄。

## A、B. Core Prompt 與實際首包

[Core Prompt 完整原文](../config/r3/v1/core.md) 是 researcher-core.v1。它只描述選題、研究自由、交付聚焦及證據紀律。[R1 語意原文](../config/r3/v1/r1.md) 說明六領域、交付類別與證據表示。

[完整 Prompt Preview](../runs/r3-v1/prompt-preview.md) 由實際組裝器讀取 READY 資源產生，含第一輪的互動狀態與預算。這份首包尚未送給 Luna。本機整合測試比對了測試 Session 的 Preview 與實際送給測試接收端的第一則 stdin，兩者逐位元相同。首包以節名和版本／雜湊標示 Core、R1 語意與輸出規格、R2.2 Brief、R2.3 Map、快照與資源、工具交換及預算。Brief、Map 也帶 R2.6 事件與來源。欄位、查詢回應和錯誤在取得後加到互動紀錄。

## C. Tool Schema 與轉接

[工具契約](../config/r3/v1/tools.json) 是 Adapter 的工具參數驗證與模型所見描述的共用來源。[交換 Schema](../config/r3/v1/exchange.schema.json) 定義以下兩種回覆。兩者的 decision 皆要有可見研究理由。

- tool_request 使用非空 calls 和 null output。calls 的每項是 tool 及 args_json。args_json 是 JSON 物件的字串，讓 CLI 外層 Schema 可固定，內層參數由共用工具契約驗證。核對整批工具名稱、參數、目錄範圍、查詢可編譯性及預算後才執行。批次驗證是事前的全批門檻。通過後的各 R2 呼叫仍可能各自回執行錯誤。
- final 使用空 calls 和 R1 output。模型只填研究交付。執行器填識別、完成狀態、來源查核和原始回覆定位。R2 工具回傳仍沿用 v1 envelope。

[探針原始紀錄](../runs/r3-v1/schema-probe.json) 留有 3 次合成請求、全部模型可見回覆、診斷及 CLI 收據。使用 Codex CLI 0.167.0-alpha.3.2 及實際指定 gpt-6-luna／medium。首個 tool_request 探針回傳 final 加空內容，未通過；final 探針通過；接著明確描述文字橋接後，tool_request 探針通過。此版以匹配 CLI 版本、請求配置及 Schema 雜湊的雙分支證據選用結構化模式。缺少匹配通過紀錄時明確選用文字模式，兩條路同樣經本機驗證。服務端未提供獨立生效配置證明。

警告、額度、逾時、傳輸失敗、原生工具項目與格式拒絕有不同事件或原因。每次傳輸保留 CLI 可見回覆、命令、診斷與收據，格式拒絕額外保留解析原因。模型只接觸文字橋接和回傳的 R2 結果。雙分支能力探針只驗證合成格式，尚未驗證 R3 長上下文和多輪回覆的穩定度。

## D. R1 交付及 ResearchHandoff

[R1 Output Schema](../config/r3/v1/r1-output.schema.json) 含 positioning、content、lifecycle 三層。主領域可空並說明，輔助領域可空。研究提案、前置調查、研究缺口共用結構。執行過的方法和下一步分欄。負結果使用主張的 not_supported 或 inconclusive 狀態，執行狀態由平台另行判定。沒有提供跨研究對象時，非空 relations 會被標為無法認證。

[ResearchHandoff v1 完整 Schema](../config/r3/v1/handoff.schema.json) 保存研究與 Session ID、工具及 Prompt 契約身分、資料與資源版本、研究問題、交付類別、執行狀態和停止原因。完整三層輸出、原始回覆、證據事件與驗證結果各有可定位的欄位。輸出及原始回覆參照含 SHA-256，原文另帶事件編號。已交付仍待人工審查，執行完成與證據是否充分各自呈現。

以下範例由測試接收端產生，查詢使用真實 r21-v1。 [完整 Handoff 範例](../runs/r3-v1/acceptance/f976b7254cda459795e78375b5ad35a4/9f659e15495a493a8ff4d626e0f9b4f7/handoff.json) · [完整 R1 交付範例](../runs/r3-v1/acceptance/f976b7254cda459795e78375b5ad35a4/9f659e15495a493a8ff4d626e0f9b4f7/r1-output.json) · [原始測試回覆](../runs/r3-v1/acceptance/f976b7254cda459795e78375b5ad35a4/9f659e15495a493a8ff4d626e0f9b4f7/model-original.txt) · [測試事件回放](../runs/r3-v1/acceptance/f976b7254cda459795e78375b5ad35a4/9f659e15495a493a8ff4d626e0f9b4f7/replay.json)

## E. 本機驗收

| 測試 | 實測結果 |
|---|---|
| 首次工具交換與警告 | 匯入首次回放，重現模型誤以為需要原生工具的證據；新首包明確交代執行方式。用舊警告項目測得完成回覆可保留診斷。原生操作項目、額度、傳輸錯誤與逾時各走對應分支。 |
| 格式與原文 | 重播真正的尾端多字元回覆，另測截斷、重複鍵、非法分支、非有限數值。拒絕、原文保存及一次修復可查。 |
| 工具批次及隔離 | 一筆合法 query 加上一筆隔離表請求時，整批未呼叫任何研究工具。R2 入口與新 Adapter 均拒絕 test、holdout、operator 路徑、read_csv 和 ATTACH 類請求。凍結 DB 及 manifest 雜湊仍吻合。 |
| R1 語意及完成狀態 | 三種交付通過契約檢查。負結果完成且可核對。注入中斷產生 incomplete，R3 verify 回 not_completed，退出碼 2。 |
| 證據 | 使用真實 R2 聚合，重算直接值和二組差值。不存在事件、錯誤引用、未交付與篡改數字均被辨識。未知公式標不足。 |
| 組裝與消費端 | 代入合成背景，首包動態內容改變，Core 逐字相同。獨立讀取程式驗證 Handoff 結構、輸出與原文雜湊及狀態。 |

[完整測試輸出](../runs/r3-v1/acceptance/f976b7254cda459795e78375b5ad35a4/tests.txt)。真實 R2 資料查詢由測試指令安排，這些事件保留 simulation 身分及單獨的 SQLite。R3 的 verify 明示未完成；舊 R2 CLI 及歷史事件格式沿用既有版本。

自動證據驗證涵蓋來源、交付、結果格及特定算式。可算 direct、ratio、percent、difference、percentage_point_difference；引用順序、原值和精度可重核。其他算式需人工核對。它也不判定未結構化文字中所有數字及論述是否科學合理。此版只在 Home Credit r21-v1 驗收查詢，替換背景測試驗證組裝彈性，另一份實際資料庫接入仍待驗證。

## F. 元件與修改點

| 元件 | 路徑與版本 |
|---|---|
| Core 與語意 | [config/r3/v1/core.md](../config/r3/v1/core.md)、[config/r3/v1/r1.md](../config/r3/v1/r1.md)。調整指示時重出 Preview，查閱雜湊。 |
| Tool 與 Output 契約 | config/r3/v1 下的 JSON。修改交換或輸出時同步核對三份 Schema 的內嵌輸出形狀，重跑測試與合成探針。 |
| Researcher v1 | [scripts/r3_researcher.py](../scripts/r3_researcher.py) 組裝、研究迴圈、紀錄與匯出。 |
| Adapter 及驗證 | [scripts/r3_transport.py](../scripts/r3_transport.py)、[scripts/r3_contract.py](../scripts/r3_contract.py)。R2 Session、查詢與凍結資源 API 由原模組提供。 |
| 驗收與交接 | [scripts/probe_r3_schema.py](../scripts/probe_r3_schema.py)、[scripts/audit_r3.py](../scripts/audit_r3.py)、[scripts/read_research_handoff.py](../scripts/read_research_handoff.py)。新增依賴釘選於 config/requirements-r3.txt。 |

重做本機驗收：

```powershell
.\.venv\Scripts\python -m pip install -r config/requirements-r3.txt
.\.venv\Scripts\python scripts/r3_researcher.py preview
.\.venv\Scripts\python scripts/audit_r3.py
```

## G. 方案審查後的真實測試

先審核首包是否過長，以及研究主張的引用格式是否便於 Luna 使用。審查通過後，用同版入口開一個新 Model Session。首輪提供 Brief 與 Map，觀察 Luna 是否在無人工澄清時自行提出合法請求。至少要有一筆真實的模型自選查詢，並保存回傳及完成收據。看它收到第一批資料後是追加調查、修正方向，或交代合理停止理由。最後核對 R1 三層、逐格證據、可重算數字及 Handoff。保留任何格式重送、額度事件或中斷。是否值得接入其他研究模組留給後續人工驗收。
