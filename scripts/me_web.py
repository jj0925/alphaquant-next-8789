"""Private human-review projections for the shared Scholar service."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3

from me_baseline import read_json
from me_cross_case import cross_case_evidence
from me_evidence import readonly
from me_governance import Governance, KNOWLEDGE_REJECTION_BASES, REJECTION_LAYERS, require_text, suggested_disposition
from me_memory import load_snapshot, retrieve
from me_results import collect
from me_rubric import catalog


def copy_review_databases(archive, scratch):
    """Use the original only through read-only SQLite backup handles."""
    for name in ("workspace.sqlite3", "workspace.sqlite3.r2.sqlite3"):
        with closing(readonly(archive / name)) as origin, closing(sqlite3.connect(scratch / name)) as copy:
            origin.backup(copy)
    return scratch / "workspace.sqlite3"


class WebReview:
    def __init__(self, baseline, snapshot, ledger, experiment=None, archive=None, reference_experiment=None, visibility=None):
        base = read_json(baseline)
        self.baseline = base
        self.experiment = experiment
        self.reference_experiment = reference_experiment
        self.cases = {item["case"]: item for item in base["cases"]}
        self.snapshot = load_snapshot(snapshot)
        self.ledger = Governance(ledger, visibility=visibility)
        self.units = {item["id"]: item for item in self.snapshot["units"]}
        self.cross_case = cross_case_evidence(archive, base) if archive else None

    def memory(self, query, facets=None):
        visibility = self.ledger.visibility
        source_filter = visibility.source_filter() if visibility.path.is_file() else None
        sources = [{k: source[k] for k in ("id", "title", "author", "url", "type",
                                          "rights", "review", "verification", "sha256")}
                   for source in self.snapshot["sources"] if not source_filter or source_filter(source)]
        source_ids = {source["id"] for source in sources}
        visible_units = [unit for unit in self.units.values() if unit["source"] in source_ids]
        if query or facets:
            reply = retrieve(self.snapshot, query, audience="local_review", limit=20, facets=facets,
                             source_filter=source_filter)
            records = reply["hits"]
            display_hits = reply["total_hits"]
        else:
            records = visible_units
            display_hits = len(records)
        visible_ids = {unit["id"] for unit in visible_units}
        result = []
        for hit in records:
            unit = self.units[hit["id"]]
            history = self.ledger.history("unit", unit["id"])
            visible = {k: unit[k] for k in ("id", "source", "kind", "summary", "conditions",
                                            "limitations", "tags", "verification", "relations")}
            visible["relations"] = [relation for relation in unit["relations"] if relation["unit"] in visible_ids]
            visible["evidence"] = [
                {"file": Path(ref["file"]).name,
                 **{key: ref[key] for key in ("sha256", "kind", "start", "end", "pointer") if key in ref}}
                for ref in unit["evidence"]
            ]
            visible["matched_terms"] = hit.get("reasons", [])
            visible["facets"] = unit.get("facets", {})
            visible["disposition"] = history[0]["outcome"] if history else "awaiting_review"
            result.append(visible)
        return {"sources": sources, "units": result, "total_hits": display_hits,
                "snapshot_id": self.snapshot["snapshot_id"], "mode": "human_local_review",
                "filters": {field: sorted({value for unit in visible_units
                                           for value in unit.get("facets", {}).get(field, [])})
                            for field in ("table", "grain")}}

    def evolution(self, studies):
        cases = []
        reviews = self.reviews()
        reference_reviews = self.reviews(self.reference_experiment) if self.reference_experiment else {}
        for study in studies:
            case = self.cases.get(study["case"])
            if not case:
                continue
            public = self.case(study["case"], reviews, reference_reviews)
            cases.append({**public, "title": study["research"]["title"] if study["research"] else study["label"]})
        return {"cases": cases, "rubric": catalog(), "cross_case": self.cross_case}

    def reviews(self, experiment=None):
        path = experiment or self.experiment
        return collect(path, self.baseline)["results"] if path else {}

    def case(self, name, reviews=None, reference_reviews=None):
        case = self.cases.get(name)
        if not case:
            return None
        history = self.ledger.history("research", name)
        if history and history[0]["version"] != case["seal"]:
            current = None
        else:
            current = history[0] if history else None
        suggested = suggested_disposition(
            confirmed=["integrity_failure"] if case["layer1"]["integrity_defects"] else [],
            evidence_missing=any(c["kind"] != "hypothesis" and c["layer1"]["integrity"] == "insufficient_evidence"
                                 for c in case["claims"]),
        )
        experiment = (self.reviews() if reviews is None else reviews).get(name, {})
        if reference_reviews is None:
            reference_reviews = self.reviews(self.reference_experiment) if self.reference_experiment else {}
        reference = reference_reviews.get(name)
        arms = experiment.get("arms", {})
        completed = next((arms[key] for key in ("with_memory", "without_memory")
                          if arms.get(key, {}).get("status") == "awaiting_human_validation"), None)
        progress = next((entry for entry in arms.values() if entry["status"] == "incomplete"), None)
        rejections = [{"decision_id": event["seq"], "created": event["created"],
                       "notice": self.ledger.rejection(event["seq"])}
                      for event in history if event["outcome"] == "rejected"]
        rejection = next((entry["notice"] for entry in rejections
                          if current and entry["decision_id"] == current["seq"]), None)
        return {"case": name, "version": case["version"], "seal": case["seal"],
                "research_id": case["source"]["research_id"], "srp_revision": case["source"]["revision"],
                "layer1": case["layer1"], "claims": case["claims"], "artifacts": case["artifacts"],
                "model_review": completed or progress or case["model_review"],
                "comparison": experiment.get("comparison"),
                "reference_evaluation": reference,
                "layer3": {"status": completed["status"]} if completed else case["layer3"],
                "disposition": current["outcome"] if current else "awaiting_review",
                "decision_id": history[0]["seq"] if history else None,
                "decisions": history, "suggestion": suggested, "rejection_notice": rejection,
                "rejection_history": rejections}

    def decide(self, request, actor):
        fields = {"case", "seal", "outcome", "reason_code", "reason", "prior", "evidence_ids",
                  "revision_advice", "knowledge_basis"}
        if not isinstance(request, dict) or set(request) - fields:
            raise ValueError("Invalid decision fields")
        case = self.case(request.get("case"))
        if not case or case["seal"] != request.get("seal"):
            raise ValueError("Unknown or outdated study")
        if request.get("outcome") in {"approved", "limited"} and case["layer1"]["integrity_defects"]:
            raise PermissionError("Failed evidence integrity requires resolution before approval")
        if request.get("outcome") == "approved" and not case["model_review"].get("sha256"):
            raise PermissionError("Formal review evidence is required before full approval")
        notice = self.rejection_notice(case, request) if request.get("outcome") == "rejected" else None
        decision = self.ledger.decide(subject_type="research", subject_id=case["case"], version=case["seal"],
                                      outcome=request.get("outcome"), actor=actor, reason_code=request.get("reason_code"),
                                      reason=request.get("reason"), prior=request.get("prior"),
                                      assessment=case["model_review"].get("sha256"), rejection_notice=notice)
        return {"decision_id": decision, "review": self.case(case["case"])}

    @staticmethod
    def rejection_notice(case, request):
        category, reason = request.get("reason_code"), request.get("reason")
        if category not in REJECTION_LAYERS:
            raise ValueError("Select a material rejection category")
        knowledge_basis = request.get("knowledge_basis")
        if category == "knowledge_value_insufficient" and knowledge_basis not in KNOWLEDGE_REJECTION_BASES:
            raise ValueError("Layer 3 rejection needs a reason independent of novelty")
        require_text("rejection reason", reason)
        advice = request.get("revision_advice")
        require_text("revision advice", advice)
        review = case["model_review"].get("model_review")
        if not review and not (category == "credibility_defect" and case["layer1"]["integrity_defects"]):
            raise PermissionError("Rejection needs either a completed E review or an actual Layer 1 failure")
        anchors = {claim["id"] for claim in case["claims"]}
        anchors.update(link["evidence"] for claim in case["claims"] for link in claim["author_evidence_links"])
        anchors.update(ref["ref"] for claim in case["claims"] for ref in claim["layer1"]["references"])
        anchors.update(item["id"] for item in case["artifacts"])
        refs = request.get("evidence_ids")
        if not isinstance(refs, list) or not refs or any(not isinstance(ref, str) or ref not in anchors for ref in refs):
            raise ValueError("Cite at least one existing research evidence location")
        return {
            "format": "me.rejection_notice.v1", "research_id": case["research_id"], "case": case["case"],
            "srp_version": case["version"], "srp_revision": case["srp_revision"], "revision_sha256": case["seal"],
            "assessment_sha256": case["model_review"].get("sha256"),
            "failure": {"layer": REJECTION_LAYERS[category], "category": category, "reason": reason,
                        "knowledge_basis": knowledge_basis if category == "knowledge_value_insufficient" else None},
            "evidence_ids": list(dict.fromkeys(refs)), "revision_advice": advice,
            "evaluation": {"layer1": case["layer1"], "layer2": review["claims"] if review else None,
                           "layer3": review["comparison_relations"] if review else None,
                           "scores": review["scores"] if review else None, "review_report": review["report"] if review else None,
                           "model": case["model_review"].get("model"), "status": case["model_review"]["status"]},
        }
