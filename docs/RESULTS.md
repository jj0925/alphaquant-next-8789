# Home Credit ｜ 從結果回查證據

2026-12-12 studio 凍結。指標為 ROC-AUC，以下按平台進展頁的官方晚交紀錄排列。來源為本機保存的收據，未向外部平台重查。Private 指 Kaggle 測試評分區段，與本機 holdout 不同。

|提交編號|Public|Private|核對入口|
|---|---:|---:|---|
|59097625|0.79934|0.79647|[四模型家族等權母版](../review/seed/official-score.json)|
|59169590|0.80193|0.79871|[既有收據](../review/verification-inputs.json)，九分支融合|
|59205880|0.80201|0.79914|同上，加入 XGBoost|
|59375600|0.80490|0.80118|d6f31c · recipe:V3|
|59385889|0.80521|0.80141|b46cc1 · recipe:official|
|59425344|0.80507|0.80191|1ce335 · [補充核驗](../review/seed/data/evaluations)|
|59480334|0.80532|0.80198|a0ceb8 · recipe:V4|
|59595386|0.80679|0.80352|546ddf · recipe:V5|
|59689212|0.80721|0.80383|2b8d95 · recipe:V6|

最高 Private 較母版高 0.00736，低於平台記錄的歷史冠軍 0.80570 達 0.00187。最後兩筆相差 0.00031，無法由這兩個點估計統計顯著性或拆出單一模型的貢獻。多輪選模與 holdout 重用也限制泛化推論。

## 實際走一次

在科研進展切換 Public／Private，開啟 [末輪論文](http://127.0.0.1:8789/?view=paper&id=2b8d958456eb4c0588b5ee30ffb8ec6b)。在 exchange.json 的 submissions.rows 以 id 找該版本，解析 body、evaluation、decision。比對 A7 的 sha256、recipe:V6 的候選與 [ledger](../review/seed/ledger) 同雜湊檔的 id、private、public。附件名稱可重複，應用版本、附件 ID 和 SHA-256 一起識別。解密時啟動器逐檔核對 [清單](../review/manifest.json)。

- 18 筆含 bdc8a7、e0000b 兩筆工程樣本。扣除後有 13 admitted、1 rejected、1 queued、1 ready。管理視角進展排除退回與工程樣本，顯示 15 篇。13 篇准入的 decision.knowledge 共選取 53 項，計數單位為版本內主張。
- **13 篇准入的 E 建議全為 request_material**。H 准入只證明人類接受該版本。請逐條查看 checks 與 decision.reason，勿稱全部通過獨立驗證。546ddf 的 C5 經複議仍缺同條件 R5F 基線，官方單點不能證明配對增量。
- 5ee479 記錄舊貸合約殘差的負結果，可沿原稿與 A1 回查開發和重用保留組差異。0b6f70 與 1ce335 另有 supplemental 檔。後加收據、作者聲明、E 評估與 H 決定分開保存。
- 檔案雜湊只驗內容，算術重算只驗所給資料。原始訓練、切分無洩漏、特徵取得時間及外部著作權仍要獨立查核。
