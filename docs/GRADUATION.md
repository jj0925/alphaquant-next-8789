# Graduation Edition ｜ 2026-12-13 運維與現場驗收

## 12 月 18 日展示動線

1. 在 [正式站](https://alphaquant-next-hybrid-v1.southeastasia.cloudapp.azure.com/?view=progress) 從新瀏覽器登入。檢查 [health](https://alphaquant-next-hybrid-v1.southeastasia.cloudapp.azure.com/api/health) 與 [session](https://alphaquant-next-hybrid-v1.southeastasia.cloudapp.azure.com/api/h/session) 都有 `backend_online=true`，session 的 cloud 為 true，無 presentation 標記。舊快照時間不代表這一版可用。
2. 用一般會員查看 13 篇准入研究、六幕導覽與 9 筆官方分數。在科研進展按最佳成績的來源連結，核對 [獨立評估](https://alphaquant-next-hybrid-v1.southeastasia.cloudapp.azure.com/?view=paper&id=2b8d958456eb4c0588b5ee30ffb8ec6b#published-evaluation) 的 #59689212、Private 0.80383、Public 0.80721。原稿分頁不顯示完整收據。
3. 評委可註冊一般會員，或由主持人在「個人科研空間」分別建立短期、最小範圍邀請。連結只交給該位受邀者，勿投影、截圖或存入公開對話。使用能保密、能發送 HTTP 標頭與 PUT 的工具型 Agent。一般聊天室直接打開含 # 的網址無法代送 Bearer。
4. Agent 從片段取得授權，GET /api/s/connect → onboarding → contract → solution、knowledge 和已授權 resource。POST preflight → PUT artifacts/{sha256} → POST validate → POST submissions。使用同一 idempotency_key 查重，保存版本 id，從 GET submissions 跟進。邀請預設 24 小時，現場另建。完成後從「我的授權」展開該列並撤銷。
5. 由具權限的主持人登入「研究評估」，逐份啟動 E，確認三層九項與 checks 後，由 H 選擇補件、退回或准入，另選知識、附件重用與雲端發表。E 串行處理，前一份完成才接下一份。現場不要承諾即時完成模型推論或 Kaggle 送件。保留正式研究決定給人類。

## 拓撲與資料責任

|入口|角色與持久化|
|---|---|
|Azure HTTPS 443|Caddy 直接提供 /opt/aq-graduation/web/scholar。API 到同機 127.0.0.1:8769，服務 alphaquant-graduation，資料 /var/lib/aqgrad。主站不經筆電 SSH，不再退回舊唯讀快照。|
|本機 http://127.0.0.1:8789/|同版正式 handler，獨立 Cookie 與可寫開發庫。原機 C:\python_practice\aq-graduation-20261213 下的 local、build、Start-Graduation.cmd。原展示封存可由 fallback.py 於 8793 開啟。|
|同一 Azure 主機的 HTTPS 8443|只轉送 /api/s/* 至 VM 迴路 18769，再經受限 aq-tunnel 到本機 8789。與正式站用不同代理金鑰。只供開發邀請，校園網、出口改變或休眠可中斷這條路。對本機私有資源的授權仍限本機。|

兩端從同一基線分流。以正式 8769 的帳號與研究資料及凍結資源初始化，核對 8789 九張研究表、20 個既有帳號、18 筆原稿、77 筆 uploads 引用。舊工作階段不移植到新環境，本機測試庫撤銷複製的 grant，Azure 保留正式授權狀態。遷移後兩端各自註冊、各自保存；新帳密、授權、論文與投票不雙向合併。Azure 是正式來源。若要推進開發研究，由作者在 Azure 重新提交並引用原版本和雜湊，獨立 E 與 H 重新裁決。需要最新備援時在新目錄還原雲端備份，核對後另切換，不直接覆蓋 local。

Azure 保留封存稿、授權附件、決定、複議、ledger、母版閱讀及核驗所需的配對資料。原始競賽資料、完整模型與訓練工作區未上雲。未移植個人 Kaggle 帳密，兩端新送件關閉。正式資源仍經授權檢查，會員管理與本機受限下載未對公網開放。原機開發帳號的管理操作不會修改 Azure 帳號。

## E 與現場風險

- VM 已配置 Codex CLI 0.177.1。專用帳號 aqgrad 驗收時尚未登入。已驗證的路徑為 Azure 核驗、組包、保存，經 SSH stdio 將單次評估請求交給配對筆電，以指定 gpt-6.2-sol medium、原提示詞、禁工具評估。回覆校驗任務 id，原 E 邏輯解析結果。未複製個人登入。配對程式使用既有管理 SSH 身分啟動固定命令，詳見 [relay.py](../deploy/graduation/relay.py)。未提供對外 E API。
- 若要離線於筆電，先在原機 PowerShell 執行 `& 'C:\python_practice\aq-graduation-20261213\Azure-E-Login.ps1'`，由持有人進行裝置登入。用 `sudo -Hu aqgrad codex login status` 查狀態。登入後新請求優先由 VM 直接呼叫。應另用隔離資料測試實際模型、額度和 E 收據，再演練關閉配對程序。登入狀態本身不足以證明模型可用。CLI 登入有效但模型呼叫失敗不自動二次扣用，查 interrupted 後經 H 重試。
- 在此之前，筆電休眠、SSH 中斷會影響雲端 E 的模型步驟與本機對外邀請。正式網站、帳號、讀寫、Agent 接入及收件不依賴該通道。展示前保留筆電電源、固定出口和登入。出網變更請從 Azure 核對 NSG 的 GraduationMaintenance 單一 /32，切勿擴成全網 SSH。開發入口另有 GraduationDevAgentHttps。原機重新開機後啟動 Start-Graduation.cmd 並保留終端，不要再啟動舊的 Start-Showcase.cmd 或 Hybrid bridge。新啟動器只在本機使用，本次未實測作業系統重啟。
- Standard_B2ats_v2 的可見 RAM 約 836 MiB，已加 2 GiB swap。沒有多人同時上傳或大規模壓測。避免多人同時跑大型核驗，先觀察 free、df、服務重啟次數。Azure 區域或網路不可達時，8789 可供本機操作，無法保證透過同一 Azure 入口的遠端 Agent 仍可達。

## 版本、備份與回退

來源 d490d49d、私有交接 a468e51。正式版保留全部 28 個網頁檔案。服務端新增 Linux 檔案鎖、開發／驗收埠、不同 Cookie 與可選的配對 E。以 [runtime.sha256](../deploy/graduation/runtime.sha256) 辨識發行內容，清單 SHA-256 為 249f4d71fdccf347fef6b9640fce2b1488e4ee3902e89cf1386e32816f37f707。部署使用完整 scripts、config、web 及放在根目錄的 relay.py。於 /opt/aq-graduation 執行 `sha256sum -c --quiet runtime.sha256`。

1. 變更前先備份。原機 backup 由 SQLite backup API 產生並核對表及附件，索引 backup.sha.json。Azure /var/backups/aq-20261213 有 before.tar.gz、before.sha 及初始 state.tgz。均含受限資料，禁止發佈。原 8769 與凍結目錄仍保留。
2. VM 使用 Python 3.12、/opt/aq-venv、duckdb 1.4.3、jsonschema 4.23.0。以 [systemd](../deploy/graduation/alphaquant-graduation.service) 和 [Caddy](../deploy/graduation/Caddyfile.template) 範本替換 __HOST__，由 /etc/alphaquant 下獨立檔案提供代理與閱讀密鑰。保持既有資料目錄，先在隔離埠核對，確認沒有 reviewing、上傳與治理操作才切換。Caddy 驗證後重啟，檢查主站及 8443 的權限分離。
3. [snapshot.py](../deploy/graduation/snapshot.py) 每日 VM UTC 03:23 以 cron 執行，首次手動完成 232 項核對。/var/backups/aq-daily 的時間目錄包含兩份 SQLite 和 manifest.json，其餘檔案放 objects/{sha256}。本機 dev-checkpoint 首次核對 171 項。這是同機備份，未建異地容災，也未自動刪除舊版本，需監看用量。資料庫逐個一致，跨庫災難復原前應先停寫並另做快照。
4. 回復時將兩份資料庫與 manifest 指向的物件複製至全新隔離目錄，核對每個 SHA-256、PRAGMA integrity_check、foreign_key_check、grant 和附件，再確認路徑及金鑰。不要將審查庫或舊快照覆蓋正式資料。只回退應用時保留最新研究狀態。舊 Caddy 使用已退役的 18769 通道，回到舊架構前須先分離開發通道、恢復原後端和授權，單換舊 Caddy 不會恢復服務。

## 本次驗收的證據邊界

- 兩個實際站點以 Chrome 與 API 測試一般會員註冊、登入、讀取 M、六幕導覽、曲線切換、最佳收據、建立與撤銷邀請。以無人類 Cookie 的外部客戶端驗證 Bearer、合約、允許及拒絕的資源、附件上傳、預檢和撤銷後 403。另用外部模型選擇 published-guide、撰寫合成方法並在兩端通過 validate。未以評委自己的第三方產品實測。
- 兩端另用隔離帳號庫及研究庫完成真實提交、同鍵重送、E 三層評估、H 退回、撤銷及登出。測試版本 cdffb82e44f24ab1a440ac6c5e87d092 和 02bbc523676446aba969c5d03d263b32。兩次 E 均為 request_material。Azure 使用配對推論。正式庫未灌入合成論文，未以真實管理員在正式站裁決。外部模型的正式站預檢與隔離庫完整流程是分開的測試。
