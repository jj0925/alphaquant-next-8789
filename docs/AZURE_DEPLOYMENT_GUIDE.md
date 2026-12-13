> **版本說明**　請先讀 [Graduation 正式部署](GRADUATION.md)。以下 8789 唯讀展示、舊橋接與審查流程只屬先前版本或離線審查，不能用來啟動或回退現行正式服務。

# AlphaQuant 8769｜Azure 部署操作手冊

## 目前運作狀態

2026-11-30（台北時間）唯讀盤點確認，本機 8769 回傳 `backend_online: true`。Azure 的 HTTPS、靜態頁及 `GET /api/cloud/meta` 可達，`GET /api/h/session` 回傳 `backend_online: false`。VM 在東南亞運行，規格為 `Standard_B2ats_v2`，系統磁碟為 32 GiB、`Standard_LRS`。

本機橋接監督程序仍在執行，SSH 日誌反覆顯示連接 TCP 22 逾時。當時筆電的對外 IPv4 與 `LaptopSsh` 允許的 /32 不相符。`tunnel_process_active: true` 只表示監督程序開了 SSH 子程序，需以公開 API 的健康結果判斷通道。Azure 上最後成功快照是 **2026-11-30 04:16:28 台北時間**。本次保留網路設定原狀，線上登入及 Agent 交換仍須待通道恢復。

公開前端的 `index.html`、`formal.js`、`formal.css`、`research-exchange.js` 已由正規 HTTPS 下載比對。四項內容同時符合 `caa6728` 與 `c8a5d21` 的靜態檔版本。其中兩份 JS 與 CSS 的內容早於本機後續 S 更新。兩個候選提交間的差異無法以這組靜態資產區分，雲端目前沒有發布清單可核對精確提交。SSH 逾時期間，VM 內的程序狀態及 Caddy 設定檔無法直接檢查。以下架構對照目前 ARM 資源、實際 HTTPS 回應、本機啟動紀錄及部署腳本。

## 程式、服務與資料放置

```mermaid
flowchart LR
  U["人類與 Agent"] -->|HTTPS 443| C["Azure Caddy"]
  C -->|網站| W["/opt/alphaquant/web"]
  C -->|線上 API| T["VM 127.0.0.1:18769"]
  T <-->|筆電發起的 SSH 反向傳輸| H["筆電 127.0.0.1:8769"]
  H -->|獲准發表內容| E["Azure 唯讀快照"]
  C -->|離線可讀範圍| E
```

| 位置 | 內容 |
| --- | --- |
| 本機 8769 | 桌面與窄屏 UI 檔案、S／M／E、帳號、原稿、治理紀錄、受限資源、附件與評估紀錄 |
| 本機執行環境 | 8769 和橋接用 Scholar 虛擬環境。E 的 Codex CLI 請求由筆電發出。8771 使用獨立程序、工作樹及資料 |
| Azure `aq-hybrid-v1` | Caddy 靜態前端、HTTPS 及代理。固定 IPv4、DNS 由 `aq-hybrid-v1-ip` 提供，公開 80／443，22 由 `LaptopSsh` 限制來源 |
| Azure 線上 API | Caddy 為本機代理設定指定 Host、HTTPS 及代理驗證。`aq-tunnel` 把 VM 的 `127.0.0.1:18769` 轉回筆電 8769 |
| Azure 離線快照 | `alphaquant-snapshot.service` 路徑由部署腳本指定為 `127.0.0.1:18770` 與 `/var/lib/alphaquant/snapshot.json`。登入時核發的短期唯讀票最長 20 分鐘。Azure 僅保存獲准發表內容的副本 |

橋接每次先確認本機健康，再用 `export_cloud_snapshot.py` 從 SQLite 唯讀輸出。`aq-sync` 的 SSH 強制命令驗證內容雜湊和生成時間後原子替換。監督程序平時每輪等待 30 秒，也可手動執行 `Sync`。快照包含人類方案、母版展示及明確授權雲端閱讀的發表稿和評估。私人投稿、歷史封存、帳號庫、模型和附件位元組留在筆電。撤回後以下一次**成功**同步為生效界線。

## 更新需求對照

| 更新 | 是否涉及 Azure | 是否重啟 | 操作 |
| --- | --- | --- | --- |
| H 區 UI | 公開網站的靜態檔要同步 | 一般 CSS／JS 不重啟。新增本機路由或 Python 授權變動需重啟 8769 | 本機驗收後用 `--frontend-only`；此次 H 更新含新路由，正式發布先更新後端 |
| S 科研引導 Prompt | 經通道直接反映 | `guidance.json` 等逐次載入的內容不需 | 更新本機配置，由 `GET /api/s/onboarding` 核對 |
| S 工具及 API | 線上 API 經通道。僅新瀏覽器資產要同步 | `tools.json` 即時，Python API 重啟 8769 | 更新本機，檢查授權、端點及客戶端相容性 |
| SRP 契約 | 經通道直接反映。配套 UI 資產另同步 | `exchange.json` 與逐次載入的補充 Schema 不需，Python 驗證變動需要 | 測試舊稿閱讀與新稿預驗 |
| E 評估 Prompt 與規則 | 本機評估，公開已發表評估走 API 或下一次快照 | 下一次評估讀取配置。E Python 變動重啟 8769 | 版本化 Prompt 和規則；既有結果保留自己的規則版本 |
| M 知識庫 | 線上經通道，離線要等成功快照 | 新發表資料不用。人類方案目錄與母版配置在程序啟動載入 | 檢查方案和權限，必要時重啟本機，確認快照更新 |
| 科研附件與母版資源 | 正式授權下載串流走通道，常規發布不複製大型檔 | 既有上傳不用。母版資源索引改動可能需重啟 | 留在本機，核對資源清單和下載權限 |
| Backend 程式 | 線上效能與可用性受本機直接影響 | 重啟 8769。若修改橋接或匯出器，另重啟本機橋接 | 待評估工作停妥後用 `--restart` |
| Python／Node 套件 | 一般只涉及本機。若 VM 快照服務依賴真的改變，單獨發布 | 套件屬於長駐程序時重啟該程序 | 在驗收環境準備依賴，同步版號再切換 |
| 資料庫結構 | 主庫仍在本機。只有快照格式變動才可能涉及 VM | 通常需要計畫性暫停寫入、備份及重啟 | 在副本先跑結構相容檢查；日常發布不搬主庫 |
| Azure 網路與代理設定 | 是 | NSG 更新不重啟 VM。Caddy 配置變更另做驗證與重載 | 視實際變更操作，保留已知正常的配置 |

## 人類可直接使用的 PowerShell

### 1. 進到正確工作樹並確認版本

```powershell
$Worktree = Join-Path $env:USERPROFILE '.codex/worktrees/alphaquant-me-development/alphaquant-next'
$Python = Join-Path $env:USERPROFILE '.codex/worktrees/scholar-architecture-goal/alphaquant-next/.venv/Scripts/python.exe'
$Controller = Join-Path $env:LOCALAPPDATA 'Programs/Python/Python310/python.exe'
Set-Location -LiteralPath $Worktree
$Runtime = (Resolve-Path -LiteralPath 'runs/hybrid-v1').Path
$Origin = (Get-Content -LiteralPath "$Runtime/bridge.json" -Raw | ConvertFrom-Json).origin
$AdminKey = Join-Path $env:USERPROFILE '.ssh/id_ed25519'
$HostPublicKey = Join-Path $Runtime 'azure-host.pub'

& $Python -B -c "import sys, duckdb; print(sys.executable)"
& $Controller -B -c "import sys, psutil; print(sys.executable)"
git status --short
git log -1 --oneline
git diff --exit-code HEAD -- scripts web/scholar config deploy/azure-hybrid
$Release = (git rev-parse HEAD).Trim()
Invoke-RestMethod 'http://127.0.0.1:8769/api/health'
& ./deploy/azure-hybrid/bridge.ps1 -Action Status -Runtime $Runtime -Python $Python
Invoke-RestMethod "$Origin/api/h/session" | Select-Object backend_online,last_sync
Invoke-RestMethod "$Origin/api/cloud/meta"
```

`duckdb`、`psutil` 匯入和本機健康預期成功。Scholar 虛擬環境執行 8769 與橋接，Windows 基礎 Python 有管理重啟所需的 `psutil`。管理腳本再依保存的指令啟動 Scholar 虛擬環境。`id_ed25519.pub` 已與 VM 控制平面記錄的管理公鑰核對。Git 有差異時先區分哪些變更會被發布，`--frontend-only` 從腳本所在工作目錄打包，會包含該目錄內尚未提交的靜態變更。建議使用下面的 Git 封存指令鎖定內容。現行健康 API 沒有 Commit 欄位，本機版本須配合啟動紀錄及健康檢查。更新 Python 原始碼後，Git HEAD 不能代表尚未重啟的程序已載入該版本。

### 2. 只發佈靜態網站

確定指定 Commit 已本機驗收。若這個版本的 UI 需要新 API，先依第 3 步更新本機後端。以下從指定提交封存，建立一個 Git 忽略的交付目錄並呼叫現有安裝器。它傳送前端檔案、更新 Azure 靜態目錄，結束時比對公開 `formal.js`。要在 SSH 恢復後執行。

```powershell
$Build = Join-Path $Worktree ("runs/publish-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $Build -ErrorAction Stop | Out-Null
$Zip = Join-Path $Build 'frontend.zip'
git archive --format=zip -o $Zip $Release -- web/scholar scripts/install_hybrid_edge.py scripts/cloud_edge.py deploy/azure-hybrid/install-frontend.sh
if ($LASTEXITCODE -ne 0) { throw '無法取得指定 Git 版本。' }
Expand-Archive -LiteralPath $Zip -DestinationPath $Build
& $Python -B "$Build/scripts/install_hybrid_edge.py" --frontend-only --origin $Origin --runtime "$Build/runs/hybrid-v1" --admin-key $AdminKey --azure-host-public-key $HostPublicKey
if ($LASTEXITCODE -ne 0) { throw '靜態網站發布尚未完成。' }

$StaticFiles = @('index.html','formal.js','formal.css','research-exchange.js')
if (Test-Path -LiteralPath "$Build/web/scholar/formal-reader.js") { $StaticFiles += 'formal-reader.js' }
foreach ($Name in $StaticFiles) {
  $Route = if ($Name -eq 'index.html') { '/' } else { '/' + $Name }
  $Copy = Join-Path $Build ("public-" + $Name)
  Invoke-WebRequest -Uri ($Origin + $Route) -OutFile $Copy
  if ((Get-FileHash -LiteralPath $Copy).Hash -ne (Get-FileHash -LiteralPath "$Build/web/scholar/$Name").Hash) {
    throw "Azure 檔案和本次交付版本不一致 $Name"
  }
}
```

預期所有雜湊相符。然後從公開網站重整、登入測試閱讀，確認分頁及連結。前端安裝器每個檔案原子替換，整批目前沒有共同版本切換指標。發布途中若中斷，依下方回復流程整批重裝上一個版本。

### 3. 更新本機後端及離線快照

先確認沒有人正在評估或提交大型附件，再以相同工作樹、相同資料目錄及虛擬環境執行。`--restart` 檢查 8769 啟動設定及 8771 的獨立 PID。它使用 `local-launch.json` 已保存的混合部署指令。

```powershell
& $Controller -B scripts/activate_hybrid_backend.py --runtime $Runtime --restart
if ($LASTEXITCODE -ne 0) { throw '本機 8769 重啟失敗，請查看本機啟動紀錄。' }
Invoke-RestMethod 'http://127.0.0.1:8769/api/health'
Invoke-RestMethod "$Origin/api/h/session" | Select-Object backend_online,last_sync
```

若橋接程序執行正常，通常不需重啟它。只有匯出器、橋接程式或相關依賴改變時，才重啟橋接。

```powershell
& ./deploy/azure-hybrid/bridge.ps1 -Action Stop -Runtime $Runtime -Python $Python
& ./deploy/azure-hybrid/bridge.ps1 -Action Start -Runtime $Runtime -Python $Python
```

等本機與公開線上 API 都健康後，若要確認快照當下已同步，可手動觸發。預期顯示新生成時間，公開快照時間跟進。

```powershell
& ./deploy/azure-hybrid/bridge.ps1 -Action Sync -Runtime $Runtime -Python $Python
Invoke-RestMethod "$Origin/api/cloud/meta"
```

日常部署沿用此流程。`deploy/azure-hybrid/provision.ps1` 與安裝器的完整模式是建置／復原基礎環境的工具。本輪查核了入口、參數及本機重啟，未執行 Azure 發布、手動同步、橋接重啟或 NSG 更新。

### 4. 換網路、VPN 或公網 IP 後

如果 VM 靜態頁可讀，本機 8769 正常，公開 `backend_online` 卻為 `false`，先核對 SSH 及來源限制。

```powershell
$VmDns = ([Uri]$Origin).Host
Test-NetConnection -ComputerName $VmDns -Port 22
Get-Content -LiteralPath "$Runtime/ssh.log" -Tail 8
az account show --query '{name:name,state:state}' -o table
az network nsg rule show -g rg-alphaquant-hybrid-v1 --nsg-name aq-hybrid-v1-nsg -n LaptopSsh --query '{source:sourceAddressPrefix,port:destinationPortRange}' -o table
```

若只是 VPN 使出口變動，可先回到原網路。確實要從新出口使用，請在**筆電、目前 VPN／網路**下確認 IPv4，核對後才更新單一 /32。這會更換 SSH 原來源，執行前先評估是否有其他使用者靠該來源運作。

```powershell
$Seen = (curl.exe -4 -fsS --max-time 10 https://api.ipify.org).Trim()
if ($Seen -notmatch '^\d{1,3}(\.\d{1,3}){3}$') { throw '無法確認 IPv4。' }
$Manual = Read-Host "請重新輸入已確認的出口 IPv4 $Seen"
if ($Manual -ne $Seen) { throw '取消更新。' }
az network nsg rule update -g rg-alphaquant-hybrid-v1 --nsg-name aq-hybrid-v1-nsg -n LaptopSsh --source-address-prefixes "$Manual/32" --only-show-errors --output none
if ($LASTEXITCODE -ne 0) { throw 'Azure NSG 更新未完成。' }
```

監督程序會自行嘗試重連。等 `Test-NetConnection` 成功，再看公開 Session 健康、快照時間。若監督程序根本未執行才用 `Start`。若 Azure 固定 IP 或 VM 確有更換，先在 Azure 控制平面核對資源與公開 DNS，再從 Azure 的可信任控制平面比對主機公鑰。主機指紋不同時先確認原因，維持嚴格主機金鑰驗證。 [Azure CLI NSG 規則參考](https://learn.microsoft.com/en-us/cli/azure/network/nsg/rule?view=azure-cli-latest)

### 5. 回復上一個正常版本

- **靜態 UI**。把 `$Release` 設為已驗收的 Git Commit，重新執行第 2 步。公開檔案一律重新比對。部署今後應記錄每次成功的 Commit 與資產雜湊。
- **本機 Python**。先保留錯誤、目前資料及 Git 差異。找出問題提交，由乾淨前置狀態以 Git 的 `revert` 產生反向提交，再執行 8769 `--restart`。有未提交修改或資料結構版本差異時，先在副本確認。`--rollback` 僅回到先前的本機 origin 設定，請勿用它當程式碼版本回滾。
- **資料庫**。本機正式目錄是 `runs/formal-8769-v1`，帳號在 `runs/me/ui-8769-h023`。需要備份時用 SQLite online backup 產生一致副本，再執行 `PRAGMA quick_check`。備份必須留在有權限的本機空間。回滾應以程式或靜態檔為主，若有不可逆資料遷移，應先確認備份時點、新提交及停寫窗口，再由人類決定回復資料。
- **錯誤對照**。SSH timeout 先查 NSG 與出口。主機公鑰不符查 Azure 控制平面。`duckdb` 不存在要確認 Scholar 虛擬環境，管理重啟缺少 `psutil` 時改用上列 `$Controller`。`offline` 或 `503` 先看本機健康和公開 Session。靜態雜湊不符查打包來源與過程，重新發布同一指定 Commit。

若按規劃要備份兩個資料庫，可用下列方式留存一致副本。它不停止服務，也不覆蓋來源。

```powershell
$SaveTo = Join-Path $Worktree ("runs/predeploy-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
$null = New-Item -ItemType Directory -Path $SaveTo -ErrorAction Stop
$env:AQ_PREDEPLOY_BACKUP = $SaveTo
@'
import os, sqlite3
from pathlib import Path
files = (
    Path("runs/formal-8769-v1/exchange.sqlite3"),
    Path("runs/me/ui-8769-h023/h-accounts.sqlite3"),
)
for file in files:
    source = file.resolve(strict=True).as_uri() + "?mode=ro"
    dest = Path(os.environ["AQ_PREDEPLOY_BACKUP"]) / file.name
    with sqlite3.connect(source, uri=True) as reader, sqlite3.connect(dest) as copy:
        reader.backup(copy)
        if copy.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise SystemExit("SQLite backup check failed: " + str(dest))
    print(dest)
'@ | & $Controller -B -
if ($LASTEXITCODE -ne 0) { throw '資料庫備份驗證失敗。' }
```

此指令備份 SQLite。附件通常留在目前的雜湊儲存目錄，完整災難復原還需要核對附件與受限資源自己的備份。正式資料回復前應先保全備份之後新增的提交。

### 排錯檔案位置

| 路徑（相對於 8769 工作樹） | 用途 |
| --- | --- |
| `runs/hybrid-v1/bridge.log`、`ssh.log`、`status.json` | 重連、快照同步與監督程序 |
| `runs/hybrid-v1/local-launch.json`、`hybrid-backend.log` | 8769 啟動和回復方式 |
| `runs/formal-8769-v1/exchange.sqlite3`、`blobs`、`evaluations` | 正式研究、原始附件、評估證據 |
| `runs/me/ui-8769-h023/h-accounts.sqlite3` | 人類帳號與授權入口 |
| `runs/me/exchange-deployment/authorized-development` | 本機授權的母版開發資料 |
| `C:\python_practice\alphaquant-home-aloan-mother` | 母版研究工作區 |
| `/opt/alphaquant/web`、`/etc/caddy/Caddyfile`、`/var/lib/alphaquant/snapshot.json` | VM 的前端、代理設定及快照。此處對照部署腳本 |
