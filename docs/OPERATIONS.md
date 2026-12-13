> **版本說明**　請先讀 [Graduation 正式部署](GRADUATION.md)。以下 8789 唯讀展示、舊橋接與審查流程只屬先前版本或離線審查，不能用來啟動或回退現行正式服務。

# 運行與回復

## 交接副本

原本 launch.py studio 由 showcase.bundle 的固定標籤還原 release，使用 runtime-studio 與 vault/mother。交接版保留 Presentation 與 Loop 的路由邊界，改由暫存目錄建立 SQLite、臨時帳號及資源。每次啟動都從 Git 內容還原，結束時清理。強制終止後需檢查系統暫存目錄的 aq-review-* 殘留。只在可信、磁碟受保護的個人環境執行，預留 1 GiB 以上空間。前端直接由 Python 提供。

普通模式依 README。需要逐檔審查時，由持有人經獨立安全管道提供 32 位元組金鑰，放在庫外。於已配置的 venv 內執行下列命令，替換範例路徑。

```powershell
python -m pip install cryptography==44.0.0
python -I -B launch_review.py --check --key D:\secure\review-8789.key
python -I -B launch_review.py --key D:\secure\review-8789.key
```

- review/materials.000 至 .004 依 manifest 順序串接，前 12 bytes 為 nonce，AES-256-GCM 的 AAD 為 ASCII 8789。驗證密文分片、認證標籤、ZIP 目錄、檔案長度與 SHA-256。原始研究 ZIP 只當作位元組，不解包執行。金鑰遺失須從受控備份重新封裝。
- 包內 106 個檔案，含 16 篇研究引用的 69 份不同附件、指定母版資源、配對開發檔與核驗紀錄。普通模式使用已保存的衍生快取和收據，無法下載加密材料。兩種模式都沒有正式帳密、工作階段、有效邀請、外部送件權、Kaggle 原始資料、完整模型權重、訓練矩陣、機器環境、原始傳輸日誌或工程壓測二進位檔。
- 審查庫的原稿與治理內容可被所有讀者讀取，含未准入研究。帳號以代號代替，連線撤銷，nonce 重建，僅保留有關交件的授權列和部分稽核事件。不要把這份 SQLite 用於正式復原。review/seed/data 為特別納入的允許清單，不要放入其他執行資料。

## 正式混合部署的路徑

這些是程式中的運維流程，本次未連線或修改 Azure。切勿將 launch_review.py、review/ 或解密副本放上公網。正式站另備 8769 受控工作樹、既有帳號與研究目錄、正式母版、registry、代理密鑰及唯讀快照簽章材料。研究運算及外部 CLI 另行配置。歷史 [部署手冊](AZURE_DEPLOYMENT_GUIDE.md) 的具體路徑與狀態僅代表當時環境。

1. 依 [混合部署](HYBRID_CLOUD_V1.md) 核准訂閱、區域、成本、DNS、SSH 來源與配額後，使用 deploy/azure-hybrid/provision.ps1、bootstrap.sh。確認 VM 主機公鑰，外部使用 HTTPS，管理 SSH 限來源。
2. scripts/install_hybrid_edge.py 安裝 Caddy、網站與快照服務。只更新靜態資產使用 --frontend-only。scripts/activate_hybrid_backend.py 管理本機正式啟動參數。serve_scholar_formal.py 的 --accounts 與 --data 須分離，外部入口以 --public-origin、--proxy-key-file、--cloud-reading-key-file 搭配受信任代理。
3. deploy/azure-hybrid/bridge.ps1 以 Status、Start、Sync、Stop 管理反向 SSH 與快照。Azure 迴路 18769 通往本機 8769。離線快照僅含授權發表內容。驗 /api/health 的 backend_online、/api/cloud/meta 時戳、靜態資產雜湊、登入與未授權行為。斷線先查出口 IP 和 LaptopSsh 來源。
4. 回退先停橋接，還原配套靜態版與已備份啟動參數，必要時使用 activate_hybrid_backend.py --rollback。確認資料庫相容再同步。程式回退不會撤銷資料變動或外部提交。

## 備份與版本

在私有庫用獨立分支審查。用 git bundle create review.bundle --all 並 git bundle verify review.bundle，將 bundle 與金鑰分開保管。復原到新目錄，git clone review.bundle restored，核對 git rev-parse HEAD、git fsck --full，重跑兩種 --check。勿覆蓋原展示。

原機另存 showcase.bundle、source.bundle、vault、manifest.json、驗證工具及獨立 8788 舊版。正式災難回復需停寫或取得一致 SQLite backup，連同 accounts、exchange、blobs、evaluations、ledger、資源版本與機密分權備份。先在隔離位置核對表內容、附件雜湊、版本及登入，再由維運者決定切換。
