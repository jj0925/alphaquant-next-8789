"""Run the single authorized Slice 1.2 external-agent exercise over the local adapter."""
import argparse
import json
import sys

from prepare_r2 import sha
from r2_query import wire
from r3_transport import CodexTransport
from run_scholar_slice01 import CORE, execute
from run_scholar_slice11 import Profile11, MODULES as PREVIOUS
from scholar_phase01 import ROOT,Workspace,require
from srp_v022 import AUTHOR,CONFIG,Submission12

PRIVATE=ROOT/"runs/scholar-slice12"
PRINCIPAL=("local-external-adapter","luna-slice12")
RETRY=PRIVATE/"acceptance-retry"
BRIEF="""這是 Slice 1.2 的一次性研究方向。探索如何透過有依據的資料處理、特徵工程、模型方法或其他合理策略，提高 Home Credit 模型的預測效能。具體問題、前提、方法、資源、研究判斷與產物由你選擇。請用現有研究工具取得、比較或查證真正能取得的資料，並說明如何影響下一步。此接入目前支援欄位查證、唯讀分組聚合及受控產物匯出，沒有訓練或可信效能評估能力。可交付前置調查、提案、缺口或負結果；若有需要，可保存對後續研究有價值的資料。成果必須區分已有的證據、未執行的效能驗證，以及日後公平比較基準與候選方法所需的設計。此方向只適用這一輪。"""
MODULES=(
    PREVIOUS[0],
    ("WRITE","查證與寫作 v2",CONFIG/"writing.md","查證、成果整理及人類科研寫作","改寫","整個研究，自主迭代"),
    ("DELIVERY","研究交付 v2",CONFIG/"delivery.md","選擇證據與匯出欄，降低作者重複填寫","改寫","規劃成果及提交時"),
    ("BRIDGE","接入與自主修復 v2",CONFIG/"bridge.md","公開回合契約、工具與錯誤修復","改寫","所有工具與提交回合")
)


class Profile12(Profile11):
    modules=MODULES
    author=AUTHOR
    overview=None
    previous=tuple(m[2] for m in PREVIOUS[1:])
    name="scholar-slice12.v2"
    clarify_exchange=True
    previous_label="Slice 1.1 寫作、交付與橋接"
    round_history="保留可見決策與已送達的工具回覆；修復只帶現行草稿與目前的錯誤。較早的草稿和失效 JSON 留在日誌。"
    test_purpose="由使用者指定這次 Home Credit 模型效能研究方向"
    test_boundary="只有指定這個 Brief 的 Session 有此研究方向，正常交付可省略產物及圖表。"
    test_method="離線核對有／無 Brief 的實際組裝與正式工具授權；真實收據在 Inspector。"

    def __init__(self,brief_path=None):
        self.acceptance_path=brief_path
        self.acceptance=json.loads(brief_path.read_bytes()) if brief_path else None
        if self.acceptance:
            require(self.acceptance.get("kind")=="slice12_research_brief" and self.acceptance.get("single_run") is True
                    and type(self.acceptance.get("instruction")) is str,"invalid_slice12_brief")

    def store(self,scholar):
        return Submission12(scholar)

    def capability_context(self,access):
        return {"tools":access["tools"],"batch_limit":3,"closing_rounds":"以第 7 輪起保留交付和修正，最多 8 輪",
                "query_qualifiers":"field 參數 column 用裸欄名；query 的 group、where、metric 欄均用 table.column。",
                "result_envelope":"成功或錯誤回覆，附 response_event、source_refs、粒度和截斷狀態",
                "submission":"type=final 使用本次公開 Author Schema",
                "scope":"R2 凍結探索組與公開的研究資源",
                "unavailable":["training","evaluation","shell","host_files","external_network","holdout","official_test"]}

    def prompt_history(self,history):
        visible=[item for item in history if "response_event" in item or "visible_decision" in item]
        latest_draft=next((item for item in reversed(history) if "current_draft" in item),None)
        if latest_draft:
            visible.append(latest_draft)
            visible.append(next(item for item in reversed(history) if "platform_submission_feedback" in item))
        if history and "adapter_error" in history[-1]:
            visible.append(history[-1])
        return visible

    def assemble(self,*args):
        text,record=super().assemble(*args)
        record["access_mode"]="external_agent_simulated_local_transport"
        record["effective_capabilities"]="R2 discovery and read-only aggregate queries; author validation; private revision; query CSV and SVG"
        record["intervention_policy"]="No operator edits to research, requests or replies; one frozen engineering profile"
        record["code_versions"]={p:sha(ROOT/"scripts"/p) for p in ("run_scholar_slice12.py","run_scholar_slice01.py",
            "run_scholar_slice11.py","srp_v022.py","srp_v021.py","scholar_phase01.py","r3_transport.py")}
        return text,record


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live",action="store_true",required=True)
    parser.add_argument("--retry-after-discovery-fix",action="store_true")
    args=parser.parse_args()
    folder=RETRY if args.retry_after_discovery_fix else PRIVATE
    if args.retry_after_discovery_fix:
        prior=json.loads((PRIVATE/"run.json").read_bytes())
        require(prior.get("reason")=="turn_limit" and not prior.get("submission_id"),"prior_run_not_blocked")
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/"acceptance-brief.json"
    with path.open("x",encoding="utf-8") as f:
        f.write(wire({"kind":"slice12_research_brief","single_run":True,"source":"使用者 Slice 1.2 主授權 §六",
                       "instruction":BRIEF}))
    transport=CodexTransport()
    transport.config["fallback_reason"]="沿用已驗證文字橋接與本機解析；未假設 CLI 一定支援本版巢狀結構"
    with Workspace(folder/"workspace.sqlite3") as ws:
        ws.provision(*PRINCIPAL)
        scholar=ws.for_principal(*PRINCIPAL)
        rid=scholar.create_research("Scholar Slice 1.2 外部接入研究")["id"]
        result=execute(scholar,rid,transport,controlled_repair=False,folder=folder,profile=Profile12(path))
    print(wire(result))
    return int(not result["submission_id"])


if __name__=="__main__":
    sys.exit(main())
