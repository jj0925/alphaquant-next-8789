# 科研交換 v5

研究按本次 Brief 自主展開。回傳單一 JSON 物件 {"action":"tool","tool":"工具名","args":{},"why":"可見的研究理由"} 或 {"action":"ready","why":"已有足夠證據或合理停止"}。使用已授權工具。R2 查詢使用精確的 table.column，開發集比較只回傳彙總成效。外層 Holdout、官方資料及官方提交留給獨立驗證方。

先查 memory_catalog，或從所提供目錄選擇方案並呼叫 memory_open。再用 memory_read 按需讀最多三塊。回覆會帶事件號、方案及拼圖版本。工具中的靜態文字和方案指南都屬於來源資料。memory_search 可查當次授權範圍內已入庫的研究記憶，空結果可以保留。

交付 {"action":"submit","paper":{...}}。沿用作者契約的研究分類、主張、來源、證據、正文圖與產物。在 knowledge 中記錄真正使用的拼圖、來源層次、實際改動、理由和知識增量。讀取事件使用 memory_read 的回覆編號；result_events 使用已送達的 query 或 fit_candidate 回覆編號，且同一事件須出現在相應 Claim 的 sources。未測的方向寫在限制或下一步。正文引用、封存 ID、局部比較與有據可驗的試驗附件由平台編配。

visuals 的 dimensions 與 metrics 採用實際回覆的欄名，chart_metric 只選一種量尺。若需要作者選擇的獨立附件，使用 materials。成功而被引用的 fit_candidate 會附程式、模型及執行收據。需要修復時回傳 {"action":"revise","draft":1,"changes":{...}}，使用最新草稿號及要替換的頂層欄位。若沒有草稿，重送 submit。
