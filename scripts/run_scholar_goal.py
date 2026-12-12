"""Bounded commands for the one transport probe, six cases and two targeted checks."""
import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError
from r2_query import wire
from r3_transport import CodexTransport,digest_bytes
from scholar_goal_runtime import execute
from scholar_phase01 import ROOT, Workspace, require
from srp_v023 import CONFIG

PRIVATE=ROOT/"runs/scholar-architecture-goal"
PRINCIPAL=("goal-external-adapter","authorized-research-agent")
PROBE_MODEL, PROBE_EFFORT = "gpt-5.6-luna", "low"
SUPPLEMENTS = {
    "07-luna-data": "02-data",
    "08-luna-evaluation": "04-evaluation",
}


def research_cases():
    matrix = json.loads((CONFIG/"matrix.json").read_bytes())
    supplements = {name: dict(matrix[base]) for name,base in SUPPLEMENTS.items()}
    supplements["08-luna-evaluation"]["instruction"] += (
        " 可先查證一個可比較的評估前提。如能取得適合的聚合結果，用一個有研究用途的正文表或圖展示，並如實交代尚缺的驗證。")
    return matrix, supplements


def probe():
    schema=CONFIG/"transport-probe.schema.json"
    expected={"action":"tool","tool":"field","args":{"table":"fixture","column":"marker"}}
    prompt="Synthetic formatting probe. Do not call tools. Return exactly this small JSON object:\n"+wire(expected)
    transport=CodexTransport(schema,model=PROBE_MODEL,effort=PROBE_EFFORT)
    result=transport(prompt)
    error=None
    try:
        require(result["status"]=="completed",result["status"])
        answer=json.loads(result["messages"][-1]["text"])
        Draft202012Validator(json.loads(schema.read_bytes())).validate(answer)
        require(answer==expected,"response differs from synthetic input")
    except (ValueError,KeyError,IndexError,TypeError,ValidationError) as exc:
        error=str(exc)
    return {"mode":"synthetic_transport_probe","configuration":transport.config,"stdin":prompt,
            "sha256":digest_bytes(prompt.encode()),"result":result,"error":error}


def main():
    matrix,supplements=research_cases()
    p=argparse.ArgumentParser(description=__doc__)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument("--probe",action="store_true")
    group.add_argument("--case",choices=matrix.keys())
    group.add_argument("--supplement",choices=supplements.keys())
    args=p.parse_args()
    PRIVATE.mkdir(parents=True,exist_ok=True)
    if args.probe:
        target=PRIVATE/"transport-probe.json"
        with target.open("x",encoding="utf-8") as f:
            f.write(wire({"status":"started"}))
        result=probe()
        target.write_text(wire(result),encoding="utf-8")
        print(wire({k:v for k,v in result.items() if k not in ("stdin","result")}|{"usage":result["result"]["usage"]}))
        return int(result["error"] is not None)
    report=json.loads((PRIVATE/"transport-probe.json").read_bytes())
    require("result" in report and report["result"]["status"]=="completed","transport_probe_missing")
    case=args.case or args.supplement
    folder=PRIVATE/case
    require(not folder.exists(),"case_already_started")
    transport=CodexTransport()
    transport.config["fallback_reason"]="Structured probe confirmed a different model configuration only; this run uses locally validated JSON."
    brief={**(matrix | supplements)[case],"case":case,"once":True}
    with Workspace(PRIVATE/"workspace.sqlite3") as ws:
        try:
            scholar=ws.for_principal(*PRINCIPAL)
        except ValueError as exc:
            if str(exc)!="not_found":
                raise
            ws.provision(*PRINCIPAL)
            scholar=ws.for_principal(*PRINCIPAL)
        research=scholar.create_research("Scholar 相容性驗收 "+case)["id"]
        state=execute(scholar,research,folder,brief,transport)
    print(wire(state))
    return int(state["submission_id"] is None)


if __name__=="__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
