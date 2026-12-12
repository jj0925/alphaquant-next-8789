"""Regress the five frozen deliveries in a separate store with a read-only Kaggle stub."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from evaluate_external_research import deterministic
from evaluation_supplements import save
from m_demonstrations import Demonstrations
from m_solution_catalog import SolutionCatalog
from replay_delivery_supplements import AUX, NESTED
from research_verification import digest_file, preflight, resource_registry
from research_verification_services import Services, checked_submission, kaggle_history, kaggle_score
from scholar_external import canonical
from scholar_formal import FormalScholar
from scholar_guidance import material
from h_progress import official_marks, visible_records

PAPERS = {"b8d4deb35be3497cbb4c90cb92e8e3f2", "b46cc1602f504b07a71d3191f686f417",
          "27b3ddcc9254466b84128a696b28712a", NESTED, AUX}


def fake_listing(_, arguments):
    assert arguments == ["submissions", "home-credit-default-risk", "-v", "--page-size", "200"], arguments
    return SimpleNamespace(returncode=0, stdout=(
        "ref,fileName,date,description,status,publicScore,privateScore\n"
        "59425344,candidate.csv,2026-12-06,AlphaQuant-"
        "48192ea44f3e61bdaab161a73f2f79d5feab029489c15097a9066b100b181e20,"
        "SubmissionStatus.COMPLETE,0.80507,0.80191\n"
    ))


def exercise(data, run, scratch):
    dbpath = (data / "exchange.sqlite3").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(dbpath, uri=True)) as src, closing(sqlite3.connect(scratch / "exchange.sqlite3")) as dest:
        src.backup(dest)
    (scratch / "research-environment.json").write_bytes((data / "research-environment.json").read_bytes())
    before = ledger(scratch)
    (scratch / "verification-inputs.json").write_bytes((data / "verification-inputs.json").read_bytes())
    solutions = SolutionCatalog()
    store = FormalScholar(scratch, solutions, Demonstrations(solutions))
    store.blobs = data / "blobs"
    registry = resource_registry(scratch)
    policy = {**registry.get("kaggle", {}), "allow_submit": False, "ledger": str(scratch / "unused-kaggle-ledger")}
    registry = {**registry, "kaggle": policy, "resources": {}}
    original_new, original_history = Services.kaggle, Services.kaggle_history
    Services.kaggle = staticmethod(lambda *a: kaggle_score(*a, command=fake_listing))
    Services.kaggle_history = staticmethod(lambda *a: kaggle_history(*a, command=fake_listing))
    guide = material("verification-guide")
    scenarios = set(guide["delivery_examples"])
    assert scenarios == {"paired_auc","kaggle","kaggle_history"}
    for row in guide["delivery_examples"].values():
        packet = row["validate_and_submit_body"]["srp"]
        matches = packet["artifacts"][0]
        assert matches["sha256"] == sha256(row["csv_excerpt"].encode()).hexdigest()
        preflight(packet, [matches["sha256"]], {}, store.blobs)

    verified = {}
    for identity in sorted(PAPERS):
        with store.connect() as db:
            row = db.execute("SELECT * FROM submissions WHERE id=?", (identity,)).fetchone()
            db.execute("UPDATE grants SET revoked=0,expires=4070908800 WHERE id=?", (row["task"],))
            grant = db.execute("SELECT * FROM grants WHERE id=?", (row["task"],)).fetchone()
        paper = json.loads(row["body"])
        draft = store.validate_draft(grant, {"idempotency_key": "audit-v2-" + identity, "srp": paper})
        assert draft["valid"] and draft["ready_to_submit"], draft
        check = draft["verification_preflight"]
        assert check["advisory"]
        verified[identity] = deterministic(paper, store.blobs, registry=registry, revision=identity, attempt=scratch)
        assert sum(c["status"] == "confirmed" for c in verified[identity] if c["kind"] == "integrity") == len(paper["artifacts"])
        if identity == NESTED:
            advice = next(item for item in check["checks"] if item.get("kind") == "kaggle")
            assert not advice["ready_for_independent_check"] and "TARGET" in str(advice["notes"]) and "4 筆" in str(advice["notes"])
            official = next(item for item in verified[identity] if item["kind"] == "kaggle")
            assert official["status"] == "insufficient" and "4 筆" in official["reason"]
        if identity.startswith(("b8d4", "b46c", "27b3")):
            assert any("保存逐筆" in note for item in check["checks"] for note in item["notes"])
    Services.kaggle, Services.kaggle_history = staticmethod(original_new), staticmethod(original_history)

    for base in run["checks"]:
        with store.connect() as db:
            row = db.execute("SELECT digest FROM submissions WHERE id=?", (base,)).fetchone()
        checks = run["checks"][base]
        assert all(check["status"] == "confirmed" for check in checks)
        assert save(scratch, base, row["digest"], checks) == save(scratch, base, row["digest"], checks)
    assert before == ledger(scratch)
    admin = SimpleNamespace(role="admin", username="operator-fixture")
    reader = SimpleNamespace(role="reader", username="reader-fixture")
    rec = store.read_record(reader, AUX)
    assert len(rec["supplemental_checks"]) == 2 and len(store.read_record(admin, NESTED)["supplemental_checks"]) == 2
    assert not any(c["id"].startswith("supplement:") for c in rec["evaluation"]["checks"])
    assert not (scratch / "unused-kaggle-ledger").exists()
    for account in (admin, reader):
        records = visible_records(store, account)
        official = official_marks(store, records, resource_registry(scratch))["home-credit-default-risk"]
        assert any(point["id"] == "59425344" and point["private"] == .80191 for point in official)
        assert any(point["id"] == "59385889" and point["private"] == .80141 for point in official)
    print("Five frozen papers: submission, advisory preflight, E integrity, A6 rejection, "
          "three AUC receipts and historical Kaggle in H. Original submission ledger unchanged.")


def ledger(path):
    with closing(sqlite3.connect(path / "exchange.sqlite3")) as db:
        return db.execute("SELECT id,body,digest,evaluation,decision,state FROM submissions ORDER BY id").fetchall()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--exchange", required=True, type=Path)
    cli.add_argument("--replay", required=True, type=Path)
    args = cli.parse_args()
    with TemporaryDirectory(prefix="aq-delivery-audit-") as directory:
        exercise(args.exchange, json.loads(args.replay.read_bytes()), Path(directory))


if __name__ == "__main__":
    main()
