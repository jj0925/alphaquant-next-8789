# Scholar Slice 1.1 人工驗收

2026-11-24 · AlphaQuant Next · SRP v0.2.1 · 私人 Revision 1 · 待科學審查

一次新的真實研究已封存。Luna 自行選擇比較 Home Credit 的收入類別與付款困難標記，查閱兩項欄位說明、執行一次分組查詢，選擇交付一份研究 CSV。平台保存並核對了實際檔案。**這份 CSV 本身的欄位與作者用途說明有一處落差**，見下文。

## 人工操作

本機服務使用 127.0.0.1:8766。若服務已關閉，從專案目錄啟動，保留該終端機，再於另一個視窗開啟本次私人網址。每次啟動會更新網址。請直接讀檔開啟，避免複製網址到報告或 Git。

```powershell
Set-Location -LiteralPath 'C:\python_practice\alphaquant-next'
.\.venv\Scripts\python.exe scripts\serve_scholar_review.py --slice11
```

```powershell
Set-Location -LiteralPath 'C:\python_practice\alphaquant-next'
Start-Process ((Get-Content -LiteralPath 'runs/scholar-slice11/review-url.txt' -Raw).Trim())
```

1. 在「閱讀論文」展開「研究定位與方法」，查看主要成果標籤「探索與發現」、次要標籤「資料與工具」和前置調查的範圍與下一步。
2. 到「研究結果與證據」查閱正文的表與圖。點「查閱證據」看為什麼比較這些值，再展開技術詳情核對原查詢、資料快照、事件與未四捨五入的結果。點正文的具名引用也可循 Claim 查看 Evidence。
3. 在「科研產物」點「預覽實際內容」，查看從封存檔案解析的表格。可展開 CSV 原文、下載同一份檔案，或打開「來源與完整性」查看正式 Artifact ID、雜湊、大小及來源。
4. 在「研究過程」展開「Prompt 與模型配置」，讀 Prompt 模組全文、組裝順序及與 Slice 1 的差異。依序切換第 1、2、3、8 輪，查看初始背景、字典結果、聚合和修復後最終回合所送的 CLI 輸入及收據。三次退件保留在下方研究歷程。

本機 Chrome 驗收於 1440 × 1000 與 390 × 844 完成。瀏覽器核對八章、表圖、Evidence 展開、Esc 及焦點返回、逐輪輸入 SHA-256、CSV 預覽、實際下載 SHA-256、未授權取得 403 與窄螢幕無整頁水平溢出。人工可讀性留到本驗收點確認。[瀏覽器結果](../runs/scholar-slice11/browser-verification.json) · [行動版](../runs/scholar-slice11/reader-mobile.png) · [正文圖表](../runs/scholar-slice11/reader-visual.png) · [產物](../runs/scholar-slice11/reader-artifact.png) · [Prompt Inspector](../runs/scholar-slice11/reader-prompt.png)

## 真實研究與證據

| 項目 | 結果 |
| --- | --- |
| Session | `3052821672a04ea991319022124de713` |
| 私人 Revision ID | `2f0253cabb6443f3ab44a9dd00b35b6f` |
| Runtime | 配置 `gpt-6-luna`、`medium`，CLI 0.171.0-alpha.13，文字交換與本機驗證。服務端實際路由及推理等級無獨立證明。 |
| 互動 | 8 次完成的真實模型呼叫。模型要求 2 次欄位查閱及 1 次聚合，平台另準備初始 Brief／Map。 |
| 時間 | 台北時間 01:18～01:24 |
| 研究資料 | 凍結 `r21-v1` 探索組的 246,008 筆有標籤申請。 |
| 交付 | 八章原文、兩項觀察、八個可核對結果格、一組有來源的正文表圖、同一私人 Revision 的一項 CSV。 |

Luna 在第一次回覆選題後查閱 `NAME_INCOME_TYPE` 和 `TARGET`（事件 16、18），再提出按收入類別取平均與計數的查詢（請求 26、回覆 27，交付收據 31）。收到八組結果後，它決定在描述性比較停止，後續回合用於修復交付。沒有追問第二項統計，也未訓練或執行正式科研實驗。JSON 解析失敗兩次（32、39），另有三個有效格式但被拒絕的草稿（36、43、47），分別觸發正文引用、Overview 證據、圖表錨點和一次性產物門檻。第 8 輪由 Luna 自行修正並通過（51）。前次提交錯誤和本次錯誤均可從原始事件查閱，本輪未注入假錯誤。[實際模型回放](../runs/scholar-slice11/model-replay.json) · [草稿歷史](../runs/scholar-slice11/draft-history.json)

| 原始收入類別 | TARGET = 1 | 該組申請數 | 觀察比率 |
| --- | ---: | ---: | ---: |
| Working | 12,197 | 126,916 | 9.61% |
| Pensioner | 2,401 | 44,454 | 5.40% |
| Maternity leave | 2 | 4 | 50.00% |

上表為工程獨立重算節錄，完整八組見驗證檔。重算直接從唯讀探索 DuckDB 使用 COUNT、COUNT(TARGET)、SUM(TARGET) 得到分子與分母，逐組比對原查詢及正文表圖。八組皆無空白標籤。最高的比例之一來自僅 4 筆的組別，不能與十萬筆群組等量解讀。Luna 正確保留 TARGET 原始字典的 X／Y 未知條件，未主張因果、顯著性或外推。欄位查閱在真實紀錄可追查，作者只將聚合登錄為正式論文 Reference。仍有欄名、過長小數與自行貼上的 Markdown 表格，前端保留其原文並讓驗證表格成為主要閱讀入口。寫作改進屬部分達成。[原始 Revision](../runs/scholar-slice11/revision-v0.2.1.json) · [獨立驗證](../runs/scholar-slice11/live-verification.json)

## 研究產物驗收

- **作者選擇。** Luna 宣告 `dataset`，命名「收入類別 TARGET 聚合資料」，目的在支援比率複核與後續不確定性分析。生成範圍來自 Luna 交付的 V1 與 E1，平台依已送達的真實 R2 結果產生檔案位元組。
- **正式接收。** `A1.csv` 為 478 bytes，SHA-256 為 `1eb344d595adbb5180c62a75b3e4f4d9691c131da85740b470bfd5b206d918e9`。平台分配正式 Artifact ID `b5b87858833f4b75bbcd335a16cb02bb`，將實際 BLOB、正式 Manifest 和私人 Revision 存在同一 SQLite 交易。讀取依 Revision 與 Artifact ID，校驗大小與雜湊，瀏覽器實際下載再次核對。
- **追溯。** `Artifact → 正文 V1 → Evidence E1 → Reference R1 → Session 回覆 27／請求 26 → r21-v1`。正文的 C1 用 E1 支持比率觀察，C2 用同一份結果說明小分母的限制。Evidence ID 在該 Revision 內具名，跨研究可由 Revision 與 Evidence ID 定位。
- **範圍落差。** 封存 CSV 可複核八組比率，但當時的匯出器沒有帶上申請數，與作者聲稱的用途不完全一致。原始 Revision 和 CSV 保留原件。正文原生表格與原查詢確實包含筆數，UI 在產物旁指明這個差異。後續匯出器會保留同源 `source_count`（查詢具備 count 時），以本機測試驗證；此次正式封存未重新執行。這項測試完成了真實生成、正式接收、來源及權限鏈，作者所述分母用途僅部分驗收。
- **接收邊界。** 本機驗收只支援由已驗證比較資料產生的小型 CSV、SVG、JSON、文字。此次實際接收只有 CSV。完整上傳、多租戶託管、執行外部程式與大型 Artifact 生命週期尚無驗收。

## Modular Prompt Design & Review

下表連到完整模組原文。維護時可單獨修改其負責部分；每次發行應更新模組版本，保留 SHA-256、與上版的 diff 和實際執行收據。此次真正載入的內容以私人 [Prompt 快照及完整 diff](../runs/scholar-slice11/prompt-review.json) 為準，其中包含逐輪完整輸入、來源與雜湊、模組正文、組裝文字雜湊及收據，符合 UI 所呈現的內容。

| 模組與版本 | 載入及目的 | 實際驗證 |
| --- | --- | --- |
| [R3 Core v1](../config/r3/v1/core.md) | 沿用。共同的自主探索、研究問題與證據品質。 | 原檔雜湊 `f6825d2909bfde04c1ec0e14f654bc3df7b2896ebea5f5749e1e985b1321d90e`；新版初始輸入已載入，Luna 自行選題及停止。 |
| [查證與寫作 v1](../config/scholar/v0.2.1/writing.md) | 新增。寫作與使用欄名前的語意核對。 | Luna 主動查字典且保留 X／Y 未知；結果主文仍出現冗長精度。 |
| [研究交付 v1](../config/scholar/v0.2.1/delivery.md) | 新增。Research Overview、標籤、主張及證據、正文表圖與 Artifact。 | 真實私人版本有八章、分類與正式 CSV。部分草稿的標記不合規，最終成功。 |
| [工具交換與修復 v1](../config/scholar/v0.2.1/bridge.md) | 將舊集中式指引的交換部分獨立。 | 真實模型提出兩次有效工具批次，發生兩次格式錯誤，最後完成修復。 |
| [一次性驗收 Brief](../runs/scholar-slice11/acceptance-brief.json) | 本次 flags 明確開啟，僅限該 Run。要求新題及真實材料，不指定研究題目。實作上限定小型可畫圖的單類別聚合；這使首次產物可由所提供的安全工具驗收。 | 可從每輪實際 stdin 與檔案雜湊核對。有門檻的空 Manifest 被拒絕，關閉門檻的正常研究以空 Manifest 封存。 |

實際組裝順序為 Core、寫作、交付、交換、一次性 Brief、作者 Schema、R1 Schema、R2 Brief／Map、快照來源、工具客觀契約、預算邊界；其後逐輪附上已回覆工具結果、可見模型動作、錯誤與剩餘預算。平台授權、Validator 與預算先決定可執行範圍。Core 定義共同科研原則，其他模組補充寫作或交換，Brief 和回傳提供當次資料。作者 Schema 規範表達結構，工具與提交 Validator 強制權限、來源對應和數值一致性。此次是多項同時變動的整合，不能據此歸因單一 Prompt 的效果。

8 輪收據合計 330,512 input tokens（其中 162,560 cached）、16,493 output tokens。後段重送 Schema、草稿及原文使上下文成本上升。可先測試縮短重複的草稿歷史與去除重複表格指令，再決定是否動 Core。Inspector 使用當時實際送出的 CLI stdin，含可觀察的原始收據與雜湊，服務端額外注入無法觀察。對已知格式的敏感文字提供遮蔽；本次所匯出八輪均未觸發遮蔽。

## 工程範圍與回歸

| 切片 | 修改與驗收 |
| --- | --- |
| 1.1a | [模組組裝與 Runtime profile](../scripts/run_scholar_slice11.py) 增加獨立指引、分類與完整實際輸入的來源資料；[作者 Schema](../config/scholar/v0.2.1/author.schema.json) 保留九項成果分類詞彙與短標籤、主題，介面呈現 Overview 及分類。 |
| 1.1b | [SRP v0.2.1 驗證與接收](../scripts/srp_v021.py) 重用 v0.2 權限、引用及結果格檢查，驗證名為 Evidence 的資料查詢、Claim 關係和正文錨點。Evidence 技術資料藏在可展開區。 |
| 1.1c | [真實端到端稽核](../scripts/audit_scholar_slice11_live.py) 重算八組數值並核對封存、精度、實際產物、來源及產生器版本。[前端](../web/scholar/slice11.js) 呈現正文表圖、實體預覽及 Inspector；[本機服務](../scripts/serve_scholar_review.py) 提供授權讀取。整合以一次真實 Session 交付。 |

本機跑過 Scholar Phase 01（9）、R3（9）、舊 Slice 1（1）、Slice 1.1（2）測試，共 21 項。包含舊 SRP、R2 邊界、空 Manifest、一次性門檻、交易失敗不成立 Revision、非擁有者拒絕、篡改拒絕、後續 CSV 分母與字串欄安全。瀏覽器流程與獨立真實資料稽核另計。測試使用合成作者的項目和真實模型執行分開標記。凍結資料庫與 operator manifest SHA-256 仍符合既有釘選。新舊 SRP 並行，既有私有資料照原先版本保留。E 科學審查與 M 記憶尚未納入，人工驗收留在 Slice 1.1。

可離線重跑本機診斷，均不呼叫模型：

```powershell
.\.venv\Scripts\python.exe scripts\audit_scholar_phase01.py
.\.venv\Scripts\python.exe scripts\audit_r3.py
.\.venv\Scripts\python.exe scripts\audit_scholar_slice01.py
.\.venv\Scripts\python.exe scripts\audit_scholar_slice11.py
.\.venv\Scripts\python.exe scripts\audit_scholar_slice11_live.py
```

瀏覽器回歸需啟動上述私人服務，再用本機已安裝的 Node 執行 `scripts/audit_scholar_slice11_reader.cjs`。使用已安裝的 Playwright 時設定 `AQ_PLAYWRIGHT_MODULE` 為模組位置、`AQ_BROWSER` 為 Chrome 可執行檔位置。原始私人執行產物只在 Git 忽略的 `runs/scholar-slice11`。
