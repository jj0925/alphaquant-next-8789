"""Read-only, loopback-only review of the operator-selected private Revision."""
import argparse
import csv
from difflib import unified_diff
import hmac
import io
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import secrets
import re
from urllib.parse import urlsplit

from r2_query import wire
from run_scholar_slice01 import PRIVATE, PRINCIPAL
from scholar_phase01 import ROOT, Workspace, require
from srp_v02 import CHAPTERS, Submission02, VERSION
from srp_v021 import Submission11, VERSION as VERSION11
from run_scholar_slice11 import PRIVATE as PRIVATE11, PRINCIPAL as PRINCIPAL11
from r3_transport import digest_bytes
from srp_v022 import Submission12, VERSION as VERSION12
from srp_v023 import Submission23, VERSION as VERSION23
from run_scholar_slice12 import PRIVATE as PRIVATE12, PRINCIPAL as PRINCIPAL12, RETRY as RETRY12

VERSION24 = "srp.v0.2.4"
VERSION25 = "srp.v0.2.5"


class DeepArchiveSubmission(Submission23):
    """Reuse the sealed-artifact and draft readers for the deep archive format."""
    version = VERSION24


class KnowledgeArchiveSubmission(DeepArchiveSubmission):
    version = VERSION25


WEB = ROOT/"web/scholar"


def redact(text):
    count=0
    for pattern in (r"sk-(?:proj-)?[A-Za-z0-9_-]{20,}",r"(?i)bearer [A-Za-z0-9_\-]{20,}",
                    r'(?i)"(?:api_key|password|access_token)"\s*:\s*"[^"]+"'):
        text,n=re.subn(pattern,"[已遮蔽]",text)
        count+=n
    return text,count


def prompt_view(journal):
    cfg=next(e for e in journal if e.get("prompt_profile") or e["kind"]=="scholar23_configuration")
    if cfg["kind"]=="scholar23_configuration":
        exchange=next(m for m in cfg["modules"] if m["id"]=="exchange")
        old_dir=ROOT/"config/scholar/v0.2.2"
        previous="\n\n".join((old_dir/name).read_text(encoding="utf-8-sig").strip()
                              for name in ("writing.md","delivery.md","bridge.md"))
        delta="\n".join(unified_diff(previous.splitlines(),exchange["text"].splitlines(),
                                     fromfile="v0.2.2/writing.md + delivery.md + bridge.md",
                                     tofile=exchange["path"],lineterm=""))
        depth=next((m for m in cfg["modules"] if m["id"]=="research-depth"),None)
        if depth:
            delta+="\n\n"+"\n".join(unified_diff([],depth["text"].splitlines(),fromfile="先前無科研深度模組",
                                             tofile=depth["path"],lineterm=""))
        if cfg.get("memory_sha256"):
            prior = ROOT/"config/scholar/deep-v1"
            previous = (prior/"exchange.md").read_text(encoding="utf-8-sig").strip()
            previous_depth = (prior/"research.md").read_text(encoding="utf-8-sig").strip()
            delta = "\n\n".join(
                "\n".join(unified_diff(old.splitlines(), module["text"].splitlines(),
                                      fromfile=filename, tofile=module["path"], lineterm=""))
                for old,module,filename in ((previous_depth,depth,"deep-v1/research.md"),
                                            (previous,exchange,"deep-v1/exchange.md")))
        profile = "scholar-knowledge.v1" if cfg.get("memory_sha256") else "scholar-deep.v1" if depth else "scholar-goal.v1"
        cfg={**cfg,"prompt_profile":profile,
             "prompt_modules":[{**m,"name":m["label"],"version":m.get("version","run-only v1" if m["id"]=="once" else "v1"),
                                "purpose":{"once":"當次一次性研究方向","core":"科研使命與證據原則",
                                           "research-depth":"有價值的研究提問、比較、反證與重現",
                                           "exchange":"授權工具與撰寫、交付和修訂規則"}[m["id"]],
                                "change":"本次 Brief" if m["id"]=="once" else "通用模組",
                                "input_sha256":digest_bytes(m["text"].encode()),
                                "boundary":"原始碼及受限資料不交給模型。"} for m in cfg["modules"]],
             "assembly_order":[{"label":m["label"],"bytes":len(m["text"].encode())} for m in cfg["modules"]]
                +[{"label":"工具、快照與該輪歷史"},{"label":"作者契約（交付／修復輪）"}],
             "precedence":"明示學術責任、當次研究範圍及平台能力。",
             "dynamic_history":"工具請求及回覆成對提供。修復只使用正在驗證的草稿與根因。",
             "prompt_diff":delta,"old_guidance":{"sha256":digest_bytes(previous.encode())},
             "access_mode":"local external-agent adapter"}
    results={e["packet"]:e for e in journal if e["kind"]=="r3_transport"}
    rounds=[]
    for e in journal:
        if e["kind"]!="r3_request":
            continue
        require(digest_bytes(e["stdin"].encode())==e["sha256"],"runtime_prompt_digest_mismatch")
        text,redactions=redact(e["stdin"])
        receipt=results.get(e["seq"],{})
        result=receipt.get("result",{})
        rounds.append({"turn":e["turn"],"event":e["seq"],"stdin":text,"sha256":e["sha256"],
                       "redactions":redactions,"included":[x["event"] for x in e["included"]],
                       "receipt_event":receipt.get("seq"),"status":result.get("status"),
                       "thread":result.get("thread"),"usage":result.get("usage")})
    modules=[]
    for m in cfg["prompt_modules"]:
        text,count=redact(m["text"])
        modules.append({**m,"text":text,"redactions":count})
    diff,count=redact(cfg["prompt_diff"])
    return {"profile":cfg["prompt_profile"],"modules":modules,"order":cfg["assembly_order"],
            "precedence":cfg["precedence"],"dynamic":cfg["dynamic_history"],"diff":diff,
            "diff_redactions":count,"old_guidance":cfg["old_guidance"]["sha256"],"rounds":rounds,
            "configuration":cfg["configuration"],"observability":"保存的實際 CLI stdin 與本機收據；服務端額外指令無法觀察。",
            "access_mode":cfg.get("access_mode"),"code_versions":cfg.get("code_versions")}


def read_view(private=PRIVATE, principal=PRINCIPAL, version=VERSION, *, artifacts=None, database=None):
    run = json.loads((private/"run.json").read_bytes())
    is12=version in {VERSION12,VERSION23,VERSION24,VERSION25}
    submission_id=run.get("submission_id")
    require(submission_id or (is12 and "closed_at" in run),"目前沒有已結束的可審查研究。")
    previews={}
    with Workspace(database or private/"workspace.sqlite3") as ws:
        scholar = ws.for_principal(*principal)
        revision=scholar.submission(submission_id) if submission_id else None
        if revision:
            require(revision["version"]==version and revision["platform"]["session_id"]==run["session_id"],
                    "Revision and Session mismatch")
        journal = scholar.session_events(run["session_id"])
        store={VERSION25:KnowledgeArchiveSubmission,VERSION24:DeepArchiveSubmission,VERSION23:Submission23,VERSION12:Submission12,
               VERSION11:Submission11,VERSION:Submission02}[version](scholar)
        drafts = store.drafts(run["session_id"])
        if artifacts is not None and revision and version in {VERSION11,VERSION12,VERSION23,VERSION24,VERSION25}:
            for item in revision["artifact_manifest"]:
                metadata,blob=store.read_artifact(run["submission_id"],item["id"])
                artifacts[item["id"]]=(blob,metadata["mime"],metadata["filename"])
                if metadata["mime"]=="text/csv":
                    previews[item["id"]]=list(csv.DictReader(io.StringIO(blob.decode("utf-8"))))
    requests = {e["seq"]:e for e in journal if e["kind"]=="call"}
    transports={e["seq"]:e for e in journal if e["kind"]=="r3_transport"}
    rounds={e["seq"]:e["turn"] for e in journal if e["kind"]=="r3_request"}
    acknowledged={e["source"] for e in journal if e["kind"]=="delivery" and e["status"]=="acknowledged"}
    timeline = []
    turn=0
    for event in journal:
        kind=event["kind"]
        if kind=="r3_request":
            turn=rounds[event["seq"]]
        elif kind=="r3_parse" and event["status"]=="accepted":
            timeline.append({"kind":"decision","event":event["seq"],"decision":event["decision"],
                             "action":event.get("action_type"),"turn":turn})
        elif kind=="r3_parse" and is12:
            transport=transports[event["transport"]]["result"]["messages"]
            candidate={}
            if transport:
                text=transport[-1]["text"].strip().removeprefix("```json\n").removesuffix("\n```")
                try:
                    value=json.loads(text)
                    if isinstance(value,dict):
                        candidate=value
                except (ValueError,RecursionError):
                    pass
            calls=candidate.get("calls")
            timeline.append({"kind":"format","event":event["seq"],"turn":turn,"error":event["error"],
                             "transport_event":event["transport"],
                             "decision":candidate.get("decision") if isinstance(candidate.get("decision"),str) else None,
                             "requested":[c.get("tool") for c in calls if isinstance(c,dict)] if isinstance(calls,list) else []})
        elif kind=="response" and requests.get(event.get("request"),{}).get("tool") not in {"brief","map"}:
            response=event["response"]
            data=response.get("data",{})
            timeline.append({"kind":"tool","event":event["seq"],"tool":response["tool"],"turn":turn,
                             "error":response.get("error"),"detail":requests[event["request"]]["args"],
                             **({"sources":response["source_refs"],"data":data,
                                "received":event["seq"] in acknowledged} if is12 else {})})
        elif kind=="srp02_submission":
            draft=next(d for d in drafts if d["attempt"]==event["attempt"])
            timeline.append({"kind":"submission","event":event["seq"],"attempt":event["attempt"],"turn":turn,
                             "issues":draft["issues"],"accepted":bool(draft["submission_id"]),
                             "hosted":event.get("hosted_artifacts",[]),
                             "limits":draft["body"].get("arm",{}).get("discussion_limits",[])
                                      if isinstance(draft["body"].get("arm"),dict) else []})
        elif kind=="scholar23_revision_patch":
            timeline.append({"kind":"patch","event":event["seq"],"turn":turn,"attempt":event["base_attempt"],
                             "fields":list(event["changes"])})
        elif kind=="r3_transport" and is12 and transports[event["seq"]]["result"]["status"]!="completed":
            timeline.append({"kind":"format","event":event["seq"],"turn":turn,
                             "error":"傳輸停止 · "+event["result"]["status"]})
    platform=revision["platform"] if revision else {}
    view={"content":revision["content"] if revision else None,"timeline":timeline,"sections":list(CHAPTERS.items()),
          "revision":platform.get("revision"),"review":platform.get("review_status"),"publication":platform.get("publication_status"),
          "snapshot":platform.get("snapshot",{}).get("snapshot","r21-v1"),"submitted_at":platform.get("submitted_at"),
          "evidence":revision["evidence"] if revision else {"references":{},"verified_cells":[]},
          "session":run["session_id"],"research":run["research_id"],"submission":submission_id,
          "hash":revision["payload_sha256"] if revision else None,"model":run["configuration"]["model_requested"],
          "effort":run["configuration"]["effort_requested"],"transport":run["configuration"]["transport"],"stop":run.get("reason")}
    if is12 and not revision and drafts:
        last=drafts[-1]
        raw=last["body"]
        chapters=raw.get("arm",{})
        if version in {VERSION23,VERSION24,VERSION25}:
            chapters={slot:[raw[k]] for slot,k in (("abstract","summary"),("background","subject"),("methods","method"),
                       ("results","result"),("discussion_limits","limits"),("conclusion","next")) if isinstance(raw.get(k),str)}
        if isinstance(chapters,dict):
            view["draft_preview"]={"attempt":last["attempt"],"title":raw.get("title"),
                                  "chapters":[[label,[line for line in chapters.get(key,[]) if isinstance(line,str)]]
                                              for key,label in CHAPTERS.items() if isinstance(chapters.get(key),list)]}
        if version in {VERSION24,VERSION25}:
            view["drafts"]=[{"attempt":d["attempt"],"body":d["body"],"issues":d["issues"]} for d in drafts]
    if version in {VERSION11,VERSION12,VERSION23,VERSION24,VERSION25}:
        view.update({"version":version,"artifacts":revision["artifact_manifest"] if revision else [],
                     "artifact_previews":previews,"inspector":prompt_view(journal)})
    return view


class ReviewHandler(BaseHTTPRequestHandler):
    static = {"/":("index.html","text/html"),"/reader.js":("reader.js","application/javascript"),
              "/human.js":("human.js","application/javascript"),
              "/knowledge.js":("knowledge.js","application/javascript"),
              "/reader.css":("reader.css","text/css"),"/slice11.js":("slice11.js","application/javascript"),
              "/slice12.js":("slice12.js","application/javascript"),
              "/library.js":("library.js","application/javascript"),"/library.css":("library.css","text/css"),
              "/me.js":("me.js","application/javascript"),"/me.css":("me.css","text/css"),
              "/m-catalog.js":("m-catalog.js","application/javascript"),
              "/m-catalog.css":("m-catalog.css","text/css"),
              "/m-demo.js":("m-demo.js","application/javascript"),
              "/m-demo.css":("m-demo.css","text/css"),
              "/research-exchange.js":("research-exchange.js","application/javascript"),
              "/research-exchange.css":("research-exchange.css","text/css"),
              "/formal.js":("formal.js","application/javascript"),
              "/formal.css":("formal.css","text/css")}

    def log_message(self,*args):
        pass

    def revision_payload(self):
        return self.server.payload

    def valid_host(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def authorized(self):
        supplied = self.headers.get("Authorization", "").encode("utf-8")
        expected = ("Bearer " + self.server.key).encode("ascii")
        return hmac.compare_digest(supplied, expected)

    def send_review(self, body, mime, filename=None, status=200):
        self.send_response(status)
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Content-Length",str(len(body)))
        if filename:
            self.send_header("Content-Disposition",f'attachment; filename="{filename}"')
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.valid_host():
            return self.send_error(403)
        path=urlsplit(self.path).path
        filename=None
        if path.startswith("/api/") and not self.authorized():
            return self.send_error(403)
        if path=="/api/revision":
            body, mime = self.revision_payload(),"application/json"
            if body is None:
                return self.send_error(404)
        elif path.startswith("/api/artifact/"):
            result=self.server.artifacts.get(path.removeprefix("/api/artifact/"))
            if result is None:
                return self.send_error(404)
            body,mime,filename=result
        elif path in self.static:
            name,mime=self.static[path]
            body=(WEB/name).read_bytes()
        else:
            return self.send_error(404)
        self.send_review(body, mime, filename)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port",type=int)
    version_group=p.add_mutually_exclusive_group()
    version_group.add_argument("--slice11",action="store_true")
    version_group.add_argument("--slice12",action="store_true")
    version_group.add_argument("--slice12-diagnostic",action="store_true")
    args=p.parse_args()
    profiles={VERSION:(PRIVATE,PRINCIPAL,8765),VERSION11:(PRIVATE11,PRINCIPAL11,8766),
              VERSION12:(RETRY12 if args.slice12 and (RETRY12/"run.json").exists() else PRIVATE12,PRINCIPAL12,
                         8768 if args.slice12_diagnostic else 8767)}
    version=VERSION12 if args.slice12 or args.slice12_diagnostic else VERSION11 if args.slice11 else VERSION
    private,principal,default_port=profiles[version]
    artifacts={}
    view=read_view(private,principal,version,artifacts=artifacts)
    port=args.port if args.port is not None else default_port
    with ThreadingHTTPServer(("127.0.0.1",port),ReviewHandler) as server:
        server.artifacts=artifacts
        server.key=secrets.token_urlsafe(24)
        server.payload=wire(view).encode()
        (private/"review-url.txt").write_text(f"http://127.0.0.1:{server.server_port}/#{server.key}",encoding="ascii")
        print(f"Scholar 私人閱讀已啟動，埠 {server.server_port}。開啟 {private.relative_to(ROOT)}/review-url.txt 裡的本次網址。",flush=True)
        server.serve_forever()


if __name__=="__main__":
    main()
