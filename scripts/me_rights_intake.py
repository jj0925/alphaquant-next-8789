"""Apply supplied rights attestations to an exact Memory candidate version."""

import argparse
from copy import deepcopy
import json
import os
from pathlib import Path

from me_baseline import read_json
from me_governance import require_text
from me_memory import AUDIENCES, digest, json_bytes, load_snapshot


def identity(record):
    return digest(json_bytes(record))


def fingerprints(snapshot):
    return {
        "snapshot_id": snapshot["snapshot_id"],
        "sources": [{"id": source["id"], "source_sha256": source["sha256"],
                     "units": [{"id": unit["id"], "unit_sha256": identity(unit)}
                               for unit in snapshot["units"] if unit["source"] == source["id"]]}
                    for source in snapshot["sources"]],
    }


def approved_seed(snapshot, attestation, actor):
    require_text("operator identity", actor, 120)
    if not isinstance(attestation, dict) or attestation.get("snapshot_id") != snapshot["snapshot_id"]:
        raise PermissionError("Rights attestation is not for this candidate snapshot")
    grants = attestation.get("grants")
    if not isinstance(grants, list) or not grants:
        raise ValueError("Provide at least one scoped grant signed off by a human operator")
    seed = deepcopy({"sources": snapshot["sources"], "units": snapshot["units"]})
    if "synonyms" in snapshot:
        seed["synonyms"] = deepcopy(snapshot["synonyms"])
    source_index = {source["id"]: source for source in seed["sources"]}
    unit_index = {unit["id"]: unit for unit in seed["units"]}
    seen = set()
    for grant in grants:
        if set(grant) != {"source", "source_sha256", "basis", "audiences", "reviewed_units"}:
            raise ValueError("Invalid scoped grant fields")
        source = source_index.get(grant["source"])
        if not source or grant["source"] in seen or source["sha256"] != grant["source_sha256"]:
            raise PermissionError("Missing, repeated or changed source")
        if source["selected"] == "excluded" or source["rights"] == "denied" \
                or source["review"] in {"quarantined", "revoked"}:
            raise PermissionError("Excluded or denied source requires separate formal review")
        seen.add(source["id"])
        require_text("authorization basis", grant["basis"], 1000)
        roles = grant["audiences"]
        if not isinstance(roles, list) or not roles or any(not isinstance(a, str) or a not in AUDIENCES for a in roles):
            raise ValueError("Invalid granted audience")
        reviewed = grant["reviewed_units"]
        if not isinstance(reviewed, list) or not reviewed:
            raise ValueError("Grant must identify the exact approved units")
        stamp = {"reason": "human_provided_attestation", "operator": actor,
                 "basis": grant["basis"], "audiences": sorted(set(roles)),
                 "snapshot": snapshot["snapshot_id"]}
        updated = []
        for item in reviewed:
            if set(item) != {"id", "unit_sha256"}:
                raise ValueError("Invalid reviewed unit fields")
            unit = unit_index.get(item["id"])
            if not unit or unit["source"] != source["id"] or identity(unit) != item["unit_sha256"]:
                raise PermissionError("Unit identity, version or source differs from the attestation")
            if unit["selected"] == "excluded" or unit["rights"] == "denied" \
                    or unit["review"] in {"quarantined", "revoked"}:
                raise PermissionError("Excluded or denied unit requires separate formal review")
            updated.append(unit)
        if len({unit["id"] for unit in updated}) != len(updated):
            raise ValueError("Duplicate unit in the rights attestation")
        source.update(selected="selected", rights="cleared", review="approved",
                      audiences=sorted(set(source.get("audiences", [])) | set(roles)),
                      authorization_ref={**stamp, "prior": source.get("authorization_ref")})
        for unit in updated:
            unit.update(selected="selected", rights="cleared", review="approved",
                        audiences=sorted(set(unit.get("audiences", [])) | set(roles)),
                        authorization_ref={**stamp, "prior": unit.get("authorization_ref")})
    return {**seed, "parent_snapshot": snapshot["snapshot_id"],
            "rights_attestation_sha256": identity(attestation)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--attestation", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if bool(args.attestation) != bool(args.output):
        parser.error("Attestation and unpublished output must be supplied together")
    snapshot = load_snapshot(args.snapshot)
    if not args.attestation:
        print(json.dumps(fingerprints(snapshot), ensure_ascii=False, indent=2))
        return
    result = approved_seed(snapshot, read_json(args.attestation), os.getlogin())
    with args.output.open("xb") as file:
        file.write(json_bytes(result))
    print("Wrote an unpublished seed. Freeze a new snapshot and record separate human admissions in the ledger.")


if __name__ == "__main__":
    main()
