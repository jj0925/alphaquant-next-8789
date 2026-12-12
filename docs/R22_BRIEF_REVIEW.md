# R2.2 簡報製作方式與人工審查

**製作方式。** 上一輪由墨水依當次指示閱讀官方資料後直接撰寫 Markdown。當時的寫檔操作是把定稿文字存入 docs/R22_RESEARCH_BRIEF.md。build_resource_catalog.py 只轉換字典與 schema；research_resources.respond 的 brief 分支從檔案讀取全文、計算文字雜湊並附來源。本輪準備命令複製檔案並記錄檔案雜湊。三者均不生成簡報段落。

**編輯責任。** 使用者指定「引用官方來源、區分已核驗事實／研究限制、需要人工核對的部分明列」。三段標題、例子、順序、中文轉述與取捨由墨水決定。選入能說清任務、標籤、資料粒度、可見範圍與證據缺口的資訊；獎金、日期、排行榜策略、模型選擇與預設研究題目未列入。這些是當次編輯判斷，沒有自動選文規則或逐句人工背書。

| 內容 | 本輪唯讀複核來源 | 性質及限制 |
|---|---|---|
| 主辦方、預測機率、評估方式 | [官方競賽 Description、Evaluation、Submission File](https://www.kaggle.com/competitions/home-credit-default-risk/overview/description) | 核對官方網頁的可讀索引內容。還款困難一詞結合標籤字典解釋。 |
| 一列申請貸款及歷史表粒度 | [官方資料說明](https://www.kaggle.com/competitions/home-credit-default-risk/data) | 表別和粒度有官方依據。「計算申請數須回到申請粒度」是依資料結構提出的方法判斷。 |
| TARGET | 本機官方字典第 2 號條目，application_{train&#124;test}.csv／TARGET | 實際讀取原列；付款困難有逾期條件，具體 X、Y 在該來源中未知。 |
| 各組數量、歷史排除、型態 | R2.1 範圍卡與已驗收快照 | 本機工程事實，並非競賽規則。排除可能影響覆蓋率，是限制說明。 |
| 研究方向、交付類型、本輪授權 | 使用者 R1／R2 指示 | 專案設計選擇。官方 AUC 不是研究提案的通過門檻。 |
| 資料時點、分享權限 | 人工核對清單；規則連結僅為入口 | 尚未逐欄驗證當時可得性，也未審定使用或分享權限。 |

上一輪曾讀到 Kaggle 官方頁面的索引文字、字典原列和範圍卡。本輪再次核對這三種來源。沒有封存官方網頁逐字快照。「本階段可閱讀資源與欄位定義」是 R2.2／R2.3 交付當時的範圍，現階段新增的 query 能力由整合工具地圖呈現。

**更新責任。** 切換資料集或任務，需人工重寫背景、來源、標籤語意、評估規則、研究限制與待核事項，並檢查內文數字。程式可以在支援對應資料集後重建 schema、字典對照、資源版本、雜湊與測試報告。現有建置器明確綁定 Home Credit，簡報數字不會隨資料自動刷新。

---

以下為現行簡報完整原文。

# Home Credit Default Risk 研究簡報

## 已核驗事實

Home Credit Group 提出的競賽任務，是根據申請與歷史信用資料預測還款困難。競賽要求對官方 test 的每個 SK_ID_CURR 提交 TARGET 的預測機率，以 ROC AUC 比較預測與觀察標籤。[官方競賽說明及 Evaluation](https://www.kaggle.com/competitions/home-credit-default-risk/overview/description)

申請表一列代表一筆申請貸款。其他表包含聯徵信用、歷史申請、每月帳戶狀態與分期付款紀錄；直接計算歷史表列數會得到紀錄數，計算申請數時需回到申請粒度。[官方資料說明](https://www.kaggle.com/competitions/home-credit-default-risk/data)

官方欄位字典將 TARGET=1 定義為在最初 Y 期中，至少有一期逾期超過 X 天；其餘為 0。原文保留 X、Y。可用 field application_train TARGET 查閱字典第 2 號條目。來源為 HomeCredit_columns_description.csv，版本可在欄位回應中核對。

## 本輪研究限制

凍結快照 r21-v1 提供 246,008 筆有標籤的探索組申請及六張可追溯歷史表。61,503 筆保留組與 48,744 筆官方 test 申請隔離。缺少父列的歷史明細已排除，因此查無明細可能反映資料覆蓋限制。除識別碼與 TARGET 以外的欄位以文字儲存，做數值分析需要根據語意轉型。[本機範圍卡](R21_DATA_SCOPE.md)

本階段可閱讀資源與欄位定義。研究方向開放；交付可是一個有依據的問題，也可以指出缺少哪項資訊。競賽指標提供背景，本輪沒有訓練、排名或提交成果。

## 需要人工核對

- 若研究需要具體逾期天數或期數，須取得可引用的 X、Y 定義，目前保留未知。
- 若研究需要主張某個歷史欄位在申請當時已可取得，須逐欄核對時間定義及資料可得性。
- 若需要對外分享資料或研究產物，須另核對適用的競賽規則與授權範圍。[官方規則入口](https://www.kaggle.com/competitions/home-credit-default-risk/rules)
