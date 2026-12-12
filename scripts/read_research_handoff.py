"""Read a ResearchHandoff without loading Researcher or opening the R2 database."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from jsonschema import Draft202012Validator

SCHEMA = Path(__file__).resolve().parents[1]/"config/r3/v1/handoff.schema.json"


def read(path):
    handoff = json.loads(path.read_bytes())
    Draft202012Validator(json.loads(SCHEMA.read_bytes())).validate(handoff)
    if handoff["session_id"] != handoff["evidence"]["session_id"]:
        raise ValueError("Session reference mismatch")

    def read_ref(ref, name):
        if ref["path"] != name:
            raise ValueError("Unsupported artifact location")
        raw = (path.parent/name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != ref["sha256"]:
            raise ValueError(f"Artifact digest mismatch: {name}")
        return raw

    if handoff["status"] == "completed":
        output = json.loads(read_ref(handoff["output_ref"], "r1-output.json"))
        if (output != handoff["output"] or output["positioning"]["question"] != handoff["question"] or
            output["content"]["deliverable_type"] != handoff["deliverable_type"] or
            handoff["raw_model_ref"] is None or handoff["evidence"]["verification"] == "not_completed"):
            raise ValueError("Inconsistent completed handoff")
    elif handoff["output"] is not None or handoff["output_ref"] is not None or handoff["evidence"]["verification"] != "not_completed":
        raise ValueError("Unfinished handoff contains a result")
    if handoff["raw_model_ref"]:
        read_ref(handoff["raw_model_ref"], "model-original.txt")
    return handoff


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("handoff",type=Path)
    out=read(p.parse_args().handoff)
    print(json.dumps({key:out[key] for key in ("version","research_id","session_id","mode","question",
          "deliverable_type","status","stop_reason","evidence")},ensure_ascii=False,indent=2))
