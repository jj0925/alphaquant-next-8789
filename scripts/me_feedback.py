"""Prepare E-reviewed Scholar claims for a separate, unpublished Memory snapshot."""

import argparse
import json
from pathlib import Path
import re

from me_baseline import read_json
from me_evidence import digest
from me_governance import is_sha, require_text
from me_memory import json_bytes
from me_results import collect


PENDING = {
    "selected": "pending", "rights": "pending", "review": "pending",
    "verification": "unverified", "audiences": [],
}


def pointer_token(value):
    return value.replace("~", "~0").replace("/", "~1")


def prepare_entry(archive, baseline_case, completed_review, chosen):
    case = baseline_case["case"]
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", case):
        raise ValueError("Invalid source case")
    package_file = case + "/revision-v0.2.3.json"
    report = read_json(archive / case / "revision-v0.2.3.json")
    seal = report["payload_sha256"]
    if seal != baseline_case["seal"] or seal != digest({k: v for k, v in report.items() if k != "payload_sha256"}):
        raise ValueError("Feedback must reference a verified sealed Revision")
    review_id = completed_review.get("sha256")
    if completed_review.get("status") != "awaiting_human_validation" or not is_sha(review_id):
        raise ValueError("Only an evidenced model review may be prepared for pending intake")
    reviewed = completed_review["model_review"]
    if reviewed["case_seal"] != seal:
        raise ValueError("Review refers to another research revision")
    content = report["content"]
    author = report["platform"]["scholar_id"]
    source_id = "SCHOLAR-" + report["platform"]["research_id"] + "-" + seal[:16]
    source = {
        "id": source_id, "title": content["title"], "type": "Scholar SRP",
        "url": "/?case=" + case, "author": author, "collection": "scholar",
        "file": package_file, "revision": seal, "research_case": case, "prior_evaluation": review_id,
        **PENDING,
    }
    author_claim = {claim["id"]: (position, claim) for position, claim in enumerate(content["claims"])}
    layer1 = {item["id"]: item["layer1"]["integrity"] for item in baseline_case["claims"]}
    evidence = report["evidence"]["evidence"]
    units = []
    seen = set()
    for selection in chosen:
        claim_id = selection["claim"]
        if claim_id in seen or claim_id not in author_claim or layer1[claim_id] == "fail":
            raise ValueError("Choose a unique claim from the structurally verified source")
        seen.add(claim_id)
        number, observation = author_claim[claim_id]
        judgment = reviewed["claims"][claim_id]
        conditions, limitations, tags = selection["conditions"], selection["limitations"], selection["tags"]
        require_text("candidate conditions", conditions)
        require_text("candidate limitations", limitations)
        if not isinstance(tags, list) or not 1 <= len(tags) <= 20:
            raise ValueError("Candidate requires between 1 and 20 searchable tags")
        for tag in tags:
            require_text("candidate tag", tag, 80)
        refs = [f"/content/claims/{number}"]
        for link in observation["links"]:
            evidence_id = link["evidence"]
            refs.extend([
                "/evidence/evidence/" + pointer_token(evidence_id),
                "/evidence/references/" + pointer_token(evidence[evidence_id]["ref"]) + "/data",
            ])
        unit_type = "hypothesis" if observation["kind"] == "hypothesis" else "result"
        summary = observation["statement"]
        if judgment["support"] == "contradicted":
            unit_type = "warning"
            summary = "E 對原主張提出反證，仍待人工核查。原主張：" + summary
        elif observation["kind"] == "inference":
            summary = "作者推論：" + summary
        units.append({
            "id": source_id + "-" + claim_id, "source": source_id, "kind": unit_type,
            "summary": summary, "conditions": conditions, "limitations": limitations,
            "tags": list(dict.fromkeys(tags)), "relations": [],
            "evidence": [{"file": package_file, "kind": "json_pointer", "pointer": item}
                         for item in dict.fromkeys(refs)],
            "attribution": {"claim": claim_id, "origin": "author_original", "revision": seal,
                            "evaluation": review_id, "assessment": judgment["support"],
                            "grade": judgment["grade"]},
            **PENDING,
        })
    if not units:
        raise ValueError("Choose at least one candidate claim")
    return {"sources": [source], "units": units}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--experiment", type=Path, required=True)
    parser.add_argument("--seed", type=Path, required=True)
    parser.add_argument("--selections", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", required=True)
    parser.add_argument("--arm", choices=["with_memory", "without_memory"], required=True)
    args = parser.parse_args()
    baseline = read_json(args.baseline)
    selected = next((case for case in baseline["cases"] if case["case"] == args.case), None)
    if selected is None:
        parser.error("Unknown case")
    reviews = collect(args.experiment, baseline)["results"]
    completed = reviews.get(args.case, {}).get("arms", {}).get(args.arm)
    if not completed:
        parser.error("No review for this case and arm")
    seed = read_json(args.seed)
    proposed = prepare_entry(args.archive, selected, completed, read_json(args.selections))
    for key in ("sources", "units"):
        known = {entry["id"] for entry in seed[key]}
        if any(entry["id"] in known for entry in proposed[key]):
            raise ValueError("There is already a candidate for this version")
        seed[key].extend(proposed[key])
    with args.output.open("xb") as file:
        file.write(json_bytes(seed))
    print(json.dumps({"staged_unpublished": len(proposed["units"])}))


if __name__ == "__main__":
    main()
