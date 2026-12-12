"""Stage earlier project-owned observations for an isolated E-only comparison."""

import argparse
from datetime import datetime
from pathlib import Path

from me_agent import prepare_packet
from me_baseline import read_json
from me_evidence import verify_archive
from me_governance import Governance
from me_memory import compile_snapshot, json_bytes


def build(archive, baseline, target, basis):
    cases = read_json(baseline)["cases"]
    verified = {row["case"]: row for row in verify_archive(archive)}
    last = next(case for case in cases if case["case"] == target)
    cutoff = datetime.fromisoformat(last["source"]["submitted_at"])
    eligible = dict(selected="selected", rights="cleared", review="approved",
                    verification="unverified", audiences=["evolution"], authorization_ref=basis)
    sources, units = [], []
    for case in cases:
        audit = verified[case["case"]]
        if datetime.fromisoformat(case["source"]["submitted_at"]) >= cutoff:
            continue
        if audit["integrity_defects"] or audit["revision_sha256"] != case["seal"]:
            raise ValueError("Invalid prior research seal")
        packet = prepare_packet(archive, case)
        run = case["case"]
        identity = "PRIOR-" + run
        file = run + "/revision-v0.2.3.json"
        metadata = read_json(archive / file)["content"]
        sources.append(dict(id=identity, title=metadata["title"], file=file,
                            type="project-owned experimental reference", url="/?case="+run,
                            author="AlphaQuant Scholar", **eligible))
        for pos, claim in enumerate(packet["claims"]):
            ids = [link["evidence"] for link in claim["links"] if link["relation"] == "supports"]
            refs = [(key, packet["evidence"][key]) for key in ids
                    if packet["evidence"][key]["type"] == "query"]
            if claim["kind"] != "observation" or not refs or packet["claim_layer1"][claim["id"]]["integrity"] != "pass":
                continue
            fields = [col for _, ref in refs for col in ref["data"].get("columns", [])]
            tags = list(dict.fromkeys(fields + [field.rsplit(".", 1)[-1] for field in fields]))
            if any("CODE_GENDER" in col for col in fields):
                tags.extend(["性別", "gender"])
            citations = [{"file": file, "kind": "json_pointer", "pointer": f"/content/claims/{pos}"}]
            for key, ref in refs:
                citations.append({"file": file, "kind": "json_pointer",
                                  "pointer": "/evidence/evidence/" + key})
                citations.append({"file": file, "kind": "json_pointer",
                                  "pointer": "/evidence/references/" + ref["ref"] + "/data"})
            units.append(dict(id=identity+"-"+claim["id"], source=identity, kind="result",
                              summary="先前研究的作者觀察：" + claim["statement"],
                              conditions="同一批 Home Credit 探索資料；只供本次 E 比較。",
                              limitations="來源核對已通過，科學支持仍待覆核。同一資料的觀察不構成獨立重現。",
                              tags=tags, evidence=citations, relations=[], **eligible))
    used = {row["source"] for row in units}
    sources = [row for row in sources if row["id"] in used]
    if not units:
        raise ValueError("No prior observations meet the experiment scope")
    return compile_snapshot({"sources": sources, "units": units}, archive), last["seal"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("archive", "baseline", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--target", required=True)
    parser.add_argument("--basis", required=True)
    args = parser.parse_args()
    snapshot, _ = build(args.archive, args.baseline, args.target, args.basis)
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "snapshot.json").write_bytes(json_bytes(snapshot))
    ledger = Governance(args.output / "experimental-only.sqlite3", create=True)
    for unit in snapshot["units"]:
        ledger.decide(subject_type="unit", subject_id=unit["id"], version=snapshot["snapshot_id"],
                      actor="experimental staging", reason_code="scope_limited",
                      reason="Owner authorized project-owned SRP evidence for E evaluation only.",
                      outcome="limited", authorization=args.basis, audiences=["evolution"],
                      snapshot=snapshot, restriction="Private E comparison only; no Scholar or public access.")
    print(f"Prepared {len(snapshot['sources'])} prior project studies and {len(snapshot['units'])} units for the isolated experiment.")


if __name__ == "__main__":
    main()
