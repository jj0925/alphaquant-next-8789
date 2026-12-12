# 待審：下一個最小實驗

2026-11-14。**以下全部是提案，未核准、未實作，也沒有排入自動執行。** 完成本階段後停止。所有失敗占額，不藉修復重開 Session 或追加 fit。

## 建議下一項：單件外部工作契約，0 fit

目的：先回答「一個真正獨立的本機 Luna CLI，能否按版本取工作、交件並由新程序接續？」不把模型提分或原生科研循環混進這個問題。

### 做法

1. 用新專案的私有 run 目錄，凍結 1 份 JSON 工作包：work ID、contract version、engine ID、parent／context digest、允許的檔案與停止條件。只含合成 metadata 及公開因子介面，不帶舊研究或真金融資料。
2. 建立最小檔案式 Adapter 原型；不開 HTTP／公網，也不先做平台 UI。一次性 claim／交件與冪等需有明確狀態，舊版本交件被拒絕。
3. 只啟動 1 個乾淨 Luna CLI Session，使用現有 Codex CLI 的 Luna 模型選項；實際 command flags 要在當時的 CLI 說明核對，不直接抄舊 driver 的信任／權限旗標。它可讀工作、交 `factor.py` 文字與 result manifest；本實驗不執行該程式。
4. manifest 區分程式交付、作者自報與未執行結果；不接受宣稱「已驗證」就改狀態。記錄 request、原生 stdout／stderr／usage、exit code、檔案 SHA-256 及工作狀態。
5. 關閉 Session，由另一個**一般程序**讀回已提交狀態；不開第二個 LLM Session。做重複交件、竄改 bytes、錯 parent、逾時後交件的拒絕測試。

這項只驗證工作交換。尚不能證明 `FactorTask`／`CoSTEERMultiFeedback` 可被 Runner 接受、因子正確、Qlib 可執行，或 Agent 理解研究內容。

### 待核准的資源上限

| 項目 | 建議額度／估計 |
|---|---|
| 外部工程、驗收及報告 | 2–4 小時估計；工程助手 1M input 含 cached／15k output 作停止上限，800k／12k 後只收尾 |
| Luna | 最多 1 Session、300k input 含 cached／8k output、10 分鐘；失敗不重開 |
| 本機執行 | 2 CPU、4 GiB RAM、1 GiB 新增磁碟上限；不執行交付程式 |
| 其他 | 0 fit、0 回測、0 新付費 API、0 公網／跨設備測試、0 資料／模型／映像下載 |

input／output 是待審停止預算，不是費用或精確硬閘。CLI／工程事後用量可能延遲，實作時應有 step／wall-time 停止、token 保留與超額留痕。CLI 使用現有訂閱也不代表模型在本機離線推理；本實驗不新增 API 供應商或雲端運算資源。

### 通過條件

- 產物來自實際獨立 CLI，不是工程腳本冒充研究者。
- work ID、輸入版本／digest、作者、程式 digest、提交狀態、原生用量能一一對上。
- 新程序能取回相同交件；重複／竄改／錯 parent／過期案例有明確結果。
- 0 fit／回測，無讀取舊私有材料，無執行提交的程式；不把 schema 通過稱為科研驗證。
- 留下成功與負面結果，交付後停止，不自動進入下面的原生循環。

## 原生科研單循環：另外一項未授權方案

這部分回答首次 native reproduction 如何安排，**不是上項通過後的自動下一步**。

### 先決條件與尚未解決的阻礙

1. Docker Engine 可用、Linux／WSL 環境實測通過；目前兩項都未證實。預設基底是 CUDA PyTorch 映像，即使用 CPU 訓練仍可能下載很大的映像。CPU-only 替代映像會是環境變體，需另標記，不冒稱完全原生環境。
2. Host RD-Agent 與 Qlib worker 使用分開、完整解析的依賴鎖。先跟 RD-Agent 的 worker Commit `2fb9380...`，保存 base image digest、pip freeze／wheel hashes；最新 Qlib 升級另開相容性議題。
3. 原生量化流程依賴 chat，CoSTEER 經驗檢索在有相似候選時也可能呼叫 embedding。**目前只用本機 Luna CLI 的限制下，原生 APIBackend 不能直接使用它。** 若日後做 chat Backend bridge，屬於原生編排＋自訂推理橋，應獨立標記，不能稱完全未修改的 native baseline。embedding 必須有獨立、獲准且已驗證的方案；不能暗中改用付費 API、虛構向量或默默停用記憶。現階段不選型、不下載模型。
4. 先核對有授權的 Qlib 日頻快照是否已存在；沒有時，下載 URI、來源條款、大小、digest 與空間另行確認。不掃描／複製舊專案資料。不用原生 `prepare()` 偷渡下載。
5. 整個 Worker 放隔離環境，涵蓋 host factor.py 執行；不只隔離 qrun。新 run 私有資料、cache、MLflow、artifact signing key 與工作區分開，生成程式不可取得憑證、Docker socket 或舊專案掛載。

### 最小科學場景

- `fin_factor`，1 外層 loop、1 Worker，固定 LightGBM／CSI300／SH000300、原生 ALPHA20 基準；不切到 fin_quant／模型搜尋。
- 先以原生預設切分（train 2008–2014、valid 2015–2016、test 2017–2020-08-01）安排工程重現；若容量要求裁切期間，先凍結新配置並標為縮小工程場景，不能稱官方 benchmark 重現。
- 使用原生 proposal／Experiment／Coder／Runner／Feedback；若 proposal 給多個 factor，保存完整原文與 task count。最小預算只接受一個 task；超出即停止回報，不由外部工程師代選研究方法或悄悄刪 task。
- 原生 runner 可能先遞迴執行 baseline，再跑 candidate：**1 loop 不等於 1 fit**。最多 2 fit attempts（各一），失敗占額，不重訓；因子執行／Coder 修正另限 2 次演進與 10 次因子執行，不能混成 fit 計數。
- 保存渲染後 YAML、資料與欄位／股票池 digest、HDF index／key／日期、因子原碼、特徵 Parquet、Qlib recorder ID、模型、預測、IC／Rank IC、成本回測及原生 Feedback。不同來源分開，作者文字不改客觀數值。
- 結束後只用新程序讀 snapshot、Trace、manifest 與 Recorder；指定新 checkout 路徑，避免預設 checkout=True 截短來源日志。0 新 fit／LLM 恢復檢查。這是狀態恢復，不叫重訓核驗。需獨立重訓時必須另外核准第 3 fit。

### 待審預算與驗收

| 項目 | 保守規劃，不是已量測需求 |
|---|---|
| 安裝／資料準備 | 2–4 小時估計；20 GiB 新增空間估額，下載前依實際大小重估，不足就停止 |
| 原生研究運算 | 1 Worker、4 CPU、8 GiB RAM；GPU 0；最多 60 分鐘 wall time（不含安裝） |
| 科研 LLM | chat ≤30 次、300k input 含 cached／20k output；embedding ≤10 次／50k input；CLI Session 數不能與 API call 數混算，實際 bridge 路由需先審核 |
| 科研訓練 | ≤2 fit attempts；原生基準及候選各含一次回測；無 Kaggle、真實交易、公網或第二設備 |
| 外部工程／驗收 | 另估 4–8 小時；建議 2M input／25k output，1.6M／20k 後僅收尾；不含前項 Adapter 試驗 |

上限不足就記錄未完成，不增加輪次、Session 或 fit。原生的 timer／step limit 不保證所有子程序即時停下；須先驗收外層程序終止、qrun 計數及未知執行不自動重送，否則不啟動。

通過看完整閉環與 provenance：有假設、程式、基準／候選實際指標、Feedback、Trace、同一 recorder 的結果讀回，且新程序恢復不重訓。負收益或劣於基準仍可通過工程驗收；不得以一個循環宣稱盈利、合作效益、獨立結果可信度或跨使用者可行性。

完全原生支援的 LLM 來源尚未定案、只允許 Luna 時的 bridge／embedding 缺口，以及 Docker／WSL 現況，都是執行 gate；本報告不把它們當已解決。
