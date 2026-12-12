# 官方源碼盤點與維護策略

2026-11-14。來源以 [upstream-lock.json](../config/upstream-lock.json)、[release refs](../evidence/2026-11-14/release-refs.json) 與 [source manifest](../evidence/2026-11-14/source-manifest.json) 為準。所有模組均為文字閱讀，沒有 import／執行。下表的「已確認」只表示該版本程式的行為，不代表本機跑通；結論適用於已查量化路徑，不外推整個 Repository 沒有其他功能。

## A. RD-Agent：入口與實際資料流

```text
app.cli / fin_factor
  → FactorRDLoop(RDLoop)
  → direct_exp_gen: HypothesisGen.gen(trace, plan)
                   → Hypothesis2Experiment.convert(hypothesis, trace)
  → coding: Developer.develop(exp) / QlibFactorCoSTEER = FactorCoSTEER
       → RAGEvoAgent: 知識查詢 → 實作 → evaluator → 成功/失敗經驗更新
  → running: QlibFactorRunner.develop(exp)
       → 缺少結果的 based_experiment 先遞迴執行基準
       → process_factor_data → Feature Parquet
       → QlibFBWorkspace.execute → Docker/Conda qrun → read_exp_res.py
  → feedback: Experiment2Feedback.generate_feedback(exp, trace)
  → record: Trace.sync_dag_parent_and_hist((exp, feedback), loop_id)
```

- **Research／Experiment：** `Hypothesis` 描述研究主張；converter 建立 `FactorTask`（name／description／formulation／variables）及 `QlibFactorExperiment`。Experiment 包含子任務、子 workspace、實驗 workspace、based experiments、result、stdout 等，不是單一報告字串。Research 是這段程式行為的分類，不假設存在同名服務。[S02]、[S04]、[S06]、[S07]。
- **Development：** CoSTEER 是內層多次程式演進；外層 `evolving_n` 預設值不能取代對 coder 的 `max_loop`／factor 執行次數的計帳。[S08]、[S09]。
- **Feedback：** 需區分因子是否可執行／輸出格式等 coder feedback，及外層科研假設回饋。外層 factor summarizer 送 LLM 的重點數值包含 IC、含成本超額年化報酬與最大回撤；LLM 的 replace-best decision 不是獨立科學核驗。[S10]。
- **Knowledge Base：** Trace 的歷史與 DAG、CoSTEER 的成功／失敗實作經驗、graph／vector 類別是不同層次。`KnowledgeBase.load/dump` 與 CoSTEER RAG 的持久化需路徑；預設沒有路徑不能假設已持久共享。相似經驗檢索有 embedding 呼叫路徑。通用設定的 `knowledge_base_path` 字段也不代表 RDLoop 自動建立多使用者記憶服務。[S04]、[S11]、[S12]、[S21]。
- **Scheduler／恢復：** `LoopMeta` 收集公開步驟，`LoopBase` 透過 queue、semaphore 與 worker coroutine 排程；`feedback`／`record` 強制序列化。`step_n`、`loop_n`、timer 有停止機制；不帶 `loop_n` 預設可持續迭代。每步 dump 並可 load／checkout，並非通用外部 job lease。量化 joint loop 的 action selector 選 factor/model；data_science 的 TraceScheduler 選父研究分支，不要混稱外部分工系統。[S03]、[S05]、[S13]。

原生 UI interaction queues 允許人類調整初始配置、假設、回饋；這和不同使用者的 Agent 帶算力、獨立領件／授權／離線恢復並不是同一契約。[S02]。

恢復也有保存風險：`LoopBase.load(checkout=True)` 會截短來源中的較晚日志，而 app 預設 checkout=True。未來接續應指定新的 checkout 路徑並保留原證據；不能直接對封存原件採預設恢復。[S03]。

## B. Qlib：資料、基準、執行與結果

1. `QlibFBWorkspace.execute` 使用 `MODEL_COSTEER_ENV_TYPE` 決定 Docker／Conda（目前 ModelCoSTEERSettings 預設為 conda），由 qrun 渲染工作目錄中的 YAML，再跑 `read_exp_res.py`，讀 `qlib_res.csv` 與 `ret.parquet`。資料生成仍有硬接 Docker 的路徑，不能認定選 conda 就完全不用 Docker。它不是直接信任作者的文字結果。[S14]、[S19]。
2. 原生 Dockerfile 使用 PyTorch 2.2.1／CUDA12.1 基底，checkout Qlib `2fb9380...`；Conda prepare 也釘選同一 Qlib Commit。上游大部分 Python 轉移依賴及 base tag 沒有完整 hash lock；單釘 Repository 不等於整個環境固定。[S15]、[S16]、[S29]。
3. Qlib provider 不是直接拿一個任意 CSV 就可用：需日頻 calendar、instruments、features 等一致資料，以及股票池／基準行情。因子開發經 `generate.py` 匯出 HDF5 key=`data`、六欄 `$open/$close/$high/$low/$volume/$factor`。全量從 2008-12-29 起；debug 為 2018–2019 的前 100 個 instrument。預設 qrun 的 train 2008–2014、valid 2015–2016、test 2017–2020-08-01；資料可用範圍與暖機缺值需實際檢查。[S17]、[S18]、[S19]、[S26]。
4. RD-Agent 的 baseline 用 `plan` 的 ALPHA20 表達式與名稱，交給 Alpha158DL；不等同標準 Qlib Alpha158 158 欄配置。兩個原生 factor YAML 在前處理上也有差異，不能把候選與 baseline 的指標差直接歸因於「新增因子」；首次只驗流程。[S17]、[S20]、[S27]。
5. 新因子先在子 workspace 產生 `result.h5`，`process_factor_data` 檢查 workspace 與 `CoSTEERMultiFeedback`，整理 `(datetime, instrument)` MultiIndex，再合併／去重與存 `combined_factors_df.parquet`。Runner 可能先跑基準，故 1 loop 可能有 2 次訓練。[S06]、[S18]、[S22]。
6. 舊 worker 的 `qrun` 入口是 `qlib.cli.run:run`，不是本次最新樹下的 `qlib/workflow/cli.py`；經 task_train／model.fit，建立模型／dataset 記錄，再跑 SignalRecord／SigAnaRecord／PortAnaRecord。原生結果讀取腳本在其 store 內挑最新已完成 recorder，並非由穩定提交 ID 指定，所以未來不能讓多外部 job 共用一個未隔離 store。[S23]、[S24]、[S25]。

**隱含副作用已查到：** `get_data_folder_intro()` 缺少資料目錄時會呼叫生成器；生成器呼叫 QTDockerEnv.prepare；prepare 缺少 cn_data 就下載。僅初始化 Scenario 也可能走到資料準備。故本次沒有呼叫原生 health_check／Scenario／prepare，更沒有把「初始化沒訓練」當安全的純讀操作。[S16]、[S19]。

## C. 外部接入的具體接縫與尚未驗證項

### 工作契約／Adapter

已確認 `import_class` 載入 dotted paths；FactorBasePropSetting 的 `QLIB_FACTOR_` 前綴允許替換 coder 等類別。候選 `ExternalFactorDeveloper(Developer)` 可接收 exp、輸出工作包，等待本機交件，轉回 FactorFBWorkspace，再**使用既有 evaluators 建立實際 feedback**，交回 Runner。不可手造一個 success feedback 當已驗證。[S02]、[S07]、[S22]。

這只是設計可行性：同步 `develop()` 的等待、逾時、LoopMeta step snapshot、workspace checkpoint、失敗恢復都尚未測。若需要完全非阻塞、長期離線工作，可能必須包覆 Loop driver，或提出上游最小修補。外部 compute 若只交分數，現有 runner 不會自動變成安全結果匯入器；應另做經驗證的 runner／artifact translator，而不是將對方 pickle 塞入 Trace。

### 自訂 LLM Backend

`LLM_SETTINGS.backend` 預設 LiteLLMAPIBackend；factory 可載入外部 Backend 類別，無需立刻 Fork。BaseAPIBackend 抽象方法包含 chat、embedding、token 計算與 schema 支援；chat 內部返回 `(content, finish_reason)`，上層處理 JSON／cache／auto-continue／retry。CLI 多餘說明、工具事件、stdout／stderr、結束原因、重試副作用與重複科研 Session 都必須處理。[S21]、[S28]。

**推測而非既有能力：** 可設計 CLI chat bridge，但沒有現成「只填 luna executable」的原生配置。它不等於獨立研究參與者，也不提供 embedding。只替換 Developer 可讓 Luna 有明確貢獻身分，但 proposal／convert／Feedback 仍會走各自原生 LLM 呼叫。兩路線解決不同問題，可以分階段組合，不能互相當成功證據。

**目前最實際阻礙：** 本機 Docker server 不可用，WSL 查詢逾時；Luna 只有舊專案中可查到的 Codex CLI model 呼叫經驗，現在模型可用性未測。外部程式的執行隔離與簽章 checkpoint 的信任邊界仍需設計。[環境證據](../evidence/2026-11-14/environment.json)、[S06]、[S30]。

## D. 維護方式比較

| 方式 | 適合用途 | 維護成本／限制 | 本階段決定 |
|---|---|---|---|
| 固定 release／Commit 依賴 | 穩定 API 與重現來源 | release 不鎖全部轉移依賴、base image、資料；仍要 lock／digest 與升級測試 | 採源碼釘選，尚未安裝 |
| 獨立 Adapter package | 利用現有 Developer／Runner／Backend hook | 要維護物件／Feedback 相容性；可能有私有 API 與阻塞邊界 | 優先提案，尚未寫實作 |
| Git Submodule | 需要完整、可審核的固定上游 checkout | 新手 clone／CI／遞迴更新更複雜，無法解決依賴／任意擴充；與 Adapter 可並用 | 暫不需要 |
| Fork | hook 不足的持久等待、安全結果匯入或流程變更 | 要跟上游合併／修補與安全更新；不應順便重構整個引擎 | 有可重現阻礙後再決定 |

上游升級提案應列：舊／新 Commit、變更面、Adapter 契約測試、序列化／資料 schema 變化、環境與成本影響及回退方式。不可自動更新 main／latest。RD-Agent 與 Qlib 此次讀到的 license 都為 MIT；若未來實際再散布，保留原 license／notice，本次沒有複製為本專案核心程式。

## 官方來源索引

以下連結由已下載檔案定位實際行號；每個 URL 固定 Commit。樹清單用於找模組，**不代表清單裡每個檔案都已閱讀**；精確取樣內容見 source-manifest。

| 引用 | 固定版本模組 | 定位 |
|---|---|---|
| [S01] | `RD-Agent/rdagent/app/cli.py` | L83 |
| [S02] | `RD-Agent/rdagent/components/workflow/rd_loop.py` | L31 |
| [S03] | `RD-Agent/rdagent/utils/workflow/loop.py` | L86 |
| [S04] | `RD-Agent/rdagent/core/proposal.py` | L141 |
| [S05] | `RD-Agent/rdagent/scenarios/qlib/proposal/quant_proposal.py` | L46 |
| [S06] | `RD-Agent/rdagent/components/coder/factor_coder/factor.py` | L77 |
| [S07] | `RD-Agent/rdagent/app/qlib_rd_loop/conf.py` | L52 |
| [S08] | `RD-Agent/rdagent/components/coder/CoSTEER/__init__.py` | L20 |
| [S09] | `RD-Agent/rdagent/components/coder/CoSTEER/config.py` | L6 |
| [S10] | `RD-Agent/rdagent/scenarios/qlib/developer/feedback.py` | L54 |
| [S11] | `RD-Agent/rdagent/core/knowledge_base.py` | L10 |
| [S12] | `RD-Agent/rdagent/components/coder/CoSTEER/knowledge_management.py` | L356 |
| [S13] | `RD-Agent/rdagent/scenarios/data_science/proposal/exp_gen/trace_scheduler.py` | L18 |
| [S14] | `RD-Agent/rdagent/scenarios/qlib/experiment/workspace.py` | L13 |
| [S15] | `RD-Agent/rdagent/scenarios/qlib/docker/Dockerfile` | L1 |
| [S16] | `RD-Agent/rdagent/utils/env.py` | L1544 |
| [S17] | `RD-Agent/rdagent/scenarios/qlib/experiment/factor_template/conf_baseline.yaml` | L1 |
| [S18] | `RD-Agent/rdagent/scenarios/qlib/developer/factor_runner.py` | L25 |
| [S19] | `RD-Agent/rdagent/scenarios/qlib/experiment/utils.py` | L13 |
| [S20] | `RD-Agent/rdagent/utils/qlib.py` | L4 |
| [S21] | `RD-Agent/rdagent/oai/llm_utils.py` | L35 |
| [S22] | `RD-Agent/rdagent/scenarios/qlib/developer/utils.py` | L29 |
| [S23] | `qlib-runtime/qlib/cli/run.py` | L152 |
| [S24] | `qlib-runtime/qlib/model/trainer.py` | L42 |
| [S25] | `RD-Agent/rdagent/scenarios/qlib/experiment/factor_template/read_exp_res.py` | L18 |
| [S26] | `RD-Agent/rdagent/scenarios/qlib/experiment/factor_data_template/generate.py` | L1 |
| [S27] | `qlib/examples/benchmarks/LightGBM/workflow_config_lightgbm_Alpha158.yaml` | L1 |
| [S28] | `RD-Agent/rdagent/oai/backend/base.py` | L353 |
| [S29] | `RD-Agent/requirements.txt` | L1 |
| [S30] | `RD-Agent/rdagent/core/serialization.py` | L70 |
| [S31] | `RD-Agent/docs/installation_and_configuration.rst` | L2 |
| [S32] | `RD-Agent/pyproject.toml` | L32 |
| [S33] | `qlib/pyproject.toml` | L23 |
| [S34] | `qlib/docs/start/installation.rst` | L34 |

[S01]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/app/cli.py#L83
[S02]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/components/workflow/rd_loop.py#L31
[S03]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/utils/workflow/loop.py#L86
[S04]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/core/proposal.py#L141
[S05]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/qlib/proposal/quant_proposal.py#L46
[S06]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/components/coder/factor_coder/factor.py#L77
[S07]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/app/qlib_rd_loop/conf.py#L52
[S08]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/components/coder/CoSTEER/__init__.py#L20
[S09]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/components/coder/CoSTEER/config.py#L6
[S10]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/qlib/developer/feedback.py#L54
[S11]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/core/knowledge_base.py#L10
[S12]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/components/coder/CoSTEER/knowledge_management.py#L356
[S13]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/data_science/proposal/exp_gen/trace_scheduler.py#L18
[S14]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/qlib/experiment/workspace.py#L13
[S15]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/qlib/docker/Dockerfile#L1
[S16]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/utils/env.py#L1544
[S17]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/qlib/experiment/factor_template/conf_baseline.yaml#L1
[S18]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/qlib/developer/factor_runner.py#L25
[S19]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/qlib/experiment/utils.py#L13
[S20]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/utils/qlib.py#L4
[S21]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/oai/llm_utils.py#L35
[S22]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/qlib/developer/utils.py#L29
[S23]: https://github.com/microsoft/qlib/blob/2fb9380b342556ddb50a4b24e4fe8655d548b2b8/qlib/cli/run.py#L152
[S24]: https://github.com/microsoft/qlib/blob/2fb9380b342556ddb50a4b24e4fe8655d548b2b8/qlib/model/trainer.py#L42
[S25]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/qlib/experiment/factor_template/read_exp_res.py#L18
[S26]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/qlib/experiment/factor_data_template/generate.py#L1
[S27]: https://github.com/microsoft/qlib/blob/54355232463878d2eebb91fe0ee5fa7fa1f5976c/examples/benchmarks/LightGBM/workflow_config_lightgbm_Alpha158.yaml#L1
[S28]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/oai/backend/base.py#L353
[S29]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/requirements.txt#L1
[S30]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/core/serialization.py#L70
[S31]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/docs/installation_and_configuration.rst#L2
[S32]: https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/pyproject.toml#L32
[S33]: https://github.com/microsoft/qlib/blob/54355232463878d2eebb91fe0ee5fa7fa1f5976c/pyproject.toml#L23
[S34]: https://github.com/microsoft/qlib/blob/54355232463878d2eebb91fe0ee5fa7fa1f5976c/docs/start/installation.rst#L34
