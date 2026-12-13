# AlphaQuant Graduation Edition

[Azure 正式 Demo](https://alphaquant-next-hybrid-v1.southeastasia.cloudapp.azure.com/?view=progress) · [本機開發](http://127.0.0.1:8789/) · [12 月 18 日展示與部署手冊](docs/GRADUATION.md)

2026-12-13 已切換到 Azure VM 本機後端，支援帳號、Agent 協作、交件與治理。本機 8789 使用相同前端及可寫開發庫。兩端是獨立環境，邀請不可混用。雲端 E 的模型推論目前依靠配對筆電，專用登入與斷線演練仍待完成。正式入口使用 scripts/serve_scholar_formal.py，請勿用下方的審查啟動器部署。

## 私有審查基線

**AI 自主科研與知識演化平台**，以 Kaggle Home Credit Default Risk 為實證場域。給第一次接手的組員與 Claude。這是 2026-12-12 凍結的本機展示，2026-12-13 整理交接。請維持私有。

我們希望研究可以跨人、跨 Agent、跨輪次延續。上一位研究者離開後，下一位應能指出哪個主張有證據、誰做過什麼決定、哪些結果值得推翻。畢業專題用同一項信用風險預測任務檢驗這條流程。分數是觀測值，負結果、可追溯的修訂和人類對 AI 的異議同樣是成果。

- 原始審查基線來自 studio 啟動器指定的 `demo-showcase-20261212`，提交 `d490d49d4108831b6499950b14840ce1f2d8d6a1`。a468e51 保留當時原檔，後續部署修改見運維手冊。原提交號供來源比對，在此庫請使用本庫的提交號回復。
- 16 篇研究中 13 篇准入，53 個主張列入知識。最高晚交 Private ROC-AUC **0.80383**。這些是凍結紀錄，未重新訓練或向 Kaggle 重新送件。
- 離線審查入口為 [launch_review.py](launch_review.py)。只允許本機閱讀與登入登出。正式 8769、歷史 Azure、其他工作樹與舊版 8788 各自獨立。

## 五分鐘開始離線審查

Windows x64、CPython 3.10.6、PowerShell。使用短路徑，直接從儲存庫根目錄執行。無須 Node、雲端帳號、Kaggle 或模型金鑰。

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-review.txt
.\.venv\Scripts\python.exe -I -B launch_review.py --check
.\.venv\Scripts\python.exe -I -B launch_review.py --port 8792
```

打開 http://127.0.0.1:8792/?view=progress ，帳號為 `reviewer`，每次啟動從終端讀取隨機密碼。與正式開發環境並行時使用 `--port 8792`，以不同瀏覽器設定檔隔離同主機 Cookie。Ctrl+C 結束。不要把終端密碼貼入對話。

## 閱讀順序

1. [系統與協議](docs/SYSTEM.md) 追一次交件，辨認 S／E／M／H 的權限。
2. [成果與證據](docs/RESULTS.md) 對照官方收據、主張與評審分歧。
3. [接手與審查](CLAUDE.md) 依檔案找程式、核對快照與已知風險。
4. [運行、Azure、回復](docs/OPERATIONS.md) 說明受限附件、啟動器差異、備份邊界。
5. [狀態](docs/STATUS.md) 和 [歷史決策](docs/DECISIONS.md) 供追溯。其餘舊文件依各自日期閱讀，歷史主機路徑、授權、配額與部署狀態不能當成現在的設定。

庫內可以直接讀取去識別化研究原稿與評審資料。逐列預測、研究程式與受限證據另以 AES-GCM 加密，金鑰由持有人保管。普通模式能核對科研進展，逐檔驗算和完整圖譜註解需要金鑰。請勿公開本庫或把資料轉傳至未獲授權的服務。
