"""Re-execute sealed aggregate requests on the hash-pinned exploration snapshot."""

import argparse
import json
from pathlib import Path

from me_evidence import CASES, digest
from prepare_r2 import PIN, sha, verify_bundle
from r2_query import query


def recount(archive, scholar_root):
    environment = scholar_root / "data/environments/home-credit"
    manifest = json.loads((environment / "environment.json").read_bytes())
    verify_bundle(environment, manifest)
    db = scholar_root / "data/r21-v1/explore/home_credit.duckdb"
    operator_manifest = scholar_root / "data/r21-v1/operator/manifest.json"
    if manifest["frozen"] != PIN or sha(db) != PIN["db"] or sha(operator_manifest) != PIN["manifest"]:
        raise ValueError("The pinned exploration snapshot or its manifest changed")
    catalog = json.loads((environment / "catalog.json").read_bytes())
    if catalog["snapshot"] != manifest["snapshot"] or catalog["split_sha256"] != manifest["split"]:
        raise ValueError("Catalog and environment disagree on scope")
    receipts = []
    for case in CASES:
        report = json.loads((archive / case / "revision-v0.2.3.json").read_bytes())
        boundary = report["platform"]["event_boundary"]
        session = report["platform"]["session_id"]
        archive_events = json.loads((archive / case / "model-replay.json").read_bytes())
        events = {ev["seq"]: ev for ev in archive_events if ev["session"] == session and ev["seq"] <= boundary}
        for e in events.values():
            original = e.get("response", {})
            if original.get("tool") != "query" or "data" not in original:
                continue
            call = events[e["request"]]
            spec = call["args"]
            if call["tool"] != "query" or not spec.get("metrics") or spec.get("select"):
                raise ValueError("Only original aggregate queries are permitted for recount")
            replay = query(db, catalog, spec)
            old_hash = digest(original["data"])
            new_hash = digest(replay["data"]) if "data" in replay else None
            receipts.append({"case": case, "revision_sha256": report["payload_sha256"],
                             "session": session, "response_event": e["seq"], "request_event": call["seq"],
                             "request_sha256": digest(spec), "original_data_sha256": old_hash,
                             "recount_data_sha256": new_hash, "passed": old_hash == new_hash,
                             "columns": original["data"]["columns"],
                             "group_rows": len(original["data"]["rows"]),
                             "truncated": original["data"]["truncated"],
                             "recount_error": replay.get("error")})
    return {"scope": "r21-v1/explore", "engine": manifest["engine"],
            "database_sha256": PIN["db"], "manifest_sha256": PIN["manifest"],
            "limitation": "Recount with frozen R2 query implementation, not independent SQL or scientific replication.",
            "receipts": receipts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("scholar_root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = recount(args.archive, args.scholar_root)
    with args.output.open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    passed = sum(item["passed"] for item in result["receipts"])
    print(json.dumps({"passed": passed, "total": len(result["receipts"])}))
    if passed != len(result["receipts"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
