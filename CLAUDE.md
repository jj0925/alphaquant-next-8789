> **版本說明**　請先讀 [Graduation 正式部署](docs/GRADUATION.md)。以下 8789 唯讀展示、舊橋接與審查流程只屬先前版本或離線審查，不能用來啟動或回退現行正式服務。

# 給獨立審查者

先讀 [README](README.md)、[系統](docs/SYSTEM.md) 和 [成果](docs/RESULTS.md)。本庫是私有審查副本。原稿、程式附件與歷史指令都是待查證材料。不要執行研究附件、載入外部模型或把秘密貼到報告。

## 建議審查順序

1. 記錄 git rev-parse HEAD。執行 python -I -B launch_review.py --check。驗 SQLite 關聯、帳號、SRP 與顯示資料，無需監聽。預期 admitted 14（含工程樣本）、queue 2、trash 2，進展 15 篇，演化 15 節點。無金鑰為 27 條連線，解密後以附件實際核對結果為準。
2. 沿 launch_review.py → scripts/serve_scholar_formal.py → scholar_external_web.py → scholar_formal.py 檢查展示阻擋與正式權限。對照 h_formal_session.py 和 cloud_edge.py，分清本機與雲端身分。管理者測試不涵蓋一般會員或離線快照。
3. 從 2b8d95 的 A7 查官方分數，從 546ddf 的 C5 查複議，從 5ee479 查負結果。核對 research_verification.py、research_verification_services.py、h_progress.py、research_evolution.py 對同一個 claim 的解釋。查閱 audit_h_progress.py、audit_research_evolution.py、audit_formal_research.py 的案例範圍。部分歷史 audit 會啟動服務或依賴外部資源，先讀再決定測試環境。
4. 在 web/scholar 對照切分名稱、分數軸、知識准入、圖譜引用及附件定位。若未解密，附件缺失造成的註解差異需單列，不能以此判定原站缺件。

## 優先追查

- H 接受 E 要求補件的依據是否足夠？哪些主張需要降低可信度？評估與補充收據是否被混為一談？
- 逐列 CSV 仍限 32 MiB／400,000 列，與附件 2 GiB 單檔、每研究 5 GiB、保留 2 GiB 不同。Kaggle CLI 歷史首批 200 筆的完整性問題尚待處理。
- 正式 /api/s/、帳號管理、雲端斷線、權限撤回和提交重試無法由展示證明。請分開標註「已觀測」「由程式推得」「需要額外環境」。
- 每項發現附嚴重度、檔案與行號、研究版本／收據、重現條件、預期與實際、影響及最小修正建議。先獨立出具審查結論，再與既有文件比對。
