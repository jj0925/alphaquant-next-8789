"""Audit the real matrix without making model calls or changing archived submissions."""
from collections import Counter
from datetime import datetime
import hashlib
import json
from math import isclose

from prepare_r2 import DB,DEFAULT,PIN,sha,verify_bundle
from r2_query import query,wire
from r3_researcher import evidence_before
from run_scholar_goal import PRIVATE,PRINCIPAL,research_cases
from scholar_phase01 import Workspace,require
from serve_scholar_review import prompt_view
from srp_v023 import Submission23


def save(folder,name,value):
    (folder/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


def receipt_summary(events):
    requests={x["seq"]:x for x in events if x["kind"]=="r3_request"}
    calls=[]
    for event in events:
        if event["kind"]!="r3_transport":
            continue
        request=requests[event["packet"]]
        usage=event["result"].get("usage") or {}
        seconds=(datetime.fromisoformat(event["time"])-datetime.fromisoformat(request["time"])).total_seconds()
        outcome=next((x for x in events if x["kind"]=="r3_parse" and x["transport"]==event["seq"]),{})
        calls.append({"turn":request["turn"],"stage":request["stage"],"stdin":request["seq"],"receipt":event["seq"],
                      "bytes":len(request["stdin"].encode()),"seconds":round(seconds,3),"usage":usage,
                      "adapter_action":outcome.get("action_type"),"adapter_error":outcome.get("error"),
                      "transport":event["result"]["status"]})
    aggregate={}
    for stage in ("research","delivery","repair"):
        group=[call for call in calls if call["stage"]==stage]
        aggregate[stage]={"calls":len(group),
                         **{key:sum(call["usage"].get(key,0) for call in group) for key in
                            ("input_tokens","cached_input_tokens","output_tokens","reasoning_output_tokens")}}
    return calls,aggregate


def verify_query(args, recorded, catalog):
    """Re-execute against the pinned exploration DB rather than trusting the event alone."""
    expected=recorded.get("data")
    if expected is None:
        return "recorded_error"
    observed=query(DB,catalog,args)
    actual=observed.get("data")
    require(actual is not None and observed["source_refs"]==recorded["source_refs"],"query_replay_source_mismatch")
    require(all(actual[k]==expected[k] for k in ("columns","grain","truncated")),"query_replay_shape_mismatch")
    require(len(actual["rows"])==len(expected["rows"]),"query_replay_rows_mismatch")
    for original,fresh in zip(expected["rows"],actual["rows"]):
        require(len(original)==len(fresh),"query_replay_columns_mismatch")
        for left,right in zip(original,fresh):
            equal=isclose(left,right,rel_tol=1e-12,abs_tol=1e-12) if type(left) is float and type(right) is float else left==right
            require(equal,"query_replay_value_mismatch")
    return "verified"


def audit():
    matrix,supplements=research_cases()
    cases=matrix | supplements
    report={}
    database=PRIVATE/"workspace.sqlite3"
    if not database.exists():
        return report
    require(sha(DB)==PIN["db"],"frozen_snapshot_changed")
    verify_bundle(DEFAULT,json.loads((DEFAULT/"environment.json").read_bytes()))
    catalog=json.loads((DEFAULT/"catalog.json").read_bytes())
    with Workspace(database) as ws:
        scholar=ws.for_principal(*PRINCIPAL)
        store=Submission23(scholar)
        for case,spec in cases.items():
            folder=PRIVATE/case
            if not (folder/"run.json").is_file():
                report[case]={"state":"waiting","area":spec["area"]}
                continue
            run=json.loads((folder/"run.json").read_bytes())
            if "closed_at" not in run:
                report[case]={"state":"running","area":spec["area"]}
                continue
            sid=run["session_id"]
            events=scholar.session_events(sid)
            drafts=store.drafts(sid)
            timeline={e["seq"]:e for e in events}
            inspector=prompt_view(events)
            calls,phase_cost=receipt_summary(events)
            for event in events:
                if event["kind"]!="r3_request":
                    continue
                require(not any(x["event"]>=event["seq"] for x in event["included"]),"future_tool_event_in_prompt")
                for item in event["included"]:
                    if "request" in item:
                        sent=timeline[item["request_event"]]
                        response=timeline[item["event"]]
                        require(response["request"]==sent["seq"] and item["request"]=={"tool":sent["tool"],"args":sent["args"]},
                                "source_pair_mismatch")
                        require(item["content"]==response["response"],"tool_response_mismatch")
            results=[]
            findings=[]
            for x in events:
                if x["kind"]=="response" and x["response"]["tool"]=="query":
                    d=x["response"].get("data",{})
                    query_args=timeline[x["request"]]["args"]
                    results.append({"event":x["seq"],"args":query_args,
                                    "reexecution":verify_query(query_args,x["response"],catalog),
                                    "columns":d.get("columns"),"rows":len(d.get("rows",[])),"truncated":d.get("truncated"),
                                    "error":x["response"].get("error")})
                elif x["kind"]=="r3_parse" and x["status"]=="rejected":
                    findings.append({"event":x["seq"],"error":x["error"],"stage":x.get("stage")})
            attempts={x["attempt"]:x for x in events if x["kind"]=="srp02_submission"}
            repairs_review=[]
            for draft in drafts:
                if draft["submission_id"]:
                    continue
                block=attempts[draft["attempt"]]["seq"]
                current,*_=store._validate(draft["body"],evidence_before(events[:block-1]))
                repairs_review.append({"attempt":draft["attempt"],"event":block,"original":draft["issues"],"current":current})
            summary={"area":spec["area"],"state":run["reason"],"model":run["configuration"],
                     "session":sid,"submission":run["submission_id"],"calls":calls,"phase_cost":phase_cost,
                     "tool_calls":run["research_tool_calls"],"queries":results,"adapter_errors":findings,
                     "rejected_drafts":[d["issues"] for d in drafts if not d["submission_id"]],
                     "offline_draft_revalidation":repairs_review,
                     "partial_revisions":[{k:x[k] for k in ("seq","base_attempt","changes")} for x in events
                                          if x["kind"]=="scholar23_revision_patch"]}
            if run["submission_id"]:
                package=scholar.submission(run["submission_id"])
                store.package12.validate(package)
                base=package["platform"]["event_boundary"]
                rejected,refs,cells,projection,artifacts=store._validate(drafts[-1]["body"],evidence_before(events[:base]))
                require(not rejected and projection["evidence"]==package["evidence"]["evidence"]
                        and refs==package["evidence"]["references"] and cells==package["evidence"]["verified_cells"],
                        "packaged_evidence_fails_replay")
                attachments=[]
                require(len(artifacts)==len(package["artifact_manifest"]),"artifact_count_mismatch")
                for item,(_,_,expected) in zip(package["artifact_manifest"],artifacts):
                    _, actual=store.read_artifact(run["submission_id"],item["id"])
                    require(actual==expected,"artifact_integrity_changed")
                    attachments.append({"title":item["title"],"sha256":item["sha256"],"size":len(actual),
                                        "fields":item["fields"],"event":item["provenance"]["response_event"]})
                content=package["content"]
                summary.update(title=content["title"],positioning=content["overview"]["positioning"],
                               deliverable_type=content["overview"]["content"]["deliverable_type"],
                               tag=content["contribution"]["primary"],claims=content["claims"],
                               evidence_types=dict(Counter(v["type"] for v in package["evidence"]["evidence"].values())),
                               checked_cells=cells,artifacts=attachments,visuals=list(package["evidence"]["visuals"]))
                save(folder,"revision-v0.2.3.json",package)
            save(folder,"model-replay.json",events)
            save(folder,"draft-history.json",drafts)
            save(folder,"prompt-review.json",inspector)
            save(folder,"verification.json",summary)
            report[case]=summary
    save(PRIVATE,"matrix-verification.json",report)
    return report


if __name__=="__main__":
    result=audit()
    print(wire({k:{field:x.get(field) for field in ("state","title","deliverable_type","tag","evidence_types","artifacts")}
                for k,x in result.items()}))
