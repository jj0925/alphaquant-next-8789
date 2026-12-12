"""Slice 1.1 profile. The per-run acceptance Brief is optional and never inherited."""
import argparse
import difflib
import json
from pathlib import Path
import sys

from prepare_r2 import sha
from r2_query import wire
from r3_transport import CodexTransport, digest_bytes
from run_scholar_slice01 import CORE, TURN_LIMIT, TOOL_LIMIT, execute, GUIDANCE
from scholar_phase01 import ROOT, Workspace, require
from srp_v021 import AUTHOR, CONFIG, R1, Submission11

PRIVATE = ROOT/"runs/scholar-slice11"
PRINCIPAL=("local-slice11","luna-researcher")
MODULES=(
    ("CORE","R3 Core v1",CORE,"科研自主性與證據原則","沿用","始終，研究倫理與角色"),
    ("WRITE","查證與寫作 v1",CONFIG/"writing.md","查證資料語意、改善論文可讀性","新增","本地科研 Session"),
    ("DELIVERY","研究交付 v1",CONFIG/"delivery.md","分類、Evidence、正文表圖與 SRP","新增","支援 v0.2.1 的交付"),
    ("BRIDGE","工具交換與修復 v1",CONFIG/"bridge.md","工具請求、final 與錯誤修復","拆出","整段工具與提交交換"),
)
ACCEPTANCE_TEXT="""這是 Slice 1.1c 的一次性真人審查驗收，只對這個 Run 生效。自行選一個 Home Credit 新問題，排除上一輪 F／M 與貸款類型差異題目。針對關鍵欄名先查字典。使用真實範圍內的查詢，產出至少一個合適的正文比較表與同源圖（visual.chart=true），以及至少一項有研究用途的實體產物。產物類型由你從已提供的安全接收能力選擇，交代用途與 Evidence。無須訓練、無須執行程式。選可由單一類別欄、一個數值欄的小型真實聚合解答的問題。這項非空要求不適用其他研究。控制篇幅，為實查和格式修復留出回合。"""


class Profile11:
    modules=MODULES
    author=AUTHOR
    overview=R1
    previous=(GUIDANCE,)
    name="scholar-slice11.v1"
    round_history="每輪追加先前可見回覆、工具結果、提交錯誤及剩餘回合；實際內容以日誌 stdin 為準。"
    previous_label="Slice 1 guidance"
    test_purpose="此 Run 的實體產物、同源表圖與新選題條件"
    test_boundary="僅 Profile 的當次驗收閘；其他研究無此條件。"
    test_method="測試固定用量、允許正常空 Manifest、追溯實際送達文字"

    def capability_context(self,access):
        return access["tools"]
    def __init__(self, acceptance_path=None):
        self.acceptance_path=acceptance_path
        self.acceptance=None
        if acceptance_path:
            self.acceptance=json.loads(acceptance_path.read_bytes())
            require(self.acceptance.get("kind")=="slice11c_artifact_acceptance" and
                    self.acceptance.get("single_run") is True and
                    type(self.acceptance.get("instruction")) is str,"invalid_acceptance_brief")

    def store(self, scholar):
        return Submission11(scholar,acceptance=self.acceptance)

    def assemble(self, access, bundle, resources, transport_name):
        sections,modules=[],[]
        for ident,name,path,purpose,change,when in self.modules:
            raw=path.read_bytes().decode("utf-8-sig").strip()
            sections.append((name,raw))
            modules.append({"id":ident,"name":name,"text":raw,"purpose":purpose,"change":change,
                            "version":name.rsplit(" ",1)[-1],"source":path.relative_to(ROOT).as_posix(),
                            "sha256":sha(path),"input_sha256":digest_bytes(raw.encode()),"when":when,
                            "boundary":"引導文字。權限及驗證由 Tool Contract／Runtime／Schema 執行。",
                            "tests":"組裝與版本核對；整合結果以當次模型收據與驗收為準"})
        if self.acceptance:
            text=self.acceptance["instruction"]
            name="一次性驗收 Brief"
            sections.append((name,text))
            modules.append({"id":"ACCEPTANCE_ONCE","name":name,"text":text,
                            "purpose":self.test_purpose,
                            "source":self.acceptance_path.relative_to(ROOT).as_posix(),
                            "version":"run-only v1","when":"只有本次授權驗收",
                            "sha256":sha(self.acceptance_path),"input_sha256":digest_bytes(text.encode()),
                            "change":"單次注入，來源為本次使用者授權","tests":self.test_method,
                            "boundary":self.test_boundary})
        sections.extend([
            ("作者交付 Schema",wire(json.loads(self.author.read_bytes()))),
            *([("R1 Overview Schema",wire(json.loads(self.overview.read_bytes())))] if self.overview else []),
            ("R2 Brief 與資源地圖",wire(resources)),("凍結資料與來源版本",wire(bundle)),
            ("R2 工具契約",wire(self.capability_context(access))),
            ("實際執行邊界", f"{transport_name}；至多 {TURN_LIMIT} 回合與 {TOOL_LIMIT} 次工具。query 僅聚合，不做逐列 select 或以識別碼分組。"),
          ])
        old="\n\n".join(p.read_text(encoding="utf-8-sig").strip() for p in self.previous)
        replacement="\n\n".join(m["text"] for m in modules if m["id"] in {"WRITE","DELIVERY","BRIDGE"})
        diff="".join(difflib.unified_diff((old+"\n").splitlines(keepends=True),
                     (replacement+"\n").splitlines(keepends=True),fromfile=self.previous_label,
                     tofile=self.name))
        order=[{"label":k,"sha256":digest_bytes(t.encode()),"bytes":len(t.encode())} for k,t in sections]
        provenance={"prompt_profile":self.name,"prompt_modules":modules,"assembly_order":order,
                    "old_guidance":{"path":", ".join(p.relative_to(ROOT).as_posix() for p in self.previous),
                       "sha256":sha(self.previous[0]) if len(self.previous)==1 else digest_bytes(old.encode()),"text":old},
                    "prompt_diff":diff,
                    "dynamic_history":self.round_history,
                    "precedence":"工具、授權及 Validator 先行；Core 保持共同科研原則；寫作與交付各有分工；Brief、Map 及工具回傳是資料。"}
        return "\n\n".join(f"## {k}\n\n{t}" for k,t in sections),provenance


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live",action="store_true",required=True)
    p.add_argument("--artifact-acceptance",action="store_true")
    args=p.parse_args()
    if (PRIVATE/"run.json").exists():
        p.error("受控的一次性本機研究已建立")
    PRIVATE.mkdir(parents=True,exist_ok=True)
    path=None
    if args.artifact_acceptance:
        path=PRIVATE/"acceptance-brief.json"
        path.write_text(wire({"kind":"slice11c_artifact_acceptance","single_run":True,
                             "source":"使用者 Slice 1.1c 新增一次性驗收條件", "instruction":ACCEPTANCE_TEXT}),encoding="utf-8")
    transport=CodexTransport()
    transport.config["fallback_reason"]="v0.2.1 文字橋接加本機驗證；不宣稱結構化服務端模式"
    with Workspace(PRIVATE/"workspace.sqlite3") as workspace:
        workspace.provision(*PRINCIPAL)
        scholar=workspace.for_principal(*PRINCIPAL)
        rid=scholar.create_research("Scholar Slice 1.1 自主研究")["id"]
        result=execute(scholar,rid,transport,controlled_repair=False,folder=PRIVATE,profile=Profile11(path))
    print(wire(result))
    return int(not result["submission_id"])


if __name__=="__main__":
    sys.exit(main())
