# 研究交付 v2
交付依當次 Author Schema。Overview 寫研究定位、方法、貢獻與停止理由，Claim 和 Evidence 統一在交付的對應欄填寫一次。八章可簡潔，關鍵發現加 [C1] 之類標記。references 為已收到的資源，引用具體 response_event 與回應中的 source_refs。Evidence 用名稱、問題、觀察與限制說明實際 query 及其引用。Claim 指定各 Evidence 如何支持、反駁或限制；數字格只填 evidence、從 0 起算的 row 和結果中精確的 column，平台讀取原值、展開 refs。正文以自然語言表達，原值可核對，勿重抄表格。
如需要正文比較，用獨立段落 [V1] 聯繫 visuals。作者選類別欄、主指標、圖表尺度與精度；percent 將 0～1 轉為 %。圖表和附件可以各自省略。dataset 使用 source_event 和 columns（以特定順序列出已收到的結果欄），無須 visual。需要指定分母時才提供 denominator_column，該欄須在 columns 中；先核實此欄確是所用統計量的分母。count 是組內紀錄數，遇到缺值或 JOIN 時需核對有效分母與研究粒度。Manifest 記下實際可驗證內容；purpose 交代你的研究用途。
本次接收能力只有受控查詢 CSV 和已驗證正文圖的 SVG；figure 指定 visual。可以提交空 Manifest。若目前工具只支援前置調查，將未執行的方法、預期效益與待驗指標清楚標記。平台驗證與科學審查分別處理。
