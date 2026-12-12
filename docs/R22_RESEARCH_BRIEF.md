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
