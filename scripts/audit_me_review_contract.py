"""Synthetic contract checks. Produces no real research review or model receipt."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from me_agent import run
from me_evidence import digest
from me_governance import Governance, suggested_disposition
from me_memory import compile_snapshot, json_bytes
from me_results import pair_summary, review_receipt
from me_rights_intake import approved_seed, identity
from me_rubric import RUBRIC, RUBRIC_VERSION, SECTIONS, validate_review


class FakeTransport:
    local_only = True
    model = "synthetic-test-double"
    runtime_id = "fixture"
    reasoning = None

    def __init__(self, responses):
        self.responses = iter(responses)
        self.inputs = []

    def complete(self, packet):
        self.inputs.append(packet)
        return {"text": json.dumps(next(self.responses)), "fixture": True}


def main():
    packet = {"case": "fixture", "seal": "a" * 64, "claims": [{"id": "C1"}],
              "evidence": {"E1": {}}, "paper": {"methods": "fixture"}}
    concise = {"text": "synthetic shape", "citations": []}
    review = {"case_seal": packet["seal"], "rubric_version": RUBRIC_VERSION,
              "scores": {d: {"score": None, "status": "not_executed", "reason": "fixture",
                             "uncertainty": "fixture", "citations": []} for d in RUBRIC},
              "claims": {"C1": {"support": "undetermined", "grade": None, "reason": "fixture",
                                "uncertainty": "fixture", "failure_attribution": "fixture", "citations": []}},
              "report": {name: concise.copy() for name in SECTIONS},
              "comparison_relations": [{"relation": "undetermined", "reason": "fixture", "citations": []}]}
    submit = {"action": "submit", "review": review}
    query = {"action": "search", "claim_id": "C1", "query": "fixture topic"}
    approved = dict(selected="selected", rights="cleared", review="approved", verification="unverified",
                    audiences=["evolution"], authorization_ref="test-only")

    with TemporaryDirectory() as folder:
        root = Path(folder)
        path = root / "snapshot.json"
        (root / "fixture.txt").write_text("synthetic", encoding="utf-8")
        source = dict(id="S", title="Fixture", file="fixture.txt", url="", **approved)
        unit = dict(id="U", source="S", kind="method", summary="test", conditions="test",
                    limitations="test", tags=["fixture topic"], private_note="must stay inaccessible",
                    evidence=[dict(file="fixture.txt", kind="line", start=1)], **approved)
        snapshot = compile_snapshot({"sources": [source], "units": [unit]}, root)
        path.write_bytes(json_bytes(snapshot))
        ledger = Governance(root / "governance.sqlite3", create=True)
        attested = {"snapshot_id": snapshot["snapshot_id"], "grants": [{
            "source": source["id"], "source_sha256": source["sha256"], "basis": "fixture test only",
            "audiences": ["evolution"], "reviewed_units": [{"id": unit["id"], "unit_sha256": identity(unit)}]
        }]}
        changed = approved_seed(snapshot, attested, "fixture operator")
        assert changed["parent_snapshot"] == snapshot["snapshot_id"]
        assert changed["units"][0]["verification"] == "unverified"
        assert compile_snapshot(changed, root)["snapshot_id"] != snapshot["snapshot_id"]
        (root / "fixture.txt").write_text("different bytes", encoding="utf-8")
        try:
            compile_snapshot(changed, root)
        except ValueError as error:
            assert "bytes changed" in str(error)
        else:
            raise AssertionError("Changed source bytes retained prior rights")
        (root / "fixture.txt").write_text("synthetic", encoding="utf-8")
        search_args = {"audience": "evolution", "consumer": "test", "case_version": packet["seal"]}
        assert ledger.search(snapshot, "fixture topic", **search_args)["hits"] == []
        decision_args = {"actor": "fixture-operator", "subject_type": "unit", "subject_id": "U",
                         "version": snapshot["snapshot_id"]}
        hold = ledger.decide(**decision_args, outcome="quarantined", reason_code="untrusted_instructions",
                             reason="Synthetic risk")
        assert ledger.search(snapshot, "fixture topic", **search_args)["hits"] == []
        permit = ledger.decide(**decision_args, outcome="limited", reason_code="scope_limited",
                               reason="private reason", restriction="fixture restriction", snapshot=snapshot,
                               audiences=["evolution"], authorization="test-only", prior=hold)
        grant = dict(scope="local_private_review", authorization_ref="fixture authorization",
                     model=FakeTransport.model, runtime_id=FakeTransport.runtime_id,
                     snapshot_id=snapshot["snapshot_id"], permitted_revision_sha256=[packet["seal"]])

        fake = FakeTransport([query, submit])
        logs = root / "with.jsonl"
        assert run(packet, mode="with_memory", snapshot_path=path, transport=fake, grant=grant,
                   output=logs, governance=ledger)
        hit = fake.inputs[1]["previous_actions"][0]["result"]["hits"][0]
        assert hit["id"] == "U" and "private_note" not in hit and "file" not in hit["evidence"][0]
        assert hit["use"]["restriction"] == "fixture restriction" and "private reason" not in str(hit)
        assert any(json.loads(line)["event"] == "memory_lookup" for line in logs.read_text(encoding="utf-8").splitlines())
        plan = {"model": fake.model, "runtime_id": fake.runtime_id, "snapshot_id": snapshot["snapshot_id"]}
        expected = {"case": packet["case"], "source_revision": packet["seal"], "input_sha256": digest(packet)}
        assert review_receipt(root / "absent.jsonl", plan, expected, "with_memory")["status"] == "not_executed"
        try:
            review_receipt(logs, plan, expected, "with_memory")
        except ValueError as error:
            assert "transport" in str(error)
        else:
            raise AssertionError("Synthetic transport accepted as formal model work")
        assert pair_summary({"with_memory": {"status": "incomplete"}})["status"] == "incomplete_pair"

        fake = FakeTransport([query, submit])
        assert run(packet, mode="without_memory", snapshot_path=path, transport=fake, grant=grant,
                   output=root / "without.jsonl")
        assert "hits" not in fake.inputs[1]["previous_actions"][0]["result"]

        assert ledger.search(snapshot, "fixture topic", **(search_args | {"audience": "scholar"}))["hits"] == []
        class RevokingTransport(FakeTransport):
            def complete(self, packet):
                result = super().complete(packet)
                if len(self.inputs) == 2:
                    ledger.decide(**decision_args, outcome="revoked", reason_code="human_withdrawal",
                                  reason="Synthetic withdrawal", prior=permit)
                return result

        fake = RevokingTransport([query, submit])
        interrupted = root / "revoked.jsonl"
        assert run(packet, mode="with_memory", snapshot_path=path, transport=fake, grant=grant,
                   output=interrupted, governance=ledger) is None
        assert json.loads(interrupted.read_text(encoding="utf-8").splitlines()[-1])["reason"] == "memory_admission_changed"
        assert not ledger.authorized(snapshot, "evolution", ["U"])
        assert not ledger.search(snapshot, "fixture topic", **search_args)["hits"]
        assert [event["outcome"] for event in ledger.history("unit", "U")] == ["revoked", "limited", "quarantined"]
        assert [event["case_version"] for event in ledger.downstream("U")] == [packet["seal"], packet["seal"]]

        fake = FakeTransport([])
        try:
            run(packet, mode="with_memory", snapshot_path=path, transport=fake,
                grant={**grant, "snapshot_id": "other"}, output=root / "denied.jsonl")
        except PermissionError:
            assert not fake.inputs and not (root / "denied.jsonl").exists()
        else:
            raise AssertionError("A mismatched snapshot reached the model")

        origin = dict(source, collection="scholar", research_case="prior-case", revision="b" * 64)
        scholar_snapshot = compile_snapshot(
            {"sources": [origin], "units": [dict(unit, id="U-from-Scholar")]},
            root, collections={"scholar": root},
        )
        scholarly = {**decision_args, "subject_id": "U-from-Scholar",
                     "version": scholar_snapshot["snapshot_id"], "snapshot": scholar_snapshot,
                     "outcome": "limited", "reason_code": "scope_limited", "reason": "fixture",
                     "restriction": "fixture", "authorization": "test-only", "audiences": ["evolution"]}
        try:
            ledger.decide(**scholarly)
        except PermissionError:
            pass
        else:
            raise AssertionError("A pending research source admitted its derived unit")
        review_source = {"subject_type": "research", "subject_id": "prior-case", "version": "b" * 64,
                         "actor": "fixture operator", "reason": "fixture"}
        research_decision = ledger.decide(**review_source, outcome="limited", reason_code="scope_limited")
        ledger.decide(**scholarly)
        assert ledger.search(scholar_snapshot, "fixture topic", **search_args)["hits"]
        ledger.decide(**review_source, outcome="quarantined", reason_code="integrity_failure",
                      prior=research_decision)
        assert not ledger.search(scholar_snapshot, "fixture topic", **search_args)["hits"]

    review["comparison_relations"] = [{"relation": "duplicate", "reason": "test",
                                       "citations": [{"type": "memory", "id": "fake", "source": "unknown"}]}]
    assert validate_review(review, packet, [])
    assert suggested_disposition(negative_result=True)["preserve_negative_result"]
    assert suggested_disposition(evidence_missing=True)["suggestion"] == "revision_required"
    risk = suggested_disposition(confirmed=["integrity_failure"], concerns=["suspected_fabrication"])
    assert risk["confirmed"] == ["integrity_failure"] and risk["pending_investigation"] == ["suspected_fabrication"]
    review["claims"]["C1"].update(support=["unexpected"], citations=None)
    assert validate_review(review, packet, [])
    print("Synthetic E contract checks passed; no model was executed.")


if __name__ == "__main__":
    main()
