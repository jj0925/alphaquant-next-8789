# AlphaQuant Scholar｜Goal 版本保護與回滾

## 起始版本與隔離

| 還原點 | Commit | 本機識別 |
| --- | --- | --- |
| Slice 1.1／SRP v0.2.1 穩定基準 | `012274e5b517cef93cf51972dd0f27730914cd0e` | `scholar-slice11-stable` |
| Slice 1.2／SRP v0.2.2 起始提交 | `3724f61a6b59fef5b1f164af4314c205763561a9` | `scholar-slice12-pre-goal` |
| Goal 獨立開發 | 起自 Slice 1.2 | `codex/scholar-architecture-goal` |

原工作區保留在 `codex/project-bootstrap`。兩份已編輯文件、一份未追蹤 M 提案均複製原始位元組，另保存 Git index 和工作樹 patch。獨立還原點已驗證工作樹 patch 可套，並逐位元組確認三份原先工作文件。未提交內容沒有進入新分支。未追蹤資料、研究回放、資料庫、附件和資料快照沒有納入 Git。

## 保存內容與驗證

- 本機目錄 `C:\python_practice\alphaquant-next-local-backup-20261124` 撤銷上層 ACL 繼承，保留目前帳戶與 Windows SYSTEM 的兩筆存取規則。
- `scholar-rollback.bundle` 包含起始分支、兩個標籤與其歷史，已通過 `git bundle verify`。SHA-256 是 `376ccff1f9dae58cb189952ca4f1688c06bf74fdf2f87e6d6d3709e9689051ff`。
- `snapshot` 保存 1,911 個檔案，共 668,327,606 bytes，全部逐檔比對原始與備份 SHA-256。29 份 SQLite 通過 `PRAGMA integrity_check`。保留研究 SQLite、ARM Revision、附件 BLOB、原始模型回放、R2 資料及資源、Python 環境、個別本機資料及修改文件。臨時 bearer URL、常見憑證檔、可重建的 Node 套件與 Python 快取、重新解析連結排除。排除清單和全部雜湊在私有的 `manifest.json`。
- Git checkout 會把部分原本混用換行符的 R2 程式改為 LF，從而使 READY 的原始位元組雜湊不符。備份額外保存六份原始檔在 `frozen-r2-code`，另有逐檔雜湊。與 Git 內容比對後確認差別限於換行符；套回此備份後 R2 READY 驗證通過。
- 已讀取 Google Docs 的 S 設計。其 Google 修訂識別留於私有的 `s-design-receipt.json`；本 Goal 的契約偏離會另在報告明列。

## 已執行的還原演練

- **v0.2.1。** 從 bundle 建獨立 checkout，從備份還原環境、研究資料庫及快照。唯讀重算確認 246,008 筆、8 格正式引用及原始 Revision。Chrome 在 1440×1000 和 390×844 開啟八章 ARM、Evidence、8 輪研究過程與 Prompt，預覽並下載 478 bytes 的原始 CSV。下載雜湊與正式 Manifest 相符，匿名 API 403。紀錄在本機備份的 `rollback-live-verification.json`、`rollback-browser-verification.json`。
- **v0.2.2。** 從限制為三個 Git refs 的 bundle 還原，套回原先未提交的三份文件。獨立 Chrome 驗證正式狀態仍為未封存，能閱讀原作者草稿、20 個 UI 事件及 8 輪收據。紀錄在 `pre-goal-browser-verification.json`。
- 兩次演練只用獨立連接埠及複製後的本機資料，沒有啟動模型。原工作區與歷史 Revision 保留。

## CMD 復原指令

在全新的目錄操作。將下列 `%AQ_TARGET%` 指定成尚不存在的本機目錄。成功啟動後，應使用新生成的私人 review-url.txt。

```cmd
set "AQ_BACKUP=C:\python_practice\alphaquant-next-local-backup-20261124"
set "AQ_TARGET=C:\python_practice\alphaquant-rollback-v021"
git clone --no-checkout "%AQ_BACKUP%\scholar-rollback.bundle" "%AQ_TARGET%"
git -C "%AQ_TARGET%" switch --detach scholar-slice11-stable
robocopy "%AQ_BACKUP%\snapshot\.venv" "%AQ_TARGET%\.venv" /E
robocopy "%AQ_BACKUP%\snapshot\data" "%AQ_TARGET%\data" /E
robocopy "%AQ_BACKUP%\snapshot\runs\scholar-slice11" "%AQ_TARGET%\runs\scholar-slice11" /E
robocopy "%AQ_BACKUP%\frozen-r2-code\scripts" "%AQ_TARGET%\scripts" /E
cd /d "%AQ_TARGET%"
.venv\Scripts\python.exe scripts\serve_scholar_review.py --slice11 --port 18866
```

v0.2.2 復原可改用標籤 `scholar-slice12-pre-goal`、另複製 `runs\scholar-slice12`，並以 `--slice12 --port 18867` 啟動。若需起始未提交文件，將 snapshot 中三份文件還原到新的 checkout，或先用 `git apply --check` 核對 `working.patch`。Windows Robocopy 回傳 0～7 為成功或含附加資訊，8 以上需檢查。

新開發若出現退化，保留原分支和真實失敗紀錄，再以最後有效 Checkpoint 建立另一分支。穩定標籤維持原位，只有在工程、真實研究與人工驗收後才另行決定新的穩定版本。

## Goal 開發 Checkpoint

版本路徑為 scholar-slice11-stable → scholar-slice12-pre-goal → codex/scholar-architecture-goal。開發階段各自保存標籤。前兩個舊標籤是原 SHA，開發標籤另列在私人報告。

| 標籤 | 通過回歸的變更 |
| --- | --- |
| scholar-goal-checkpoint-00 | 起始版本保護及回滾證據 |
| scholar-goal-checkpoint-01 | 工具參數成對重播與 Renderer 列數 |
| scholar-goal-checkpoint-02 | 獨立驗證根因及依賴錯誤 |
| scholar-goal-checkpoint-03 | 緊湊 Author、正式 SRP 與中繼資料 Evidence |
| scholar-goal-checkpoint-04 | 研究、交付、局部修復及有限預算 |
| scholar-goal-checkpoint-05 | 六領域私人研究讀者 |
| scholar-goal-checkpoint-06 | Luna Medium 路徑、具體查詢及圖表回饋 |
| scholar-goal-checkpoint-07 | 八案實測交接及來源重驗 |

可用 git show-ref --tags 檢查完整 Commit。退化時，先把拒用的開發分支與私人診斷保留，再對有效 Checkpoint 建立全新分支或 worktree。新版本的程式、測試與結構契約可從開發 bundle 取回。其私人紀錄另存於本機受 ACL 保護的 post-goal，包含實際 Replay、草稿、附件 BLOB 及 SQLite，登入後才生成新網址。
