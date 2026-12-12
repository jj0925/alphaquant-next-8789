# Scholar Phase 01 ｜ 身分、SRP、能力與交接契約

## S2.1 身分與生命週期

| 身分 | 分配與關係 | Phase 01 狀態及可見性 |
|---|---|---|
| Scholar ID | 平台生成的穩定 ID。受信任接入端將已驗證的 issuer／subject 解析至一個 Scholar。模型名稱、Agent 程序與模型 thread 是執行資訊。 | 本機操作者預先 provision；受信任主程式提供已驗證身分。沒有網路身分驗證或多重外部身分綁定。 |
| Research ID | 平台生成，每項研究一個，固定屬於一位 Scholar。一次研究可有多個 Session 及多個提交版本。 | 當前只含私人所有者、標題及建立時間。Phase 01 研究仍可延續，已有提交不關閉研究。 |
| Session ID | 採用本機 R2 Session ID，由連結表歸屬至 Research。可以指向同研究已結束的前一段 Session。 | active → closed／interrupted。新 Session 可讀取其所有者有權查閱的先前事件與續行備註。正常關閉 Workspace 會將開放段記為 interrupted；程序中斷後可由原所有者在本機標記舊段中斷、開新段。 |
| Submission ID／Revision | 每次正式提交發新 ID。Revision 為 Research 內遞增的整數，supersedes 指向上一版 Submission ID。 | 草稿無正式 ID。正式提交封存為 submitted、pending_review、private。同研究重送須指向目前最新版本，舊版可讀取。 |

平台在讀取及寫入時都依 Research owner 驗權。ID 用於定位。別人的私人資料與不存在的資料都回 not_found。私人事件、原始研究及提交目前只由原所有者的本機介面讀取。SQLite 檔案是可信任主程式的運作資料；擁有主機檔案權限或能在該程序任意執行 Python 的人不受此 API 所有權檢查約束。真正的多租戶部署、撤銷、委派及共同作者政策留待 O、S2 與人工審查。

R2 日誌與身分資料分開儲存，用 Session ID 連結。重新開 Workspace 可以查回先前身分、事件及提交。續行的依據是持久化紀錄，未實作進度自動重建、事件或副作用重放、模型 context 恢復及跨程序協調。

## S3.5 SRP v0.1

[機器可讀 Schema](../config/scholar/v0.1/srp.schema.json) 及原 [R1 Overview Schema](../config/r3/v1/r1-output.schema.json) 一起定義交付。

- **R1 Overview** 沿用原三層結構。overview_session_id 指定原 Overview 裡 R2 事件序號的命名範圍。SRP Evidence 可指向多個已納入提交的 Session。
- **ARM** 支援內嵌背景、方法、證據、討論、限制、結論，或以 artifact_id 參照 Manifest 裡的文件。外部文件的六欄內容要由未來審查者實際核對。
- **Artifact Manifest** 支援 document、code、notebook、model、dataset、figure、log、result、other。每項記錄 ID、類型、用途、研究關係、作者提供的 SHA-256 與不透明 artifact: 定位值。空清單合法。原型會檢查重複 ID、定位格式與引用一致性；定位值不會被當成路徑或 URL 開啟，內容取回、檔案鑑別及執行留待後續。
- **Evidence／Provenance** 將作者主張與 r2_response（Session、事件、來源）、artifact（ID、選段）或 external_source（來源、選段）相連。所有 R2 引用核對已關閉或中斷且同研究、同所有人的 Session；事件須有成功資料回應及相符來源，Overview 的欄列定位也會查找。journal_record_matched 只證明能在本機日誌定位，主張與證據是否相符、衍生數字、交付或 E 認證另有責任。
- **Platform Metadata** 填入四層身分、提交時間、版本、supersedes、每個 Session 的快照與資源雜湊、契約雜湊、提交狀態、審查及發布狀態。payload_sha256 是平台對封存 JSON 的一致性校驗，以 r2_query.wire 的 UTF-8 序列化、保持保存的鍵順序，在排除該欄位後計算。這是本機內容校驗，不是密碼簽章或跨語言規範化格式。

草稿由研究者在私人工作空間持有，API 可驗證未封存的內容，不分配正式身分。正式提交只接受同研究、已結束的 Sessions，封存一筆新 Revision。提交 API 只收作者內容，平台欄位由程式填入。外部 Agent 自述成功以 content.execution.status=author_reported_success 記錄，平台仍填 not_independently_verified；作者 SHA-256 也維持 unverified。之後 E 的結果以 Submission ID、Revision、payload_sha256 另行附加，退回後從同研究提交新版本。舊內容保持可追溯。

## S4.1 能力與錯誤

[能力描述](../config/scholar/v0.1/capabilities.json) 定義能力版本、資料範圍和錯誤。discover 依已授權的 Scholar 和有效 Session 回傳實際工具，planned 明列未提供的家族。工具參數重用 [既有 R3 工具規格](../config/r3/v1/tools.json)，成功或結構化失敗的內容仍遵守 R2 envelope，外層附 Session 與事件定位。R2 map 是資源目錄；本輪個人授權以 discover 為準。基本工作空間與正式提交由本機契約操作處理，尚未暴露為網路或模型工具。

既有六個能力為 brief、map、gaps、table、field、query。每次呼叫先驗所有權、Session、授權和參數，再由既有 R2 接口執行。資料只在已驗證 READY 的 r21-v1 探索庫，R2 的唯讀、白名單、限時、結果上限及來源欄位照常生效。錯誤碼請按能力描述處理：修正參數或縮小逾時查詢後可重試；permission_denied、not_found 和 session_not_active 不應自動重試原操作。越界名稱的錯誤不回傳該資源是否存在。工具介面不提供一般 SQL、任意檔案／程式、知識寫入或共享發布。

## S ↔ E／M／O／H 最小交接

下表是介面契約草案。Phase 01 實作到可產生與讀回 SRP，其他模組入口與接收端尚未建置。

| 邊界 | 最小請求或輸入 | 最小輸出與判定權 |
|---|---|---|
| S → E | ReviewInput v0.1 採正式 SRP 或對某 Submission ID＋Revision＋payload_sha256 的授權參照。內容包含 Overview、ARM、Manifest、Evidence、作者聲明和可定位的執行／資料版本。 | ReviewResult v0.1 由 E 產生 review_id、submission_id、revision、payload_sha256、status、findings[]、revision_suggestions[]。findings 至少能帶 target（claim／ARM 段落／artifact／事件）、comment、verification_refs[]。未有 E 結果時呈現 pending_review。後續狀態詞彙、Rubric、權重與門檻待 E 審查。 |
| M → S | 閱讀請求至少包含已驗證 Scholar 身分、可讀範圍及查閱意圖。私人歷史先由 S2 本機讀取。 | ResearchSourceRef v0.1 含 source_kind（own_private／reviewed_human／authorized_scholar）、source_id、research_id（適用時）、version、visibility、citation_locator、review_ref（適用時）。跨人的成果必須由有效發布授權解析。人類候選初篩不能直接標成 reviewed_human。發布請求由後續治理另決，沒有 Scholar 自助端點。 |
| O → S | O 確認發行者、主體和授權，再把可信身分與能力範圍交給 S。可用操作是研究建立、Session 開啟／新段續行、工具發現／呼叫、成果提交與查閱。 | 回傳 Scholar／Research／Session／Submission ID、能力版本和範圍、狀態，或結構化 error.code 與 retry 建議。模型提供者欄位可選。網路、驗證、跨外部身分綁定、安全沙箱與委派均待設計。 |
| S／E → H | H 用受權主體查詢研究或某提交版本。 | ResearchReadView v0.1 含 Scholar 及 Research ID、已授權的 Session 狀態、R1、ARM、Manifest、Evidence 及 Revision 歷史。E 結果經 Submission 定位關聯。輸出附件内容需經相同可見性檢查；預設私有，不因識別 ID 可取得。 |

這些介面沒有增加對舊 R2 事件結構、凍結快照、R3 Prompt 或 ResearchHandoff v1 的遷移要求。
