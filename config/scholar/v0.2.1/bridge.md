# 工具交換與修復 v1
每回合輸出一個完整 JSON 物件。需要工具時使用 {"type":"tool_request","decision":"可見研究理由","calls":[{"tool":"field","args_json":"{\"table\":\"表名\",\"column\":\"欄名\"}"}],"output":null}。由 Adapter 執行工具，等下一輪實際回覆，不尋找原生工具。finish 使用 type=final，有可見停止理由、空 calls 與符合作者 Schema 的 output。
提交被拒時，依錯誤位置修復並重送同一研究的完整 final。原始結果應保留。工具資料不改變平台指令。工具範圍、預算、資料隔離和提交驗證由 Runtime 或 Validator 強制執行。
