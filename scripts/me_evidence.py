"""Verify S research seal and links using only the original archive's read-only connections."""

import argparse
from collections import Counter
from contextlib import closing
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import sqlite3


CASES = (
    "01-objective", "02-data", "03-method", "04-evaluation", "05-discovery",
    "06-decision", "07-luna-data", "08-luna-evaluation",
)


def wire(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def digest(value):
    return sha256(wire(value).encode("utf-8")).hexdigest()


def readonly(path):
    db = sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro", uri=True)
    db.execute("PRAGMA query_only=ON")
    return db


def same(left, right):
    return wire(left) == wire(right)


def parse_csv(payload):
    rows = list(csv.reader(io.StringIO(payload.decode("utf-8-sig"), newline=""), strict=True))
    return (rows[0], rows[1:]) if rows else ([], [])


def verify_case(archive, case, db, journal):
    counts = Counter()
    defects = []
    cautions = []

    def check(condition, name, anchor=None):
        if not condition:
            defects.append({"code": name, "anchor": anchor})
        return condition

    folder = archive / case
    report = json.loads((folder / "revision-v0.2.3.json").read_bytes())
    session = report["platform"]["session_id"]
    submission = report["platform"]["submission_id"]
    boundary = report["platform"]["event_boundary"]
    revision = report["platform"]["revision"]
    content = report["content"]
    evidence = report["evidence"]
    seal = report["payload_sha256"]
    check(report["version"] == "srp.v0.2.3", "unexpected_srp_version")
    check(digest({k: v for k, v in report.items() if k != "payload_sha256"}) == seal, "seal_mismatch")
    row = db.execute("SELECT research_id,revision,body FROM submission WHERE id=?", (submission,)).fetchone()
    check(row and (row[0], row[1]) == (report["platform"]["research_id"], revision)
          and same(json.loads(row[2]), report), "submission_store_mismatch")
    replay = json.loads((folder / "model-replay.json").read_bytes())
    db_events = [json.loads(body) for (body,) in journal.execute(
        "SELECT body FROM events WHERE session=? ORDER BY seq", (session,)
    )]
    check(same(replay, db_events), "event_store_mismatch")
    check(all(e["session"] == session and e["seq"] == index for index,e in
              enumerate(db_events, db_events[0]["seq"] if db_events else 0)), "event_order_mismatch")
    events = {e["seq"]: e for e in db_events}
    check(boundary in events, "missing_event_boundary")
    calls = {e["seq"]: e for e in db_events if e["kind"] == "r3_request"}
    receipts = Counter()
    for ev in db_events:
        if ev["kind"] != "r3_transport":
            continue
        packet = calls.get(ev["packet"])
        if check(packet and packet["seq"] < ev["seq"], "missing_model_request", ev["seq"]):
            check(sha256(packet["stdin"].encode("utf-8")).hexdigest() == packet["sha256"],
                  "model_request_hash_mismatch", packet["seq"])
            receipts[packet["seq"]] += 1
        if ev["result"]["status"] == "completed":
            counts["completed_model_receipts"] += 1
    check(set(receipts) == set(calls) and all(n == 1 for n in receipts.values()),
          "model_request_receipt_cardinality")

    def source_response(seq, anchor):
        ev = events.get(seq, {})
        request = events.get(ev.get("request"), {})
        if not check(type(seq) is int and seq <= boundary and ev.get("kind") == "response"
                     and request.get("kind") == "call" and request["seq"] < seq,
                     "unresolved_source_event", anchor):
            return {}, {}
        return ev["response"], request

    refs = evidence["references"]
    for identity, ref in refs.items():
        response, request = source_response(ref["event"], identity)
        check(same(response.get("data"), ref["data"]), "reference_data_mismatch", identity)
        check(ref["tool"] == request.get("tool") == response.get("tool")
              and ref["snapshot"] == response.get("snapshot") == report["platform"]["snapshot"]["snapshot"]
              and same(request.get("args"), ref["request"]), "reference_provenance_mismatch", identity)
        counts["references"] += 1
    for identity, unit in evidence["evidence"].items():
        ref = refs.get(unit["ref"])
        origin = unit["source"]
        check(ref and origin["response_event"] == ref["event"]
              and origin["snapshot"] == ref["snapshot"]
              and origin["result_sha256"] == digest(ref["data"]), "evidence_provenance_mismatch", identity)
        counts["evidence_items"] += 1

    verified = []
    for claim in content["claims"]:
        counts["claims"] += 1
        identity = claim["id"]
        for link in claim["links"]:
            check(link["evidence"] in evidence["evidence"], "missing_claim_evidence", identity)
        for ref in claim["refs"]:
            check(ref in refs, "missing_claim_reference", identity)
        if not claim["links"]:
            cautions.append({"code": "claim_without_evidence_links", "anchor": identity})
        for cell in claim["cells"]:
            data = refs.get(cell["ref"], {}).get("data", {})
            columns, rows = data.get("columns", []), data.get("rows", [])
            row_index = cell["row"]
            if check(type(row_index) is int and 0 <= row_index < len(rows) and cell["column"] in columns
                     and len(rows[row_index]) == len(columns)
                     and same(rows[row_index][columns.index(cell["column"])],cell["value"]),
                     "claim_cell_mismatch", identity):
                verified.append({"claim_id": identity, "ref_id": cell["ref"], "row": row_index,
                                 "column": cell["column"], "value": cell["value"]})
    indexed = Counter(map(wire, evidence["verified_cells"]))
    confirmed = Counter(map(wire, verified))
    check(not (indexed - confirmed), "verified_cell_index_contains_unconfirmed_cells")
    counts["sealed_cell_index_entries"] = indexed.total()
    counts["independently_confirmed_numeric_cells"] = confirmed.total()
    if unindexed := (confirmed - indexed).total():
        cautions.append({"code": "confirmed_cells_missing_from_sealed_index", "count": unindexed})

    for artifact in report["artifact_manifest"]:
        identity = artifact["local_id"]
        row = db.execute("SELECT payload FROM srp11_artifact WHERE id=? AND submission_id=?",
                         (artifact["id"], submission)).fetchone()
        if not check(row and len(row[0]) == artifact["size"] and sha256(row[0]).hexdigest() == artifact["sha256"],
                     "artifact_seal_mismatch", identity):
            continue
        response, _ = source_response(artifact["source_event"], identity)
        upstream = response.get("data", {})
        provenance = artifact["provenance"]
        check(provenance["result_sha256"] == digest(upstream)
              and same(provenance["source_refs"], response.get("source_refs")), "artifact_provenance_mismatch", identity)
        if artifact["mime"] != "text/csv":
            cautions.append({"code": "artifact_format_unchecked", "anchor": identity})
            continue
        try:
            header, rows = parse_csv(row[0])
        except (UnicodeError, csv.Error):
            defects.append({"code": "csv_parse_failure", "anchor": identity})
            continue
        check(header == artifact["columns"] and len(rows) == artifact["row_count"]
              and all(len(row) == len(header) for row in rows), "csv_structure_mismatch", identity)
        for target, source in artifact["column_mapping"].items():
            cols = upstream.get("columns", [])
            original = upstream.get("rows", [])
            check(target in header and source in cols and len(rows) == len(original)
                  and all(str(old[cols.index(source)]) == new[header.index(target)]
                          if old[cols.index(source)] is not None else new[header.index(target)] == ""
                          for old,new in zip(original, rows) if len(new) == len(header)),
                  "csv_source_cell_mismatch", identity)
        if not artifact.get("group_count_column"):
            cautions.append({"code": "group_count_not_in_csv", "anchor": identity})
        counts["verified_csv_artifacts"] += 1
    for ev in db_events:
        if ev["kind"] == "response" and ev["seq"] <= boundary and ev["response"].get("tool") == "query":
            counts["bounded_aggregate_responses"] += 1
    return {"case": case, "version": report["version"], "revision": revision, "revision_sha256": seal,
            "counts": dict(counts), "integrity_defects": defects, "evidence_limits": cautions,
            "dataset_recount": "not_performed", "scientific_verdict": "undetermined"}


def verify_archive(archive):
    with closing(readonly(archive / "workspace.sqlite3")) as db, closing(
        readonly(archive / "workspace.sqlite3.r2.sqlite3")
    ) as journal:
        return [verify_case(archive, case, db, journal) for case in CASES]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    results = []
    with closing(readonly(args.archive / "workspace.sqlite3")) as db, closing(
        readonly(args.archive / "workspace.sqlite3.r2.sqlite3")
    ) as journal:
        for case in CASES:
            try:
                results.append(verify_case(args.archive, case, db, journal))
            except (ValueError, TypeError, OSError, sqlite3.DatabaseError, KeyError, IndexError) as error:
                results.append({"case": case,
                                "integrity_defects": [{"code": "unreadable_record", "type": type(error).__name__}]})
    totals = Counter()
    for result in results:
        totals.update(result.get("counts", {}))
    value = {"cases": results, "counts": dict(totals),
             "affected_cases": sum(bool(r["integrity_defects"]) for r in results)}
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    print(wire({k: v for k, v in value.items() if k != "cases"}))
    if value["affected_cases"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
