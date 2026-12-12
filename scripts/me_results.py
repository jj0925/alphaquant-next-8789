"""Project completed E reviews and descriptive pair differences from preserved receipts."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from me_agent import codex_review_prompt
from me_baseline import read_json
from me_evidence import digest
from me_rubric import RUBRIC, RUBRIC_VERSION, validate_review


def review_receipt(path, plan, expected, arm):
    if not path.exists():
        return {"status": "not_executed", "arm": arm, "model_calls": 0}
    raw = path.read_bytes()
    if len(raw) > 40_000_000:
        raise ValueError("Review receipt exceeds the private projection limit")
    lines = raw.splitlines()
    if not raw.endswith(b"\n"):
        lines = lines[:-1]
    if not lines:
        return {"status": "incomplete", "arm": arm, "model_calls": 0}
    entries = [json.loads(line) for line in lines]
    if not entries or entries[0]["event"] != "run_started":
        raise ValueError("Missing review start receipt")
    start = entries[0]
    for key, value in {
        "case": expected["case"], "seal": expected["source_revision"], "mode": arm,
        "model": plan["model"], "runtime_id": plan["runtime_id"],
        "snapshot_id": plan["snapshot_id"], "rubric_version": RUBRIC_VERSION,
        "transport": plan.get("transport", "local_loopback_chat"),
    }.items():
        if start.get(key) != value:
            raise ValueError(f"Review receipt identity differs on {key}")

    requests, responses, delivered = {}, {}, {}
    lookups = []
    scores = None
    usage = Counter()
    for event in entries[1:]:
        kind = event["event"]
        turn = event.get("turn")
        if kind == "model_request":
            data = event["input"]
            if turn in requests or event["sha256"] != digest(data) or digest(data["packet"]) != expected["input_sha256"]:
                raise ValueError("Review request does not match exact input")
            if data["rubric"]["version"] != RUBRIC_VERSION or data["review_mode"] != arm:
                raise ValueError("Rubric or arm changed after the run started")
            requests[turn] = data
        elif kind == "model_response":
            item = event["receipt"]
            if turn not in requests or turn in responses or item.get("model") != plan["model"] or item.get("fixture"):
                raise ValueError("Unpaired or synthetic model response")
            if item.get("request_settings") != plan["settings"]:
                raise ValueError("Unexpected model request settings")
            if plan.get("transport") == "codex_cli_readonly":
                cli = item.get("cli_receipt", {})
                request_hash = sha256(codex_review_prompt(requests[turn]).encode("utf-8")).hexdigest()
                if item.get("request_wire_sha256") != request_hash or cli.get("status") != item.get("transport_status"):
                    raise ValueError("Codex request or transport status differs from its receipt")
                if item["transport_status"] == "completed" and (
                    not item.get("response_id") or cli.get("thread") != item["response_id"]
                    or cli.get("usage") != item.get("usage") or not cli.get("messages")
                    or cli["messages"][-1]["text"] != item["text"] or cli.get("unexpected")
                ):
                    raise ValueError("Codex response differs from the completed CLI receipt")
            responses[turn] = item
            for key, value in (item.get("usage") or {}).items():
                if type(value) is int and value >= 0:
                    usage[key] += value
        elif kind == "memory_lookup":
            match = event["reply"]
            if turn not in responses or not isinstance(match.get("lookup_id"), int) or arm != "with_memory" \
                    or match["snapshot_id"] != plan["snapshot_id"] or match["audience"] != "evolution":
                raise ValueError("Memory receipt violates the planned boundary")
            if any(item["source"] not in plan["authorized_source_ids"] for item in match["hits"]):
                raise ValueError("Memory receipt includes a source outside the frozen comparison")
            search = json.loads(responses[turn]["text"])
            if search.get("action") != "search" or search.get("claim_id") != event["claim"] \
                    or search.get("query") != match["query"] or (search.get("facets") or {}) != match["facets"]:
                raise ValueError("Lookup was not requested by the recorded model response")
            for item in match["hits"]:
                delivered[item["id"]] = item
            lookups.append({"claim": event["claim"], "lookup_id": match["lookup_id"], "query": match["query"],
                            "hit_count": len(match["hits"]), "turn": turn, "_reply": match,
                            "sources": [{"unit": item["id"], "source_id": item["source"],
                                         "title": item["source_title"], "url": item["source_url"],
                                         "sha256": item["source_sha256"], "evidence": item["evidence"]}
                                        for item in match["hits"]]})
        elif kind == "review_validated":
            if scores is not None or not responses or set(responses) != set(requests):
                raise ValueError("Review has incomplete input and response receipts")
            if plan.get("transport") == "codex_cli_readonly" and any(
                item.get("transport_status") != "completed" for item in responses.values()
            ):
                raise ValueError("Review includes a failed Codex response")
            if arm == "with_memory" and not lookups:
                raise ValueError("Memory arm did not make a model-selected lookup")
            last = max(responses)
            reply = json.loads(responses[last]["text"])
            scores = event["review"]
            if reply.get("action") != "submit" or reply.get("review") != scores:
                raise ValueError("Validated review differs from model output")
            if set(event["delivered_memory"]) != set(delivered):
                raise ValueError("Evaluated citations differ from the logged Memory results")
            if validate_review(scores, requests[last]["packet"], list(delivered.values())):
                raise ValueError("Review fails citation or score validation")
            prior = {entry["turn"]: entry["result"] for entry in requests[last]["previous_actions"]}
            if any(prior.get(lookup["turn"]) != lookup["_reply"] for lookup in lookups):
                raise ValueError("Final model input did not receive the logged Memory replies")
    for lookup in lookups:
        lookup.pop("_reply")
    common = {"arm": arm, "model": plan["model"], "model_calls": len(requests),
              "received_responses": len(responses), "usage": dict(usage),
              "transport": plan.get("transport", "local_loopback_chat"), "settings": plan["settings"],
              "response_ids": [item["response_id"] for item in responses.values() if item.get("response_id")],
              "snapshot_id": plan["snapshot_id"], "rubric_version": RUBRIC_VERSION,
              "authorized_source_count": len(plan["authorized_source_ids"]),
              "retrieved_source_count": len({item["source"] for item in delivered.values()}),
              "lookups": lookups}
    if not scores or entries[-1]["event"] != "review_validated":
        return {**common, "status": "incomplete", "stop_reason": entries[-1].get("reason")}
    return {**common, "status": "awaiting_human_validation", "model_review": scores,
            "sha256": sha256(raw).hexdigest()}


def pair_summary(arms):
    without, with_memory = arms.get("without_memory"), arms.get("with_memory")
    if not without or not with_memory or not all(
        item["status"] == "awaiting_human_validation" for item in (without, with_memory)
    ):
        return {"status": "incomplete_pair", "scientific_improvement": "undetermined"}
    left, right = without["model_review"], with_memory["model_review"]
    changes = []
    for dimension in RUBRIC:
        a, b = left["scores"][dimension], right["scores"][dimension]
        changes.append({"dimension": dimension, "without_memory": a["score"], "with_memory": b["score"],
                        "difference": b["score"] - a["score"] if a["status"] == b["status"] == "scored" else None})
    return {"status": "observed_pair_pending_human_validation", "scientific_improvement": "undetermined",
            "score_changes": changes, "claims_changed": [key for key in left["claims"]
                 if left["claims"][key]["support"] != right["claims"][key]["support"]
                 or left["claims"][key]["grade"] != right["claims"][key]["grade"]],
            "relation_types": {"without_memory": sorted({item["relation"] for item in left["comparison_relations"]}),
                               "with_memory": sorted({item["relation"] for item in right["comparison_relations"]})}}


def collect(directory, baseline):
    plan = read_json(directory / "experiment.json")
    if plan.get("transport", "local_loopback_chat") not in {"local_loopback_chat", "codex_cli_readonly"}:
        raise ValueError("Unrecognized recorded E transport")
    if plan.get("version") != "me.experiment.v1" or not isinstance(plan.get("arms"), list) \
            or not plan["arms"] or not set(plan["arms"]) <= {"without_memory", "with_memory"}:
        raise ValueError("Unrecognized E experiment plan")
    approved = {case["case"]: case["seal"] for case in baseline["cases"]}
    results = {}
    for case in plan["cases"]:
        name = case["case"]
        if name not in approved or approved[name] != case["source_revision"] or name in results:
            raise ValueError("Planned E input differs from the verified baseline")
        runs = {arm: review_receipt(directory / f"{name}.{arm}.jsonl", plan, case, arm) for arm in plan["arms"]}
        results[name] = {"arms": runs, "comparison": pair_summary(runs)}
    return {"status": "collected", "results": results,
            "case_count": len(results), "approved_source_count": len(plan["authorized_source_ids"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("experiment", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = collect(args.experiment, read_json(args.baseline))
    with args.output.open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    counts = Counter(arm["status"] for row in result["results"].values() for arm in row["arms"].values())
    print(json.dumps({"cases": result["case_count"], "review_status": counts}))


if __name__ == "__main__":
    main()
