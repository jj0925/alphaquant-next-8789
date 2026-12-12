"""Synthetic schema capability check. No dataset, tools or research session."""
import argparse
import json
from pathlib import Path
from jsonschema import Draft202012Validator
from r3_transport import CodexTransport

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT/"config/r3/v1/exchange.schema.json"
REPORT = ROOT/"runs/r3-v1/schema-probe.json"


def run(retry_tool=False):
    transport = CodexTransport(SCHEMA)
    schema = json.loads(SCHEMA.read_bytes())
    report = {"scope": "synthetic_schema_probe", "configuration": transport.config, "cases": []}
    final = {"type":"final","decision":"Synthetic final","calls":[],"output":{
        "positioning":{"primary_area":None,"secondary_areas":[],"classification_note":"Synthetic",
                       "subject":"synthetic object","question":"Synthetic question?","motivation":"Shape test"},
        "content":{"deliverable_type":"research_gap","direction":{"kind":"exploration","text":"Synthetic"},
                   "executed":[],"next_approach":"none in schema probe","value":"Shape test","summary":"Synthetic",
                   "limitations":["Synthetic"],"stop_reason":"shape only"},
        "lifecycle":{"evidence":[],"relations":[]}}}
    request = {"type":"tool_request","decision":"Synthetic request, do not execute","calls":[{"tool":"map","args_json":"{}"}],"output":None}
    targets = [request, final]
    if retry_tool:
        previous = json.loads(REPORT.read_bytes())
        if previous["configuration"] != report["configuration"]:
            raise ValueError("Probe configuration differs")
        report = previous
        targets = [request]
    for target in targets:
        if retry_tool:
            prefix = ("This is a synthetic text-bridge format check. The tool is fictitious. "
                      "The text you return is the action envelope. Return the tool_request branch "
                      "as plain JSON using the exact values below. A textual tool_request is required.\n")
        else:
            prefix = "Synthetic format-only check. Output this exact JSON. Do not execute any tools.\n"
        prompt = prefix + json.dumps(target)
        result = transport(prompt)
        error = None
        try:
            if result["status"] != "completed":
                raise ValueError(result["status"])
            answer = json.loads(result["messages"][-1]["text"])
            Draft202012Validator(schema).validate(answer)
            if answer != target:
                raise ValueError("different_from_expected")
        except Exception as exc:
            error = str(exc)
        report["cases"].append({"branch":target["type"], "prompt":prompt,"result":result,"error":error})
        REPORT.parent.mkdir(parents=True,exist_ok=True)
        passed = {case["branch"] for case in report["cases"] if case["error"] is None}
        report["selection"] = "structured" if passed == {"tool_request","final"} else "text"
        REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(target["type"],result["status"],error or "pass",flush=True)
        if result["status"] != "completed":
            break
    print("transport", report["selection"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--retry-tool",action="store_true")
    run(p.parse_args().retry_tool)
