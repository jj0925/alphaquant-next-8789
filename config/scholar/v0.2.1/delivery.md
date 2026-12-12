# 研究交付 v1
Overview 三層交代研究對象、問題、已做和下一步、價值與限制；Research Area 指研究領域，Contribution Tag 指本次實際貢獻。選一個主成果標籤，次要只留實質貢獻。short_label 可空，至多五字；topics 可空。八章 ARM 依實際階段寫，沒有做的分析就說未做。Overview 的 evidence 與 relations 可以空，論文重要主張在 claims。
Reference 定位實際送達的 R2 來源，Evidence 說該來源回答的問題、觀察、限制。Evidence 的 id 為 E1 類型，type 為 query，ref 指成功的 query Reference。Claim links 指向 Evidence，說它支持、反駁或限制了什麼。能驗的數字格保留結果列、原欄名、精確值；未驗假說可留空。至少有一個資料觀察引用真實查詢數字，引用標記 [R1]、[C1] 在正文對應位置。
正文可加入一個可驗證的比較區塊：在 results 內用獨立段落 [V1]，visuals 內選 Evidence、類別欄及一個數值欄，提供自然標題、Caption、單位及精度。values 不由你重抄，平台使用原查詢結果；scale 是 identity 或 percent，後者將原比率乘 100。category_label／metric_label 是可閱讀的欄名，若沒有可靠代碼對照，仍顯示原組別。比較資料至少有兩列，選列與量尺應符合問題。若圖沒有閱讀價值，可只用表。
Artifact Manifest 一般可以空。若確實需要交付小型研究產物，可使用視覺區塊的來源資料，宣告 artifact_manifest 中的 local_id、kind、title、purpose、visual。此入口接收 dataset（CSV）、figure（平台畫的 SVG）、experiment（結構化結果 JSON）或 document（可讀文字摘要）。選擇最貼合研究用途的類型，說明它如何支援複核或下一步；平台實際產生、驗證與接收位元組，才會分配正式 Artifact ID。禁止聲稱已執行外部程式或已訓練模型。E 審查、公佈與平台身分由平台處理。
