"""Verify rejection and preservation in an isolated ledger against a completed E receipt."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from me_governance import Governance
from me_web import WebReview


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("baseline", "snapshot", "experiment"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="alphaquant-e-return-test-") as scratch:
        ledger = Path(scratch) / "test.sqlite3"
        Governance(ledger, create=True)
        ui = WebReview(args.baseline, args.snapshot, ledger, experiment=args.experiment)
        original = ui.case("01-objective")
        assert original["model_review"]["sha256"]
        assert original["disposition"] == "awaiting_review"
        args = {"case": original["case"], "seal": original["seal"], "prior": None,
                "outcome": "rejected", "reason": "Synthetic operator disposition test",
                "revision_advice": "Synthetic instruction to add a traceable comparison",
                "evidence_ids": [original["claims"][0]["id"]]}
        try:
            ui.decide(dict(args, reason_code="knowledge_value_insufficient"), "test operator")
        except ValueError:
            assert ui.case(original["case"])["disposition"] == "awaiting_review"
        else:
            raise AssertionError("Layer 3 rejection without an independent basis was accepted")
        updated = ui.decide(dict(args, reason_code="scientific_argument_insufficient"), "test operator")
        study = updated["review"]
        notice = study["rejection_notice"]
        assert study["disposition"] == "rejected"
        assert (notice["revision_sha256"], notice["assessment_sha256"]) == (
            original["seal"], original["model_review"]["sha256"]
        )
        assert notice["evaluation"]["scores"] == original["model_review"]["model_review"]["scores"]
        assert notice["evaluation"]["review_report"] == original["model_review"]["model_review"]["report"]
        assert ui.ledger.rejection(updated["decision_id"]) == notice
        ui.decide({"case": original["case"], "seal": original["seal"], "prior": updated["decision_id"],
                   "outcome": "awaiting_review", "reason": "Synthetic restoration", "reason_code": "reviewed"},
                  "test operator")
        assert ui.case(original["case"])["rejection_notice"] is None
        assert ui.case(original["case"])["rejection_history"][0]["notice"] == notice
        assert ui.ledger.rejection(updated["decision_id"]) == notice
    print("Rejection receipt, novelty guard and superseded history verified in an isolated ledger.")


if __name__ == "__main__":
    main()
