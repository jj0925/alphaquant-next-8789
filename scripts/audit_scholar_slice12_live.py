"""Export and verify the observed Slice 1.2 research record without model calls."""
import argparse
import csv
from datetime import datetime
import io
import json

from prepare_r2 import DB,PIN,SNAP,sha
from r2_query import wire
from r3_researcher import evidence_before
from run_scholar_slice11 import PRIVATE as OLD
from run_scholar_slice12 import PRIVATE,PRINCIPAL,BRIEF,RETRY
from scholar_phase01 import ROOT,Workspace,digest_bytes,require
from serve_scholar_review import prompt_view
from srp_v022 import Submission12


def save(folder,filename,value):
    (folder/filename).write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


def summarize(journal):
    requested={e["seq"]:e for e in journal if e["kind"]=="r3_request"}
    parsed={e["transport"]:e for e in journal if e["kind"]=="r3_parse"}
    start,first_final=None,None
    events=[]
    for event in journal:
        if event["kind"]!="r3_transport":
            continue
        packet=requested[event["packet"]]
        result=event["result"]
        raw=result["messages"][-1]["text"] if result["messages"] else ""
        try:
            kind=json.loads(raw.strip().removeprefix("```json\n").removesuffix("\n```"))["type"]
        except (ValueError,KeyError,TypeError):
            kind="final" if '"final"' in raw[:100] else "unknown"
        phase="research"
        if kind=="final" and first_final is None:
            first_final=packet["turn"]
            phase="first_delivery"
        elif first_final:
            phase="repair"
        parse=parsed.get(event["seq"],{})
        events.append({"turn":packet["turn"],"input_event":packet["seq"],"receipt_event":event["seq"],"phase":phase,
              "seconds":round((datetime.fromisoformat(event["time"])-datetime.fromisoformat(packet["time"])).total_seconds(),2),
              "usage":result["usage"],"input_bytes":len(packet["stdin"].encode()),"parse_event":parse.get("seq"),
              "adapter_issue":parse.get("error"),"transport":result["status"],"action":kind})
    aggregate={}
    for row in events:
        cost=aggregate.setdefault(row["phase"],{"calls":0,"input_tokens":0,"output_tokens":0,"cached_input_tokens":0})
        cost["calls"]+=1
        for key in ("input_tokens","output_tokens","cached_input_tokens"):
            cost[key]+=(row["usage"] or {}).get(key,0)
    totals={k:sum(x[k] for x in aggregate.values()) for k in ("calls","input_tokens","output_tokens","cached_input_tokens")}
    responses=[e for e in journal if e["kind"]=="response" and e["response"]["tool"] not in {"brief","map"}]
    submissions=[e for e in journal if e["kind"]=="srp02_submission"]
    native=[x for e in journal if e["kind"]=="r3_transport" for x in e["result"]["unexpected"]]
    return {"turns":events,"by_phase":aggregate,"totals":totals,
            "tool_responses":len(responses),"query_responses":sum(e["response"]["tool"]=="query" for e in responses),
            "tool_request_rejections":sum(bool(e["adapter_issue"]) and e["action"]=="tool_request" for e in events),
            "parse_errors":sum(bool(e["adapter_issue"]) and e["action"]!="tool_request" for e in events),
            "submission_rejections":sum(not e["submission_id"] for e in submissions),"unexpected_native_items":native}


def inspect_run(folder=PRIVATE):
    run=json.loads((folder/"run.json").read_bytes())
    require("closed_at" in run,"research_still_running")
    sid=run["session_id"]
    with Workspace(folder/"workspace.sqlite3") as ws:
        scholar=ws.for_principal(*PRINCIPAL)
        journal=scholar.session_events(sid)
        store=Submission12(scholar)
        drafts=store.drafts(sid)
        package=scholar.submission(run["submission_id"]) if run["submission_id"] else None
        verified=[]
        if package:
            store.package12.validate(package)
            boundary=package["platform"]["event_boundary"]
            used=[e for e in journal if e["seq"]<=boundary]
            final=next(d for d in drafts if d["submission_id"]==run["submission_id"])
            errors,refs,cells,projected,artifacts=store._validate(final["body"],evidence_before(used))
            require(not errors and refs==package["evidence"]["references"] and cells==package["evidence"]["verified_cells"],
                    "formal_evidence_differs_from_raw")
            require(projected["visuals"]==package["evidence"]["visuals"],"visual_projection_mismatch")
            require(len(package["artifact_manifest"])==len(artifacts),"artifact_count_mismatch")
            for meta,(spec,view,computed) in zip(package["artifact_manifest"],artifacts):
                _,payload=store.read_artifact(run["submission_id"],meta["id"])
                require(payload==computed,"artifact_rebuild_mismatch")
                if meta["kind"]=="dataset":
                    lines=list(csv.reader(io.StringIO(payload.decode())))
                    require(lines[0]==meta["fields"] and len(lines)-1==meta["row_count"],"csv_manifest_mismatch")
                verified.append({"id":meta["id"],"sha256":meta["sha256"],"bytes":len(payload),"fields":meta["fields"],
                                 "event":meta["provenance"]["response_event"],"row_count":meta["row_count"]})
    require(sha(DB)==PIN["db"] and sha(SNAP/"operator/manifest.json")==PIN["manifest"],"frozen_snapshot_mismatch")
    inspector=prompt_view(journal)
    require(inspector["rounds"] and BRIEF in inspector["rounds"][0]["stdin"],"actual_research_brief")
    configuration=next(e for e in journal if e.get("prompt_profile"))
    code_root=folder/"frozen-code" if (folder/"frozen-code").is_dir() else ROOT/"scripts"
    unchanged={name:sha(code_root/name)==value for name,value in configuration["code_versions"].items()}
    history=[e for e in journal if e["kind"]=="r3_request"]
    require(all(e["sha256"]==digest_bytes(e["stdin"].encode()) for e in history),"input_digest_mismatch")
    save(folder,"model-replay.json",journal)
    save(folder,"prompt-review.json",inspector)
    save(folder,"draft-history.json",drafts)
    if package:
        save(folder,"revision-v0.2.2.json",package)
    result={"research":run["research_id"],"session":sid,"revision":run["submission_id"],"stop":run["reason"],
            "local_access_mode":inspector["access_mode"],"snapshot":"r21-v1","frozen_profile_versions_match":unchanged,
            "artifact_validation":verified,"verified_cells":len(package["evidence"]["verified_cells"]) if package else 0,
            "this_run":summarize(journal),"slice11":summarize(json.loads((OLD/"model-replay.json").read_bytes()))}
    save(folder,"live-verification.json",result)
    return result


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--retry",action="store_true")
    selected=RETRY if cli.parse_args().retry else PRIVATE
    print(wire(inspect_run(selected)))
