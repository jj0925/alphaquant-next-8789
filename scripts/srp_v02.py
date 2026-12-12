"""SRP v0.2 author validation and private Revision storage alongside v0.1."""
import json
import re

from jsonschema import Draft202012Validator
from r2_query import wire
from r3_contract import evaluate
from r3_researcher import evidence_before
from scholar_phase01 import ROOT, digest_bytes, new_id, now, require
from prepare_r2 import sha

CONFIG = ROOT/"config/scholar/v0.2"
VERSION = "srp.v0.2"
AUTHOR = CONFIG/"author.schema.json"
PACKAGE = CONFIG/"srp.schema.json"
R1 = ROOT/"config/r3/v1/r1-output.schema.json"
CHAPTERS = {
    "abstract":"研究標題與摘要", "background":"研究背景與問題",
    "hypothesis_value":"研究假說與預期價值", "methods":"研究方法與設計",
    "results":"研究結果與證據", "discussion_limits":"結果討論與研究限制",
    "conclusion":"研究結論與未來方向", "references":"參考文獻與引用來源",
}
MARKER = re.compile(r"\[([CR][1-9][0-9]*)\]")
REPAIR_PREFIX = "證據邊界："


def issue(code, path, message, advice, *, controlled=False):
    return {"code":code,"path":path,"message":message,"advice":advice,
            "retry":"after_correction","controlled_test":controlled}


def schema_issues(document, schema, prefix=""):
    result = []
    for error in Draft202012Validator(schema).iter_errors(document):
        location = "/".join(str(x) for x in error.path)
        extra = f"（必要欄位：{', '.join(error.validator_value)}）" if error.validator=="required" else ""
        result.append(issue("schema_invalid",prefix+"/"+location,"欄位格式不符："+error.validator+extra,"核對作者交付與 R1 Schema。"))
        if len(result)==8:
            break
    return result


class Submission02:
    numeric_tools = ("query",)
    require_numeric_observation = True
    def __init__(self, scholar):
        self.scholar = scholar
        self.db = scholar.db
        self.author_schema = json.loads(AUTHOR.read_bytes())
        self.r1_schema = json.loads(R1.read_bytes())
        self.package_schema = json.loads(PACKAGE.read_bytes())
        require(self.package_schema["$defs"]["author"]==self.author_schema,"author_schema_mismatch")
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS srp02_draft(
                session_id TEXT NOT NULL REFERENCES scholar_session(id),
                attempt INTEGER NOT NULL,
                saved_at TEXT NOT NULL,
                body TEXT NOT NULL,
                validation TEXT NOT NULL,
                submission_id TEXT REFERENCES submission(id),
                PRIMARY KEY(session_id,attempt))
        """)

    def drafts(self, sid):
        self.scholar.session(sid)
        return [{"attempt":r["attempt"],"saved_at":r["saved_at"],"body":json.loads(r["body"]),
                 "issues":json.loads(r["validation"]), "submission_id":r["submission_id"]}
                for r in self.db.execute("SELECT * FROM srp02_draft WHERE session_id=? ORDER BY attempt",(sid,))]

    def _check_author(self, body, journal):
        errors = schema_issues(body,self.author_schema)
        if errors:
            return errors,{},[]
        errors = schema_issues(body["overview"],self.r1_schema,"/overview")
        if errors:
            return errors,{},[]
        citations = {}
        received = {e["source"] for e in journal if e["kind"]=="delivery" and e["status"] in ("acknowledged","simulated_received")}
        events = {e["seq"]:e for e in journal}
        for index, ref in enumerate(body["references"]):
            ref_id, event_id = ref["id"],ref["event"]
            response_event = events.get(event_id,{})
            response = response_event.get("response",{})
            if ref_id in citations or response_event.get("kind")!="response" or event_id not in received or (
                    "data" not in response or ref["source"] not in response.get("source_refs",[])):
                errors.append(issue("invalid_reference",f"/references/{index}","來源重複、無成功回應或未送達。",
                                    "以實際收到的 response_event 和 source_refs 修正。"))
                continue
            request = events.get(response_event.get("request"),{})
            citations[ref_id] = {"event":event_id,"tool":response["tool"],"source":ref["source"],
                                 "request":request.get("args"),"data":response["data"],"snapshot":response["snapshot"]}
        claims = set()
        matched = []
        for index, claim in enumerate(body["claims"]):
            if claim["id"] in claims or not set(claim["refs"])<=citations.keys():
                errors.append(issue("invalid_claim_refs",f"/claims/{index}","主張 ID 重複或來源無法定位。","檢查 id 與 refs。"))
            claims.add(claim["id"])
            for k,cell in enumerate(claim["cells"]):
                ref = citations.get(cell["ref"],{})
                data = ref.get("data",{})
                actual = None
                if ref.get("tool") in self.numeric_tools and cell["ref"] in claim["refs"] and (
                    cell["row"] < len(data["rows"]) and cell["column"] in data["columns"]):
                    actual = data["rows"][cell["row"]][data["columns"].index(cell["column"])]
                if type(actual) not in (int,float) or actual != cell["value"]:
                    errors.append(issue("invalid_result_cell", f"/claims/{index}/cells/{k}", "數字或查詢定位未對上回傳結果。",
                                        "核對 row、column、value 與該主張的 refs。"))
                elif claim["kind"]=="observation":
                    matched.append({"claim_id":claim["id"],"ref_id":cell["ref"],"row":cell["row"],"column":cell["column"],"value":actual})
        mentions = set()
        for name, lines in body["arm"].items():
            for n,line in enumerate(lines):
                tokens = set(MARKER.findall(line))
                mentions.update(tokens)
                if not line.strip() or not tokens<=(citations.keys()|claims):
                    errors.append(issue("invalid_arm_block",f"/arm/{name}/{n}","正文空白或含未宣告的引用。",
                                        "補上正文或修正 [C1]／[R1] 標記。"))
        uncited = (claims | citations.keys()) - mentions
        if uncited:
            errors.append(issue("unanchored_reference","/arm",f"正文尚未定位 {', '.join(sorted(uncited))}。",
                                "將主張與 Reference 標在相應章節或參考文獻。"))
        if not matched and self.require_numeric_observation:
            errors.append(issue("missing_real_observation","/claims","至少要有一項觀察附可核對的查詢數字。",
                                "引用實際 query 結果，加上正確的數字格。"))
        overview = evaluate(body["overview"],journal)
        if overview["verification"] == "issues":
            errors.append(issue("overview_evidence_issue","/overview/lifecycle","R1 中另列的證據有不一致。",
                                "修正逐格引用，或改由已定位的 ARM Claim 提供證據。"))
        return errors[:12],citations,matched

    def submit(self, sid, body, *, controlled_repair=False, supersedes=None):
        session = self.scholar.session(sid)
        require(session["status"]=="active","session_not_active")
        runtime = self.scholar.workspace.active[sid]
        observed = runtime.events()
        errors,citations,cells = self._check_author(body,evidence_before(observed))
        owned = session["research_id"]
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            previous = self.db.execute("SELECT id,revision FROM submission WHERE research_id=? ORDER BY revision DESC LIMIT 1",(owned,)).fetchone()
            previous_drafts = self.drafts(sid)
            attempt = len(previous_drafts)+1
            if supersedes != (previous["id"] if previous else None):
                errors.append(issue("revision_conflict","/platform/supersedes","提交基底已變更。","讀取目前 Revision 後再決定是否重送。"))
            if not errors and controlled_repair:
                challenged = next((d for d in previous_drafts if any(e["controlled_test"] for e in d["issues"])),None)
                before = challenged["body"]["arm"]["discussion_limits"] if challenged else []
                after = body["arm"]["discussion_limits"]
                if not challenged or not any(p.startswith(REPAIR_PREFIX) and p not in before and len(p)>len(REPAIR_PREFIX)+8 for p in after):
                    errors.append(issue("explicit_evidence_boundary","/arm/discussion_limits",
                        "這次為受控修復驗收：原草稿已保留，本次未建立 Revision。",
                        "保留研究結果，新增一段以「證據邊界：」開頭的文字，說明資料粒度、哪些推論目前無法成立，然後重新完整提交。",
                        controlled=True))
            sid_new = None
            if not errors:
                sid_new = new_id()
                reason = "repaired" if any(d["issues"] for d in previous_drafts) else "first_pass"
                platform = {"scholar_id":self.scholar.scholar_id,"research_id":owned,"session_id":sid,
                            "submission_id":sid_new,"revision":previous["revision"]+1 if previous else 1,
                            "supersedes":supersedes,"submitted_at":now(),"snapshot":session["versions"],
                            "author_schema_sha256":sha(AUTHOR),"overview_schema_sha256":sha(R1),
                            "event_boundary":observed[-1]["seq"],"draft_attempt":attempt,"validation":reason,
                            "review_status":"pending_review","publication_status":"private"}
                package = {"version":VERSION,"content":body,"platform":platform,
                           "evidence":{"references":citations,"verified_cells":cells}}
                package["payload_sha256"] = digest_bytes(wire(package).encode())
                Draft202012Validator(self.package_schema).validate(package)
                self.db.execute("INSERT INTO submission VALUES(?,?,?,?)",
                                (sid_new,owned,platform["revision"],wire(package)))
            self.db.execute("INSERT INTO srp02_draft VALUES(?,?,?,?,?,?)",
                            (sid,attempt,now(),wire(body),wire(errors),sid_new))
        verdict = {"attempt":attempt,"submission_id":sid_new,"issues":errors,"draft_saved":True}
        runtime.add("srp02_submission",**verdict)
        return verdict
