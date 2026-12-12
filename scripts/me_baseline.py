"""Assemble per-claim factual review without assessing scientific support."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

from me_evidence import CASES, digest, verify_archive


def read_json(path):
    return json.loads(path.read_bytes())


def verify_recounts(recount):
    entries = {}
    for item in recount["receipts"]:
        key = item["case"], item["session"], item["response_event"]
        if key in entries:
            raise ValueError("Duplicate R2 recount receipt")
        entries[key] = item
    return entries


def scan_case(archive, case, audit, receipts, independent_receipts):
    directory = archive / case
    package = read_json(directory / "revision-v0.2.3.json")
    platform = package["platform"]
    if audit["revision_sha256"] != package["payload_sha256"]:
        raise ValueError(f"Unmatched audit for {case}")
    run = read_json(directory / "run.json")
    for key in ("research_id", "session_id", "submission_id"):
        if run[key] != platform[key]:
            raise ValueError(f"Unmatched run identity for {case}: {key}")
    companion = {}
    for name in ("run.json", "model-replay.json", "prompt-review.json", "draft-history.json", "verification.json"):
        raw = (directory / name).read_bytes()
        json.loads(raw)
        companion[name] = sha256(raw).hexdigest()

    provenance = package["evidence"]
    references = {}
    for ref_id, ref in provenance["references"].items():
        receipt = receipts.get((case, platform["session_id"], ref["event"]))
        independent = independent_receipts.get((case, platform["session_id"], ref["event"]))
        data = ref["data"]
        counted = None
        if receipt:
            counted = receipt["passed"] and receipt["revision_sha256"] == audit["revision_sha256"] \
                and receipt["request_sha256"] == digest(ref["request"]) \
                and receipt["original_data_sha256"] == digest(data) \
                and receipt["recount_data_sha256"] == digest(data)
        query = ref["tool"] == "query"
        independent_result = None
        if independent:
            independent_result = (
                independent["revision_sha256"] == audit["revision_sha256"]
                and independent["request_sha256"] == digest(ref["request"])
                and independent["original_data_sha256"] == digest(data)
                and independent["passed"] is True
            )
        references[ref_id] = {
            "type": ref["tool"], "ref": ref_id, "event": ref["event"],
            "grain": data.get("grain"), "columns": data.get("columns", []),
            "rows": len(data.get("rows", [])) if query else None,
            "truncated": data.get("truncated"), "recount": counted,
            "row_count_column": "count" in data.get("columns", []),
            "source_table": ref["request"].get("table") if query else None,
            "filter_count": len(ref["request"].get("where", [])) if query else None,
            "independent_recount": independent_result,
            "denominator": {k: independent[k] for k in (
                "grain", "denominator_sha256", "denominator_missing_from_projection", "average_excludes_missing_values"
            )} if independent_result else None,
        }
    claims = []
    for claim in package["content"]["claims"]:
        links = [
            {"evidence": link["evidence"], "relation_reported_by_author": link["relation"],
             "ref": provenance["evidence"][link["evidence"]]["ref"]}
            for link in claim["links"]
        ]
        cited = [references[ref] for ref in sorted({link["ref"] for link in links} | set(claim["refs"]))]
        if audit["integrity_defects"] or any(
            ref["recount"] is False or ref["independent_recount"] is False for ref in cited
        ):
            integrity = "fail"
        elif not cited:
            integrity = "insufficient_evidence"
        elif any(ref["truncated"] or (ref["type"] == "query" and ref["recount"] is not True) for ref in cited):
            integrity = "pass_limited"
        else:
            integrity = "pass"
        claims.append({
            "id": claim["id"], "origin": "author_original", "kind": claim["kind"],
            "source_pointer": f"/content/claims/{len(claims)}/statement",
            "layer1": {"integrity": integrity, "numeric_cells": len(claim["cells"]), "references": cited},
            "author_evidence_links": links,
            "layer2": {"support": "undetermined", "grade": None, "status": "awaiting_scientific_review"},
        })
    model_review = {"status": "not_executed", "model": None, "scoring": None}
    scope_receipts = [ref for key, ref in independent_receipts.items()
                      if key[:2] == (case, platform["session_id"])]
    limits = list(audit["evidence_limits"])
    integrity = list(audit["integrity_defects"])
    failures = sum(ref["passed"] is not True for ref in scope_receipts)
    if failures:
        integrity.append({"code": "independent_recount_mismatch", "count": failures})
    for ref_id, ref in references.items():
        if (ref["denominator"] or {}).get("denominator_missing_from_projection"):
            limits.append({"code": "denominator_not_in_source_projection", "anchor": ref_id})
    return {
        "case": case, "version": package["version"], "seal": package["payload_sha256"],
        "source": {"research_id": platform["research_id"], "submission_id": platform["submission_id"],
                   "revision": platform["revision"], "session": platform["session_id"],
                   "event_boundary": platform["event_boundary"], "companions_sha256": companion,
                   "submitted_at": platform["submitted_at"], "visibility": platform["publication_status"]},
        "research_type": package["content"]["overview"]["content"].get("deliverable_type"),
        "layer1": {"status": "fail" if integrity else "pass_limited" if limits else "pass",
                   "counts": audit["counts"], "limits": limits,
                   "integrity_defects": integrity, "independent_queries_verified": len(scope_receipts) - failures},
        "claims": claims, "model_review": model_review,
        "layer3": {"status": "awaiting_scientific_review"},
        "disposition": "awaiting_human_review",
        "artifacts": [{"id": a["local_id"], "sha256": a["sha256"], "mime": a["mime"],
                       "source_event": a["source_event"]} for a in package["artifact_manifest"]],
    }


def assemble(archive, recount, independent=None):
    audits = verify_archive(archive)
    receipts = verify_recounts(recount)
    independent_receipts = verify_recounts(independent) if independent else {}
    if independent and (
        any(independent[key] != recount[key] for key in ("scope", "database_sha256", "manifest_sha256"))
        or set(independent_receipts) != set(receipts)
        or any(
            value[field] != receipts[key][field]
            for key, value in independent_receipts.items()
            for field in ("revision_sha256", "request_event", "request_sha256", "original_data_sha256")
        )
    ):
        raise ValueError("Independent recount does not match the exact archived request set")
    cases = [scan_case(archive, case, audit, receipts, independent_receipts)
             for case, audit in zip(CASES, audits, strict=True)]
    artifact_index = defaultdict(list)
    for case in cases:
        for artifact in case["artifacts"]:
            artifact_index[artifact["sha256"]].append({"case": case["case"], "artifact": artifact["id"]})
    overlaps = []
    for seal, items in artifact_index.items():
        for left, right in combinations(items, 2):
            if left["case"] != right["case"]:
                overlaps.append({"sha256": seal, "left": left, "right": right,
                                 "meaning": "identical_artifact_bytes", "scientific_overlap": "undetermined"})
    counts = Counter(claim["layer1"]["integrity"] for case in cases for claim in case["claims"])
    return {"format": "me.evidence_baseline.v1", "review_executed": False,
            "scope": recount["scope"], "case_count": len(cases), "claim_counts": dict(counts),
            "evidence_byte_overlap": overlaps, "cases": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("recount", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--independent", type=Path)
    args = parser.parse_args()
    result = assemble(args.archive, read_json(args.recount), read_json(args.independent) if args.independent else None)
    with args.output.open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({key: result[key] for key in ("case_count", "claim_counts", "evidence_byte_overlap")}))


if __name__ == "__main__":
    main()
