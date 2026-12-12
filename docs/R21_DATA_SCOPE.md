# R2.1 ｜ Home Credit 資料範圍卡

研究入口是 `data/r21-v1/explore/home_credit.duckdb`，共一張有標籤的申請表與六張歷史表。建置者持有的來源清單、切分成員與雜湊在同層 `operator/`。兩者均在 Git 忽略的本機資料目錄。

**版本與切分。** 固定種子 20261117。按 TARGET 分層，以 SHA-256(seed:SK_ID_CURR) 排序（同值以 ID 排序），每層前 floor(4N/5) 位進入探索組。官方 test 獨立隔離。此版本按申請 ID 切分，未驗證時間外推或跨申請的自然人身分。

**資料型態。** 為了串流處理大型 CSV 和核驗多表關聯，本輪在 Next 的 .venv 釘選 DuckDB 1.4.3。ID 與 TARGET 用整數；其餘欄位保留文字，空欄位作 NULL。計算金額或日期差值前須明確轉型，避免類別代碼被誤解成數值。

**歷史資料規則。** bureau、previous_application 直接依申請 ID 篩選。bureau_balance 經 bureau 找申請人；POS、信用卡與分期還款資料須同時滿足「有 previous_application 父列」與「父子申請 ID 一致」。找不到父列時優先計入缺父列；各排除原因互斥。缺父列描述的是這份來源資料的覆蓋範圍，不能推論該申請人沒有歷史活動。

**隔離邊界。** 探索資料庫只存通過篩選的實體表。提供的 reader 使用唯讀連線並關閉外部存取。具有本機檔案系統權限的人或程序仍可自行開啟其他檔案；本輪驗證的是資料副本及其讀取入口。

## 實際驗收（2026-11-17）

| 資料表 | 來源列 | 探索可見 | 保留組排除 | 官方 test 排除 | 缺父列排除 |
|---|---:|---:|---:|---:|---:|
| application_train | 307,511 | 246,008 | 61,503 | 0 | 0 |
| bureau | 1,716,428 | 1,174,187 | 291,138 | 251,103 | 0 |
| previous_application | 1,670,214 | 1,130,703 | 282,998 | 256,513 | 0 |
| bureau_balance | 27,299,925 | 11,793,194 | 2,908,418 | 9,478,129 | 3,120,184 |
| POS_CASH_balance | 10,001,358 | 6,598,027 | 1,653,727 | 1,409,043 | 340,561 |
| credit_card_balance | 3,840,312 | 1,884,154 | 470,839 | 402,503 | 1,082,816 |
| installments_payments | 13,605,401 | 8,458,109 | 2,114,112 | 1,782,354 | 1,250,826 |

- 官方 test 共 48,744 筆，與提交範例 ID 逐筆吻合，兩個檔案均未匯入探索庫。
- 獨立遍歷來源逐筆核對已發布的 ID 和 TARGET。探索／保留組：TARGET=0 為 226,148／56,538，TARGET=1 為 19,860／4,965。每一類別的探索人數皆符合向下取整的 80%。
- 全部 10 個本機檔案與本機 ZIP 對應成員的 SHA-256 一致。固定種子重算的成員映射完全相同；切分 CSV 的 SHA-256 為 `4e54e55206a8fe07796aa6a1b8c3588b2bcb44d74c893c22ed2ad05462f171f2`。此比對驗證本機兩份資料的一致性。
- 六張歷史表逐表核對來源列數與歸類總和，並從成品反查：越界申請人 0、可見子列缺父列 0、可見父子歸屬衝突 0。所有已配對的來源父子也通過歸屬一致性檢查。
- 唯讀入口實測：只列出預定七張表；建表遭唯讀模式拒絕；讀官方 test 或成員表均找不到；直接讀取真實 operator/split.csv 遭外部檔案存取限制拒絕。
- 首次完整建置在最後反查時遇到低效率的巢狀比對，主動中止。改為先篩選探索成員再等值連接後，從來源重建並通過上述驗收。

## 本機重做

在 AlphaQuant Next 根目錄執行。建置需全量掃描來源，輸出必須是新目錄；檢查完成後才將暫存快照移入目的地。已有快照可只執行最後一行，將路徑指向 r21-v1。

```powershell
$csvDir = 'C:\python_practice\alphaquant-commons\.alphaquant\home-credit-real-20261031\official-csv'
$sourceZip = 'C:\python_practice\alphaquant-commons\home-credit-default-risk.zip'
.\.venv\Scripts\python -m pip install -r config/requirements-r21.txt
.\.venv\Scripts\python scripts/build_home_credit.py --csv $csvDir --zip $sourceZip --out data/r21-rebuild
.\.venv\Scripts\python scripts/audit_home_credit_split.py --csv $csvDir --snapshot data/r21-rebuild
```
