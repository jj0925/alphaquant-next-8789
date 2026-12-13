> **版本說明**　請先讀 [Graduation 正式部署](GRADUATION.md)。以下 8789 唯讀展示、舊橋接與審查流程只屬先前版本或離線審查，不能用來啟動或回退現行正式服務。

# AlphaQuant Next Hybrid Cloud V1

## 執行位置

Azure VM 提供靜態前端、HTTPS 及獨立唯讀快照。筆電的 8769 保有帳號、S／M／E、資料庫及原始附件。筆電以受限 SSH 帳號將 8769 對應到 Azure 的迴路介面 18769。另一個 SSH 帳號只接受快照內容，使用強制命令驗證完整性並原子更新。雲端不需要存取筆電的檔案路徑。

```mermaid
flowchart LR
  A["人類與 Agent"] -->|HTTPS| B["Azure 靜態前端與入口"]
  B -->|線上 API| C["Azure 迴路介面 18769"]
  C <-->|筆電發起的 SSH 反向通道| D["筆電 8769 · S / M / E"]
  D -->|授權發表快照| E["Azure 唯讀快照"]
  B -->|後端離線| E
```

線上登入和 Agent 請求使用同一 HTTPS origin。雲端簽發的瀏覽器登入權限只能在雲端入口使用。E／人工准入及本機受限資源保留本機角色。回連要驗證配置 Host 與代理憑證，HTTP 記錄不包含請求內容。快照讀票最長 20 分鐘，且不晚於原登入到期。撤回內容在下一次成功同步排除，短時離線時舊快照仍受讀票到期限制。

「研究評估」讓登入使用者查看正式發表研究的評估報告。登入本機管理者帳號仍可從同一入口處理評估佇列與准入。雲端離線時，這一頁使用已授權同步的發表清單。

快照只收錄人類方案、示範母版及獲准的發表稿和評估。管理者可在准入時確認稿件可供雲端閱讀。快照不包含附件位元組、私人投稿、歷史封存及憑證；您可以保留只在線上供登入者閱讀的版本。外部 Agent 可下載有版本的研究指南，受限制的模型、原始資料及逐筆結果需另行取得授權。

## 配額、資源與成本

正式入口 [AlphaQuant Next](https://alphaquant-next-hybrid-v1.southeastasia.cloudapp.azure.com/)。

| 資源 | 實際配置 |
| --- | --- |
| Resource Group | `rg-alphaquant-hybrid-v1`，東南亞 |
| VM | `aq-hybrid-v1`，Ubuntu 24.04 LTS，`Standard_B2ats_v2`，2 vCPU、1 GiB RAM |
| 系統磁碟 | 32 GiB Standard HDD LRS |
| 網路 | `aq-hybrid-v1VNET`、`aq-hybrid-v1VMNic`、`aq-hybrid-v1-nsg` |
| 公網入口 | `aq-hybrid-v1-ip`，Standard 固定 IPv4、Azure DNS、Caddy HTTPS |

東南亞的 B1ms 通過區域表與配額檢查，配置時 Azure 回報容量不足。改用同區域的 B2ats v2，Linux VM US$0.0118／小時，固定 IPv4 US$0.005／小時及 32 GiB HDD US$1.536／月。按 730 小時估算每月 US$13.80，稅費、磁碟交易及可能的超額流量另計。實際帳務以訂閱記錄為準。 [Azure 定價 API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices)

公開入口使用 443，80 供 HTTPS 重新導向及憑證驗證。SSH 只接受筆電出口 IPv4 的 /32。18769 及 18770 已確認僅綁定 Azure VM 的迴路介面。筆電切換網路時，請將 Azure NSG 的 `LaptopSsh` 規則更新至新的已確認出口 /32。

## 部署、驗證與回復

1. `deploy/azure-hybrid/provision.ps1` 檢查目前訂閱、區域與家族 vCPU 配額，並要求輸入已核對的小於等於 US$30 的月額估算。選 B2ats v2 時傳入 `-FamilyQuota standardBasv2Family`。
2. VM 起機後，從 Azure Run Command 取得主機 ED25519 **公鑰**並釘選。用 `scripts/install_hybrid_edge.py` 安裝已允許的前端檔案、Caddy、快照服務及獨立 SSH 帳號。Caddy 使用正式 Azure DNS 名稱取得憑證。
3. 確認信任的 HTTPS 邊緣入口後，用 `scripts/activate_hybrid_backend.py` 切換本機 8769 的外部 origin。腳本保存先前指令，啟動失敗即回復。執行 `deploy/azure-hybrid/bridge.ps1` 的 Start／Status／Stop／Sync 管理反向通道與 30 秒快照更新。
4. 用正式 Azure 網址驗證登入、Agent 資源、上傳、回執、離線與恢復，再由組員設備驗收。正式外部資格以實際跨設備紀錄為準。
5. `scripts/audit_hybrid_research.py` 以隔離資料驗證同機 HTTPS 流程。若提供 `--caddy` 則使用指定的 Caddy 執行檔。否則使用測試代理。這個測試只證明同機應用流程。

部署、主機公鑰、SSH 及讀票密鑰保留在本機 Git 忽略的操作目錄。Azure 不保存 8769 帳號資料庫。停止橋接可讓雲端切回有效授權的離線快照；回復原本機啟動方式可使用啟用階段保存的指令。8771 無需加入部署操作。

## 本機操作

在 8769 工作樹執行。啟停使用 `deploy/azure-hybrid/bridge.ps1`，指定 `-Runtime runs/hybrid-v1` 及有 Scholar 依賴的 Python 執行檔。先用 `-Action Status` 檢查程序。啟動後，公開 `/api/health` 回傳 `backend_online`，公開 `/api/cloud/meta` 回傳最後成功同步時間。

只更新網站時，以 `scripts/install_hybrid_edge.py --frontend-only` 配合現有的 Azure 網址、操作目錄、管理 SSH 金鑰及已釘選的主機公鑰執行。此模式可在科研通道持續運行時替換靜態檔案。

8769 程式更新後，用 `python scripts/activate_hybrid_backend.py --runtime runs/hybrid-v1 --restart` 重啟。如果需要回復原本機設定，先停止橋接，再以 `--rollback` 執行同一腳本。腳本讀取保存在 `runs/hybrid-v1/local-launch.json` 的啟動參數。12 月使用期結束後可在資源群組內停止並解除配置 VM，磁碟與固定 IP 保留並按 Azure 帳務計價。

實際 Azure 驗收工具為 `scripts/audit_azure_hybrid.py` 與 `scripts/audit_azure_hybrid_browser.cjs`。合成提交屬工程驗收資料，停在待評估佇列。驗收紀錄及畫面存於 `runs/hybrid-v1/acceptance`，其中測試帳號與瀏覽器 Session 狀態只供驗收。

## 2026-11-29 驗收

Azure 網址上已完成桌面與 390 px 窄螢幕的註冊、登入、研究總覽、知識庫、科研空間與研究評估畫面驗證。研究評估以已發表研究為來源，實際正式環境目前沒有已發表報告。待評估的合成稿件仍在本機佇列。

| 驗收 | 實際結果 |
| --- | --- |
| 獨立 Agent | 讀取科研規範、Home Aloan 方案及母版指南，受限模型與逐筆預測回傳 403。合成附件與 SRP 取得回執 `bdc8a7abd3b748a6b1439f3970588ca2`，本機狀態為待評估。測試授權已撤銷並驗證失效。 |
| 1／10 MiB | 經公開 Azure HTTPS 完整送達 8769，回傳 HTTP 201，約 9.6／91.0 秒。 |
| 100 MiB | 首次完整落地，SHA-256 相符，客戶端等待回執逾時。放寬客戶端等待時間後，同一合成內容再測回傳 HTTP 201，耗時 999.4 秒。SRP 回執 `e0000b2af6c943a394f56c959aa47a09`。 |
| 1 GiB | 實測頻寬下跳過選做測試。 |
| 停線及恢復 | 停止反向通道後，未授權及過期讀票回傳 403。有效讀票可讀 13 塊拼圖及 1 份母版，註冊、登入、建立授權與提交回傳 503。恢復後快照更新。 |
| 權限與紀錄 | 撤銷後 Agent 請求回傳 403。停線日誌核對後已停用 Caddy 啟動時的環境變數輸出，並輪換內部代理金鑰。 |
| 保留資料 | 重新核對 607 份歷史封存檔的大小與 SHA-256，全數相符。8771 程序保持原 PID。 |

跨設備 Claude 驗收需由組員使用自己的設備與授權完成。上述外部 HTTPS 往返由本機端發出，獨立 Agent 的試驗與組員設備驗收分別記錄。
