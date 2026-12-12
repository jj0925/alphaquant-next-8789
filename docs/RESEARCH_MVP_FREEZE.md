# AlphaQuant｜Research MVP 凍結與回復

| 項目 | 基準 |
| --- | --- |
| 版本 | **v0.2.0 Research MVP**，Git 註解 Tag **`v0.2.0-research-mvp`**。沿用既有 v0.2 大版本，保留 S v0.2.4、M v0.2.1 等模組版本。 |
| 程式 Commit | `8ba7538d51397466a76292566a8b53bc3fdf9493`。8769 與 Azure 的 20 個主要 HTML／JS／CSS 路徑逐檔比對一致。 |
| 主資料備份 | `C:/python_practice/aq-mvp-freeze-20261130/backup`。`manifest.json` 記錄 794 個受管檔案、1,684,025,724 bytes（約 1.57 GiB）及 SHA-256。 |
| 畫面 | `C:/python_practice/aq-mvp-freeze-20261130/ui-baseline` 存 40 張合成資料基準及圖片收據。`reference` 存 8769、Azure 公開入口與既有 P13 正式畫面。 |
| 既有未提交工作 | 凍結前有 2 筆已追蹤修改與 12 筆未追蹤檔案，包含 STATUS、舊 UI audit 和歷史報告。原工作區保留，另逐筆備份至 `backup/working-changes`，與運行版 Tag 分開。 |
| 報告 | [現行系統及 S／E／M／H 架構](RESEARCH_MVP_ARCHITECTURE.md) · [後續開發規範](../AGENTS.md) |

## 備份內容

- **程式。** `backup/research-mvp.bundle` 保存 Tag 與 Git 歷史。獨立 clone 已通過 `git fsck`。
- **正式資料。** `backup/formal` 內兩個 SQLite 使用線上備份。包含提交、歷程、角色、授權、評估和人類決定，並保存附件、評估工作目錄和操作核驗資料。凍結時 4 稿為 1 已准入、1 待評、2 已評待處置。逐件核對稿件所指的附件大小及 SHA-256。`historical-archive` 保留舊研究供核對，現行服務只指向 `formal`。
- **知識與科研資源。** 人類方案與指南在 Git。`backup/mother` 含實際母版程式、文件、協議、該版本 `mother-v1-assets`、既有重現驗證與 Holdout 結果收據。`backup/receipts` 保存 Kaggle 分數、預測收據和該次提交成果。`backup/authorized-development` 保存本機授權的兩份開發資源。其他母版實驗目錄、原始 Kaggle 資料、獨立 Holdout 標籤與訓練環境維持原有授權路徑。
- **混合部署。** Git 內有 Caddy 範本和部署工具。`backup/runtime` 含現行前端發布 ZIP、資產比對回執、Azure VM／NSG 摘要及從本機資料備份重建的離線快照。重建快照與 Azure 實際最後同步版本有各自時間。代理、讀票及 SSH 私人金鑰由管理者從原受控位置取用或重新簽發。
- **備份權限。** ACL 限執行者、SYSTEM、Administrators。Git 本輪只收文件及測試程式。帳號雜湊、科研資料、畫面、原始紀錄與測試資料副本留在私有目錄。同機備份可回復目錄或操作問題。整顆磁碟故障需另有經授權的第二份備份。

| 位置（相對於凍結目錄） | 用途 |
| --- | --- |
| `backup/manifest.json` | 主資料、Git bundle 和初始工作狀態的完整性清單 |
| `backup/formal/data`、`backup/formal/accounts` | 保存正式研究和帳號，操作前應先複製 |
| `verification/formal-restore-v2/receipt.json` | 正式資料副本獨立恢復回執 |
| `verification/lifecycle/audit-receipt.json` | 合成完整生命週期回執 |
| `ui-baseline/receipt.json` | 40 張基準圖的名稱、SHA-256 與 Playwright 環境 |
| `verification/compare1/screens/receipt.json` | 第二次獨立擷取與逐像素比對回執 |
| `fixture-seed`、`tools` | 固定合成資料、獨立測試依賴和所用瀏覽器 |
| `UI_GALLERY.html`、`VERIFICATION_MANIFEST.json` | 圖庫與驗證材料的完整性清單 |

## 還原與驗證

在含本文件及回歸工具的工作區執行 PowerShell。以下另建目錄、使用隨機本機連接埠，測試完停止自己的程序。

```powershell
$aqFreeze = 'C:/python_practice/aq-mvp-freeze-20261130'
$aqNew = Join-Path $aqFreeze ('restore-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $aqNew -ErrorAction Stop | Out-Null

git clone --branch v0.2.0-research-mvp "$aqFreeze/backup/research-mvp.bundle" "$aqNew/source"
if ($LASTEXITCODE -ne 0) { throw 'Git restore failed' }
git -C "$aqNew/source" fsck --no-reflogs
git -C "$aqNew/source" rev-parse HEAD

python -m venv "$aqNew/python"
$aqPython = "$aqNew/python/Scripts/python.exe"
& $aqPython -m pip install --no-index --find-links "$aqFreeze/tools/wheels" -r "$aqFreeze/tools/python-requirements.txt"
if ($LASTEXITCODE -ne 0) { throw 'Python environment setup failed' }

& $aqPython -B scripts/audit_research_mvp_restore.py --app "$aqNew/source" --sha-root "$aqFreeze/backup" --run "$aqNew/smoke"
```

本輪用 Python 3.10.6／Windows x64，從保存的套件建立獨立環境。預期 Git 為 `8ba7538d51397466a76292566a8b53bc3fdf9493`，還原檢查回傳 4 稿、1 已發表、13 塊拼圖。驗證器在副本建立測試讀者，核對公開範圍、評估、治理及附件，也核對該身分無法存取其他研究。

要持續手動運行剛恢復的副本，用新的瀏覽器 Profile，以免 8769 的 Cookie 跟測試視窗混用。以下會顯示新的本機網址。

```powershell
$aqServe = @(
  '-B', "$aqNew/source/scripts/serve_scholar_formal.py", '--port', '0',
  '--accounts', "$aqNew/smoke/formal/accounts", '--data', "$aqNew/smoke/formal/data",
  '--mother-root', "$aqFreeze/backup/mother",
  '--official-receipt', "$aqFreeze/backup/receipts/official-score.json",
  '--demonstration-development', "$aqFreeze/backup/authorized-development"
)
& $aqPython @aqServe
```

正式回復前由人類先備份當下資料，比對凍結後新增的稿件、評估及決定，再選擇可保留的增量。Azure 仍有自己的 SSH 和讀票配置，按部署文件復原。 [Azure 發布及回復](AZURE_DEPLOYMENT_GUIDE.md)

## UI 基準與功能回歸

| 頁面與操作 | 基準覆蓋 |
| --- | --- |
| 未登入、登入、註冊 | 共用入口、登入與註冊表單。功能測試另核對註冊及 Session 跨重啟 |
| 研究總覽 | 研究卡片、領域篩選、關鍵字無結果 |
| 論文與科研材料 | 預設論文及章節索引、預覽及授權下載、知識關聯、研究歷程 |
| 獨立評估 | 展開各維度、程式核驗、治理紀錄、可開關的證據側欄 |
| 普通讀者評估入口 | 已發表評估與角色限制 |
| 知識庫 | 研究方案、十三拼圖、母版展示、單塊詳情 |
| 個人科研空間 | 工作區、已簽發授權詳情、撤銷後顯示。另測建立及移除 |
| 管理者 | 含待評稿件的佇列、展開規則及垃圾桶 |

Playwright 1.62.1、Windows Chrome 158.0.8127.36、1360×960／390×844、繁中／台北時區、DPR 1、亮色及固定動畫設定。只遮罩新增授權的建立時間與有效期限。其他區域含尺寸及抗鋸齒採零差異。資料、資產、Chrome 和 Node 使用固定副本，作業系統字型仍影響像素。本輪畫面以全頁截圖保存。第二輪從新的資料副本開始，**40／40 相符**。

合成 API 生命週期另驗封存路由隔離、HTTPS 代理、Agent 範圍、附件上傳、提交重送、AUC 核驗、評估寫回、准入、退回／還原、繼承、角色隔離、撤銷、效期與 Cookie。這項驗收使用固定分數，真實模型證據來自既有 Luna 及 Claude 紀錄。

下列指令將比對結果寫入新目錄。如有差異即失敗並保存 diff。把 `--app` 改為待驗收的 Worktree 可比對新版本。

```powershell
$aqVisual = @(
  '--app', "$aqNew/source", '--seed', "$aqFreeze/fixture-seed",
  '--mother', "$aqFreeze/backup/mother", '--score', "$aqFreeze/backup/receipts/official-score.json",
  '--run', "$aqNew/visual", '--node', "$aqFreeze/tools/node-bin/node.exe",
  '--modules', "$aqFreeze/tools/node_modules", '--chrome', "$aqFreeze/tools/chrome/chrome.exe",
  '--baseline', "$aqFreeze/ui-baseline"
)
& $aqPython -B scripts/audit_research_mvp_visual.py @aqVisual

$aqLifecycle = @(
  '--out', "$aqNew/lifecycle", '--mother', "$aqFreeze/backup/mother",
  '--score', "$aqFreeze/backup/receipts/official-score.json",
  '--openssl', 'C:/Program Files/Git/usr/bin/openssl.exe'
)
& $aqPython -B "$aqNew/source/scripts/audit_formal_research.py" @aqLifecycle
```

## 已知問題與開發方式

- Azure HTTPS 和靜態前端可讀，盤點時後端橋接處於離線狀態。完整雲端 Backend 和 Azure OpenAI Provider 仍在規劃，現行 E 依賴本機 Codex CLI。
- E 目前的模型輸入主要是稿件、證據描述和核驗收據。重算所需的授權逐筆資料經常欠缺。回歸使用合成資料，不觸發 LLM 或獨立 Holdout。
- 新功能從獨立分支或 Worktree 開始。先確認影響的角色、頁面、版本契約及資料流，再跑相關回歸。既有行為或基準有意變更時先由人類確認，並保留舊基準、差異和新驗收。
