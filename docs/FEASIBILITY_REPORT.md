# AlphaQuant Participatory：啟動與可行性盤點

2026-11-14。**建議以固定版本的 RD-Agent＋Qlib 作科研執行基礎，在外圍增加參與契約與 Adapter；目前不需要先 Fork。** 但「本地 Agent 交程式」比「不同使用者自主領工作、帶算力交可信結果」容易很多，不能把前者當作後者已完成。

本次已建立獨立 Repository 與 Python 環境，實讀官方源碼；沒有安裝科研依賴、執行 LLM／訓練／回測。以下 **已確認** 指釘選程式與本機探測；**建議／待驗證** 指尚未執行的設計。詳細呼叫鏈與引用見 [SOURCE_AUDIT](SOURCE_AUDIT.md)。

## 1. RD-Agent 現在已經能完成什麼？

**已確認：** 量化入口有 `fin_factor`（因子）、`fin_model`（模型）、`fin_quant`（因子／模型聯合演進）與 `fin_factor_report`（報告萃取）。共同流程把假設與既有 Trace 轉為 Experiment／子任務，Coder 產生及修正程式，Runner 執行 Qlib，Feedback 比較結果，再記入研究歷史。並非只是一組角色 Prompt。[官方 CLI](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/app/cli.py)、[RDLoop](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/components/workflow/rd_loop.py)。

內層 CoSTEER 有實作→評估→再修正及成功／失敗經驗檢索；外層 Trace 保存 Experiment、Feedback 與父節點。LoopBase 有步驟快照、恢復、並行上限。這些適合復用為科研迭代與本機接續的基礎。Knowledge Base 持久化仍取決於路徑設定；不能只看類別名稱就認定已有跨使用者共享記憶。[CoSTEER](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/components/coder/CoSTEER/__init__.py)、[Trace](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/core/proposal.py)、[LoopBase](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/utils/workflow/loop.py)。

**Scheduler 的實際範圍：** 量化流程使用內部 asyncio 佇列／semaphore；`fin_quant` 的 bandit／LLM／random 選 factor 或 model。另一個 `TraceScheduler` 位於 data_science，選擇要擴展的研究分支。它們不是使用者自帶 Worker 的領件、租約與算力市場。[quant proposal](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/qlib/proposal/quant_proposal.py)、[TraceScheduler](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/data_science/proposal/exp_gen/trace_scheduler.py)。

## 2. 外部 Agent 參與能力差在哪裡？

**已確認的邊界：** 目前查到的量化呼叫鏈由 RD-Agent 建立、持有並呼叫 Developer／Runner；不是外部 Agent 自主取工作再交件。UI 已有使用者互動入口，仍不能據此認定存在我們需要的多使用者科研協定。

**建議新增：** 工作及貢獻的穩定 ID、版本／父成果 digest、參與者與資源身分、可領工作的能力條件、claim／期限／冪等、結果包與獨立核驗、共享範圍及更正附錄。科研協調者如何動態分工是另待實驗的組織政策，不應先寫死成固定職稱或全部由平台工程者代決定。

通用契約應使用引擎中立資料；RD-Agent Adapter 才負責轉成其 `Hypothesis`、`FactorTask`、`QlibFactorExperiment` 等物件。未來其他引擎不必假裝自己是 RD-Agent。

## 3. 可以復用什麼，哪些必須新增或修改？

| 部分 | 建議處理 | 確認程度 |
|---|---|---|
| 假設→Experiment、CoSTEER、Feedback／Trace | 優先復用原生流程 | 原始碼已確認，未運行 |
| Qlib 資料處理、LGBModel、Recorder、指標與回測 | 復用其配置及執行流程 | 原始碼已確認，未運行 |
| 外部 Luna 交程式 | 用設定指定獨立 `Developer.develop(exp)` Adapter | 擴充入口已確認，相容性待測 |
| 外部自帶算力交結果 | 另設 Runner／結果匯入 Adapter，保存來源與核驗狀態 | 設計推測；沒有現成通用匯入保證 |
| 多使用者工作契約、權限、租約、跨引擎記憶 | 在外圍新增 | 需求尚未實作 |
| 上游核心 | 初期維持原 Commit；僅遇具體阻礙才提小修補或 Fork | 本次未修改 |

可設定 `hypothesis_gen`、`hypothesis2experiment`、`coder`、`runner`、`summarizer` 的 dotted class path，是獨立 Adapter 可行的主要證據。但量化 Runner 會要求 workspace 與 `CoSTEERMultiFeedback`，不能只塞一份自報分數 JSON。[設定](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/app/qlib_rd_loop/conf.py)、[process_factor_data](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/qlib/developer/utils.py)。

## 4. 第一次原生科研循環怎麼測？

**建議選 `fin_factor` 的單次外層循環，固定 LightGBM，比較基準因子與一次新因子實驗。** 先不做模型共同演進、金融報告萃取或多人競爭。RD-Agent 的基準預設是 `ALPHA20` 經 Alpha158DL 載入，不等同 Qlib 常見的完整 Alpha158 benchmark；兩者應分開記錄。[ALPHA20](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/utils/qlib.py)、[原生基準配置](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/qlib/experiment/factor_template/conf_baseline.yaml)。

原生資料是 Qlib 中國日頻 provider、CSI300 股票池及 SH000300 基準；因子開發另需 `daily_pv.h5`，含開高低收量及復權欄位。原生成器的全量／debug 範圍並不相同，不能把 debug 小樣本分數當正式結果。訓練後由 SignalRecord、SigAnaRecord、PortAnaRecord 產生預測、IC／Rank IC 與含成本回測，Feedback 再讀數值比較。[資料生成](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/qlib/experiment/factor_data_template/generate.py)、[Qlib 訓練](https://github.com/microsoft/qlib/blob/2fb9380b342556ddb50a4b24e4fe8655d548b2b8/qlib/model/trainer.py)。

完整「原生科研循環」需要 LLM、fit 與回測，超出本次授權；目前只有盤點。只用本機 Luna CLI 的限制下，仍須先驗證 chat Backend bridge，並解決必要 embedding 來源；屆時是原生編排加推理橋接，不能稱為完全未修改的原生對照。現有 CLI 尚不能原封不動接入。

## 5. 接本機 Luna CLI 最重要的困難？

| 路線 | 能做到什麼 | 主要限制 |
|---|---|---|
| **外部工作契約＋Developer Adapter（優先）** | Luna 收到明確任務，在私有目錄交 `factor.py`／說明，再由既有檢查及 Qlib 處理 | 要補實際 evaluators／Feedback 物件、恢復、逾時及重複交件；僅替換 Coder 不會讓其餘 RD-Agent 步驟免用 LLM |
| **自訂內部 LLM Backend** | 保留原生編排，將 chat 請求轉交 CLI；後端本身也可放外部 package，不必改核心 | CLI 要模擬 message／JSON schema／finish reason／token／重試／快取語意；chat CLI 不提供 embedding。這只換推理供應方式，沒有解決外部參與組織 |

Backend 的動態載入與抽象介面已確認，但 CLI bridge 未寫、未測。[APIBackend factory](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/oai/llm_utils.py)、[Backend 介面](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/oai/backend/base.py)。

**最大的技術風險是執行與信任邊界。** `FactorFBWorkspace` 預設在主機執行 `factor.py`；只有 Qlib 實驗另走 Docker／Conda。將外部程式丟進現有 Runner 並不自動得到完整沙箱。原生簽章 pickle 也不是跨使用者安全交換格式。初期應隔離整個 Worker，交換程式文字／資料格式與 manifest，保留驗證者執行產物，避免共享 signing key。[因子執行](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/components/coder/factor_coder/factor.py)、[序列化](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/core/serialization.py)。

本機 PATH 有 Codex CLI、沒有獨立 `luna` 命令。唯讀核對舊 driver 可見過去以 Codex CLI 指定 `gpt-6-luna`；這是可復用的呼叫經驗，不是本次確認模型可用。沒有啟動 CLI Session。

## 6. 下一個最小實驗需要多少資源、如何驗收？

**建議先核准零 fit 的單件 Adapter 契約試驗**，因為目前 Docker／WSL 未就緒、原生 LLM 來源未選。預估工程 2–4 小時、本機 2 CPU／4 GiB RAM／1 GiB 新增空間、最多 1 個 Luna Session（300k input 含 cached／8k output／10 分鐘），0 fit／0 回測／0 資料或映像下載；工程助手另建議 1M input／15k output 上限，均為待審估計。

驗收是「一個真 CLI 參與者取到有版本的工作、交出可解析的因子程式；斷開後可按 ID 讀回；重複交件不重複入帳；竄改／錯 parent 被拒絕」。使用合成 metadata，不執行其程式。這只驗證參與契約，不叫原生科研成功。

後續若核准原生單循環：建議單 Worker、4 CPU／8 GiB RAM、CPU-only、兩次 fit attempts（基準＋候選，失敗占額），最多 60 分鐘研究運算、20 GiB 安裝／資料空間估額；chat 30 次／300k input／20k output，embedding 10 次／50k input 作停止上限，不保證足夠。首次依賴／映像／資料準備另估 2–4 小時，下載前須核對大小及授權。驗收看完整 provenance、原生指標、Feedback／Trace 和零 fit 的新程序恢復，不要求提分。詳見 [待審方案與停止條件](NEXT_EXPERIMENT.md)；不會自動接著執行。

## 版本、環境及上游維護結論

- **釘選：** RD-Agent v1.0.0 `484776c211e4fbbeef03e0ec00d6bbee7362a4f4`；Qlib v0.9.8 `54355232463878d2eebb91fe0ee5fa7fa1f5976c`。但 RD-Agent 原生 Docker／Conda 釘選 Qlib **`2fb9380b342556ddb50a4b24e4fe8655d548b2b8`**；第一次 native replay 應先跟此相容鏈，不默默升級。[Dockerfile](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/qlib/docker/Dockerfile)、[Conda 路徑](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/utils/env.py)。
- RD-Agent 宣告 Python ≥3.10、README 指 3.10／3.11 有 CI；Qlib metadata 宣告 ≥3.8。Qlib 安裝文字仍有「到 3.8」的舊敘述，不能用它否定 metadata。建議研究 Worker 用 Linux Python 3.10；Windows 可做外層協調，WSL2／Linux Docker 為候選，整套 Windows native 相容性未驗證。[RD metadata](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/pyproject.toml)、[Qlib metadata](https://github.com/microsoft/qlib/blob/54355232463878d2eebb91fe0ee5fa7fa1f5976c/pyproject.toml)。
- **本機實測：** Windows build 26100；新 venv Python 3.10.6；Git 2.46.2；Docker Client 27.3.1、Engine 無法連線；WSL status／list 各 8 秒逾時；Conda 不在 PATH。沒有動服務、安裝依賴或驗證訓練。磁碟當時約 47.53 GiB 可用，不代表上述空間估額已通過容量測試。
- **維護策略：** 固定版本解決來源漂移，Adapter 解決擴充，兩者一起用。Submodule 可保留精確源碼 checkout，但增加 clone／CI／更新操作，且不能鎖 Python 轉移依賴；目前小型文字快照足夠。Fork 會增加合併與安全維護成本，但若確需可持久等待外部結果、或安全匯入結果且現有 hook 不足，就應提出最小 patch／Fork，而不是繞過限制。詳見來源附錄的比較表。

**本階段完成後停止，等待審閱。** 版本釘選不等於環境已跑通；單機契約測試也不等於跨設備、多使用者科研或研究效益驗證。
