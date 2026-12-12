# R2 整體驗收 ｜ Home Credit r21-v1

狀態：本機資訊工具及測試交付鏈已完成；首次真實探索待人工決定。資料採用已驗收快照。研究資料、環境報告與事件資料庫均位於 Git 忽略的本機目錄。

## 操作及介面

從 AlphaQuant Next 根目錄執行（PowerShell）。

```powershell
.\.venv\Scripts\python scripts/prepare_r2.py
.\.venv\Scripts\python scripts/r2_session.py tool map
.\.venv\Scripts\python scripts/r2_session.py tool query '{"table":"bureau","parent":true,"group":["application_train.TARGET"],"metrics":[["count"],["distinct","application_train.SK_ID_CURR"]]}'
.\.venv\Scripts\python scripts/r2_session.py replay adbf75e688bf447b90ec4500e7eb42b2
.\.venv\Scripts\python scripts/r2_session.py verify adbf75e688bf447b90ec4500e7eb42b2
```

- prepare_r2.py 是操作者命令，接受 --csv、--zip、--env。預設凍結 DB 與 manifest 先比對此輪釘選的 SHA-256，再比對 split、10 個 CSV 與 ZIP 成員，重建 metadata、複製簡報及範圍卡、跑真實 count。暫存產物驗完才發布 environment.json。重新驗證時先撤掉 READY，鎖避免兩個準備程序同時寫入。相同版本重跑仍核對來源。報告提供程式、資源、來源身分與檢查項目。本命令以已驗收 r21-v1 作為輸入；若快照缺失，應依 R2.1 程序處理。
- 整合入口保留 v1 envelope 及 brief、map、table、field、gaps，另增加 query。原獨立 R2.3 CLI 仍只列 metadata 工具。工具 CLI 每次開一個本機測試 Session；多輪測試重用同一個 Python Session 物件。
- query 的 table 指定基礎表。parent=true 表示依目錄全部關聯鍵 INNER JOIN 一個直接父表。select 與 group／metrics 擇一；欄名一律限定表名。metrics 支援 count、distinct、avg、sum；where 為 [欄名, 比較符, 值] 的 AND 清單。數值條件、avg 與 sum 強制數值轉型，轉型失敗回錯。沒有任意 SQL、函式或自訂 JOIN 條件入口。
- 每類清單最多 8 項，請求上限 8 KiB。結果預設 50 列、最多 200 列，序列化後上限 32 KiB，超過會回傳 truncated。DuckDB 使用唯讀連線、關閉外部存取、2 執行緒、256 MB 引擎記憶體限制與 5 秒查詢中斷。時限針對執行查詢，不包含整個 CLI 啟動。未排序的逐列投影只應視為有限取樣。工具入口限制不構成作業系統沙箱。
- Session.call 保存完整參數與原回應；initial 將選定回應組成可重播的初始訊息；delivery 另存完整交付內容、狀態與收據。model 模式的 acknowledged 需要傳輸端給收據。observe 對事件、來源與指定結果格驗證引用；replay 顯示事件原文，verify 依觀察當時已存在的歷史重算。資料庫逐事件提交；中斷可能留下已有請求但無回應的未完成 Session。本機檔案由操作者控制，未提供防竄改簽章。純文字任意語意及模型內部理解無法由這個檢查器認證。

## 實際結果

| TARGET | 探索申請 | 有 bureau 的不同申請 ID | bureau 信用紀錄 |
|---|---:|---:|---:|
| 0 | 226,148 | 194,574 | 1,082,470 |
| 1 | 19,860 | 16,262 | 91,717 |

獨立核對使用標準函式庫 csv 掃描官方 application_train、bureau，再以已驗收的切分成員、Counter 及 set 計數。相同的是切分，查詢與計數實作獨立。合計 35,172 筆探索申請無可見 bureau 紀錄；以 JOIN 後筆數作為申請分母會重複計算。

- R2.4：真實單表分組、標籤條件、逐列投影、父表關聯、去重、截斷及錯誤回傳通過。固定資料上的負向測試涵蓋寫入／ATTACH 輸入、外部表、封存 test、未知欄位及過大 limit。用較小的時間與位元組上限觸發失敗分支，限制的正式設定如上。
- R2.5：從空產物位置準備成功；同輸入重跑辨識為相同版本。缺 CSV、被更動的真實來源替代檔、注入 KeyboardInterrupt，均撤銷先前 READY 並記錄失敗。中斷測試為程式層注入，未驗證斷電。未啟動服務。
- R2.6：測試 Session 有 54 個事件，0 次模型呼叫。初始內容先記為提供，再記錄測試接收；僅提供時引用驗證回 delivery_unconfirmed。工具查詢結果、截斷、失敗、測試介入與最後引用均可重播。最後觀察的結構化數字重核通過；變造數值、無效來源、無效事件分別回 numeric_mismatch、unknown_source、unknown_event。人工介入事件是測試案例。
- 整合證據：runs/r2-acceptance.json、runs/r2-sessions.sqlite3、data/environments/home-credit/environment.json。獨立重跑使用 scripts/audit_r2.py。簡報調查及完整原文見 [R2.2 人工審查](R22_BRIEF_REVIEW.md)。

待審：是否採認這個查詢範圍和引用粒度；首次接 Luna 時，需取得真實模型／思考等級與交付證據，並限制模型可用工具。此次工程測試沒有產生真實模型的研究構想。
