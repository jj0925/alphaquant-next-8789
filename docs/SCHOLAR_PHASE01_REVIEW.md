# Scholar Phase 01 ｜ 人工架構驗收

完成次序為 A 既有工程盤點、B Scholar 定位、C 身分與 Session、D SRP、E 能力授權。使用 [Scholar Architecture v0.2](SCHOLAR_ARCHITECTURE_V02.md) 為可修訂架構基準。實作以新增本機 Python／SQLite 介面為限，R1～R3 程式、既有事件及凍結快照沿用原版本。

| 交付 | 位置及實際範圍 |
|---|---|
| A 既有工程映射 | [Existing Capability Mapping](SCHOLAR_PHASE01_MAPPING.md)，逐項列來源、已驗證能力、缺口與遷移影響。 |
| B～E 設計 | [身分、SRP、能力與交接契約](SCHOLAR_PHASE01_CONTRACTS.md)，含 S 與 E／M／O／H 的最小介面。 |
| 本機實作 | [scholar_phase01.py](../scripts/scholar_phase01.py)。可信任主程式解析外部 principal。Scholar 可建立多項 Research、開啟／結束 Session、關聯續行備註、發現及使用授權 R2 工具、驗證草稿、正式提交及讀回 Revision。 |
| 機器可讀契約 | [SRP v0.1 Schema](../config/scholar/v0.1/srp.schema.json) · [工具能力及錯誤](../config/scholar/v0.1/capabilities.json)。 |
| 執行證據 | [Phase 01 測試輸出](../runs/scholar-phase01/eee9eecf73664f25ba89e919db7218ce/tests.txt) · [R3 回歸輸出](../runs/r3-v1/acceptance/225fabdd27174fc68ad074f6fbb98a39/tests.txt)。 |
| SRP 樣本 | [Revision 1，無附件](../runs/scholar-phase01/eee9eecf73664f25ba89e919db7218ce/srp-no-artifacts.json) · [Revision 2，文件、程式與模型描述](../runs/scholar-phase01/eee9eecf73664f25ba89e919db7218ce/srp-with-artifacts.json)。兩者是合成研究內容，不代表 E 已審、附件位元組已取回或已執行。 |

## 已完成與已驗證

- **Phase 01：9 項測試通過。** 一位 Scholar 建立兩項研究，同一研究跨兩段 Session，重新開啟工作空間後保留 ID、事件及續行資訊。正式 SRP 有兩版，後版指向前版，過期基底重送遭拒且舊版仍可讀。
- **所有權與治理。** 第二位 Scholar 嘗試讀取私人研究、事件與提交、開啟／操作他人的 Session、跨擁有者續行或引用，均遭拒絕。不同工具 grant 得到不同 discover 結果。平台在提交時設定 pending_review／private，作者試圖填 E 狀態遭拒，memory.publish 沒有可用權限。
- **附件與證據。** 零附件及含程式／模型 Manifest 皆通過。外部成功聲明與作者摘要分開保存於內容與平台驗證結果。R2 的可定位回應被列為 journal_record_matched，不存在的事件或未納入提交的 Session 遭拒。
- **資料隔離。** 透過新入口在真實探索庫計得 246,008 筆，Holdout、官方 test、外部檔案、operator 路徑及 ATTACH 試探遭拒。凍結資料庫及 manifest 的 SHA-256 仍等於釘選值。
- **R3 相容：9 項既有回歸通過。** 重播、批次、證據及 ResearchHandoff 仍如既有介面運作。兩組測試均在本機，使用合成研究回應和真實 R2 查詢；正式模型呼叫為 0。

重做：

```powershell
.\.venv\Scripts\python scripts\audit_scholar_phase01.py
.\.venv\Scripts\python scripts\audit_r3.py
```

本機接入以 Workspace(path) 為操作者管理的工作空間。provision 登錄受信任 issuer／subject 及工具 grant；for_principal 解析主程式已確認的身分。接著可 create_research、open_session、discover、call、close_session、submit。完整呼叫示例在 [驗收程式](../scripts/audit_scholar_phase01.py)。原型為單一可信任程序，使用獨立的工作空間 SQLite 及 R2 journal；讓第三方直接傳任意身分給 Python 函式不構成認證。

## 已設計、尚未實作及人工審查

- **S 後續**：工作目錄解析、附件內容與摘要驗證、ARM 詳規、完整 Claim 審查、外部程式或實驗執行、跨程序復原及既有 R3 Handoff 匯入。舊 R3 的單次 research_id 不會自動成為新 Research ID。
- **E／M／O／H**：有最小交接契約，本階段尚無接收流程、獨立審查、記憶入庫、外部網路接入或 UI。私人原型的 API 隔離待 O 設計後再做外部及主機層驗證。
- **人工決策**：是否採用獨立 Submission ID 加 Research 內 Revision 的版本模型；E 查閱私有提交及原始日誌的授權範圍；artifact: 由誰解析、保存及證明摘要；共同作者、外部身分綁定與撤銷；正式發布及更正的治理責任。以上未授予任何新可見性或發布權。

Phase 01 先交人工驗收。其後安排 E 初步設計及交接驗證，再決定 Phase 02。

## 待 E 初步設計驗證的接口問題

1. R1 以 Overview Session 解讀既有事件序號，跨 Session 另由 Evidence 定位。審查一項主張時，是否需要穩定 claim_id、結果格／列群或 ARM 段落 selector？
2. 程式、模型與實驗日誌目前只有 Manifest 聲明，E 要獨立驗證時需要哪些可讀檔案、執行身分、環境及輸入摘要？附件雜湊、讀取權限及可重跑性由哪個系統提供？
3. E 的結果可綁 Submission ID、Revision、payload_sha256。對退回後的新版本，是否還需要 finding_id、前次審查的引用與回答位置？
4. S 可提供作者聲明、成功的本機 R2 回應及定位。哪些重算、證據適用性、外部附件完整性或驗證簽發由 E 或其他獨立端產生？
5. E 的判定狀態、審查責任、可見範圍、留存與發布權先保留。哪些欄位可以在最小接入測試中確認，哪些需等多人審查與 M 治理定案？
