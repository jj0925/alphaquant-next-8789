"""Local human dispositions and Memory access records in a separate SQLite ledger."""

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import json
import re
import sqlite3

from h_visibility import LEDGER_NAME, ResearchVisibility
from me_memory import AUDIENCES, _visible, retrieve


DISPOSITIONS = {"awaiting_review", "approved", "limited", "revision_required", "quarantined", "archived", "revoked", "rejected"}
REJECTION_LAYERS = {
    "credibility_defect": "layer1",
    "scientific_argument_insufficient": "layer2",
    "research_quality_insufficient": "research_quality",
    "knowledge_value_insufficient": "layer3",
}
KNOWLEDGE_REJECTION_BASES = {
    "missing_traceable_contribution", "unsupported_scope", "uninterpretable_evidence",
}
REASONS = {
    "integrity_failure", "material_evidence_conflict", "suspected_fabrication",
    "protocol_or_leakage", "rights", "untrusted_instructions", "unresolved_material_risk",
    "insufficient_evidence", "new_condition", "scope_limited", "reviewed", "human_withdrawal",
    *REJECTION_LAYERS,
}
VISIBLE = {"approved", "limited"}
RISK = {"integrity_failure", "material_evidence_conflict", "suspected_fabrication",
        "protocol_or_leakage", "rights", "untrusted_instructions", "unresolved_material_risk"}
RETURN_TABLE = """CREATE TABLE IF NOT EXISTS rejection_notice (
    decision_seq INTEGER PRIMARY KEY REFERENCES decision(seq),
    payload TEXT NOT NULL
)"""
SCHEMA = """
CREATE TABLE IF NOT EXISTS decision (
    seq INTEGER PRIMARY KEY, subject_type TEXT NOT NULL, subject_id TEXT NOT NULL,
    version TEXT NOT NULL, outcome TEXT NOT NULL, actor TEXT NOT NULL, created TEXT NOT NULL,
    assessment TEXT, authorization TEXT, reason_code TEXT NOT NULL, reason TEXT NOT NULL, restriction TEXT,
    audiences TEXT NOT NULL, supersedes INTEGER UNIQUE REFERENCES decision(seq)
);
CREATE INDEX IF NOT EXISTS decision_history ON decision(subject_type, subject_id, seq DESC);
CREATE TABLE IF NOT EXISTS retrieval (
    seq INTEGER PRIMARY KEY, snapshot TEXT NOT NULL, audience TEXT NOT NULL, query TEXT NOT NULL,
    limit_rows INTEGER NOT NULL, case_version TEXT NOT NULL, consumer TEXT NOT NULL, claim TEXT,
    created TEXT NOT NULL, hits TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS retrieval_unit (
    retrieval INTEGER REFERENCES retrieval(seq), unit TEXT NOT NULL, PRIMARY KEY (unit, retrieval)
);
"""


def utc():
    return datetime.now(timezone.utc).isoformat()


def require_text(label, value, limit=1000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"Invalid {label}")


def is_sha(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def suggested_disposition(*, confirmed=(), concerns=(), evidence_missing=False, negative_result=False):
    flags = (set(confirmed) | set(concerns)) & RISK
    if flags:
        return {"suggestion": "quarantined", "confirmed": sorted(set(confirmed) & flags),
                "pending_investigation": sorted(set(concerns) & flags)}
    if evidence_missing:
        return {"suggestion": "revision_required", "confirmed": [], "pending_investigation": []}
    return {"suggestion": "awaiting_review", "preserve_negative_result": bool(negative_result),
            "confirmed": [], "pending_investigation": []}


class Governance:
    def __init__(self, path, *, create=False, visibility=None):
        self.path = path
        self.visibility = visibility or ResearchVisibility(Path(path).with_name(LEDGER_NAME))
        if create:
            with self._transaction(create=True) as db:
                db.executescript(SCHEMA)
        elif not path.is_file():
            raise FileNotFoundError(path)

    @contextmanager
    def _transaction(self, *, create=False):
        dsn = str(self.path) if create else self.path.resolve(strict=True).as_uri() + "?mode=rw"
        db = sqlite3.connect(dsn, uri=not create, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _latest(db, subject_type, subject_id):
        return db.execute(
            "SELECT * FROM decision WHERE subject_type=? AND subject_id=? ORDER BY seq DESC LIMIT 1",
            (subject_type, subject_id),
        ).fetchone()

    def decide(self, *, subject_type, subject_id, version, outcome, actor, reason_code, reason,
               assessment=None, authorization=None, audiences=(), snapshot=None, prior=None, restriction=None,
               rejection_notice=None):
        if subject_type not in {"research", "unit"} or outcome not in DISPOSITIONS or reason_code not in REASONS:
            raise ValueError("Invalid review decision")
        if not is_sha(version) or (assessment is not None and not is_sha(assessment)):
            raise ValueError("Versions must be immutable SHA-256 identifiers")
        require_text("reviewer", actor, 120)
        require_text("review reason", reason)
        require_text("review target", subject_id, 120)
        if not isinstance(audiences, (tuple, list)) or any(not isinstance(a, str) or a not in AUDIENCES for a in audiences):
            raise ValueError("Invalid research audiences")
        audiences = sorted(set(audiences))
        if outcome == "quarantined" and reason_code not in RISK:
            raise ValueError("Quarantine requires a material risk")
        if outcome == "rejected":
            if subject_type != "research" or not isinstance(rejection_notice, dict) or reason_code not in REJECTION_LAYERS:
                raise ValueError("Research rejection needs a structured notice and a material reason")
            cause = rejection_notice.get("failure")
            if not isinstance(cause, dict) or cause.get("layer") != REJECTION_LAYERS[reason_code] or (
                cause.get("category"), cause.get("reason")
            ) != (reason_code, reason):
                raise ValueError("Rejection cause differs from the decision")
            if rejection_notice.get("revision_sha256") != version or rejection_notice.get("assessment_sha256") != assessment:
                raise ValueError("Rejection notice refers to a different version")
            if reason_code == "knowledge_value_insufficient" and cause.get("knowledge_basis") not in KNOWLEDGE_REJECTION_BASES:
                raise ValueError("Layer 3 rejection needs a reason independent of novelty")
        elif rejection_notice is not None:
            raise ValueError("A rejection notice must accompany a rejection decision")
        source = None
        if subject_type == "unit" and outcome in VISIBLE:
            require_text("authorization reference", authorization, 300)
            if not audiences or snapshot is None or snapshot["snapshot_id"] != version:
                raise ValueError("Memory access requires a matching snapshot and approved audiences")
            unit = next((u for u in snapshot["units"] if u["id"] == subject_id), None)
            source = next((s for s in snapshot["sources"] if unit and s["id"] == unit["source"]), None)
            if not unit or not source or not all(_visible(unit, a) and _visible(source, a) for a in audiences):
                raise PermissionError("Source and unit rights and selection must already permit the audience")
            if outcome == "approved" and unit["verification"] != "supported":
                raise ValueError("Only units with scoped scientific support may receive unrestricted approval")
            if outcome == "limited":
                require_text("restriction communicated to the consumer", restriction, 300)
        elif audiences:
            raise ValueError("Only a published Memory unit may grant search audiences")
        if restriction is not None and (subject_type != "unit" or outcome != "limited"):
            raise ValueError("Consumer restrictions apply to limited Memory units")

        with self._transaction() as db:
            if source and not self._source_available(db, source):
                raise PermissionError("The source research is not available for governed Memory use")
            previous = self._latest(db, subject_type, subject_id)
            if (previous["seq"] if previous else None) != prior:
                raise RuntimeError("Decision changed while the review was open")
            if outcome == "revoked" and (not previous or previous["outcome"] not in VISIBLE):
                raise ValueError("Only an effective approval or limited use can be revoked")
            cursor = db.execute(
                """INSERT INTO decision (subject_type,subject_id,version,outcome,actor,created,assessment,
                   authorization,reason_code,reason,restriction,audiences,supersedes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (subject_type, subject_id, version, outcome, actor, utc(), assessment, authorization,
                 reason_code, reason, restriction, json.dumps(audiences), prior),
            )
            if rejection_notice is not None:
                db.execute(RETURN_TABLE)
                db.execute("INSERT INTO rejection_notice VALUES (?,?)",
                           (cursor.lastrowid, json.dumps(rejection_notice, ensure_ascii=False, allow_nan=False)))
            return cursor.lastrowid

    def history(self, subject_type, subject_id):
        with self._transaction() as db:
            rows = db.execute("SELECT * FROM decision WHERE subject_type=? AND subject_id=? ORDER BY seq DESC",
                              (subject_type, subject_id))
            return [{**row, "audiences": json.loads(row["audiences"])} for row in rows]

    def rejection(self, decision_id):
        with self._transaction() as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='rejection_notice' AND type='table'").fetchone():
                return None
            row = db.execute("SELECT payload FROM rejection_notice WHERE decision_seq=?", (decision_id,)).fetchone()
            return json.loads(row["payload"]) if row else None

    @staticmethod
    def _source_available(db, source):
        if source.get("collection") == "scholar":
            research = Governance._latest(db, "research", source.get("research_case"))
            return bool(research and research["version"] == source.get("revision") and research["outcome"] in VISIBLE)
        return True

    @staticmethod
    def _admitted(db, snapshot_id, audience, unit_id, source):
        if not Governance._source_available(db, source):
            return None
        decision = Governance._latest(db, "unit", unit_id)
        if (decision and decision["version"] == snapshot_id and decision["outcome"] in VISIBLE
                and audience in json.loads(decision["audiences"])):
            return {"disposition": decision["outcome"], "decision": decision["seq"],
                    "restriction": decision["restriction"]}
        return None

    def authorized(self, bundle, audience, units):
        sources = self._unit_sources(bundle)
        source_filter = self.visibility.source_filter() if self.visibility.path.is_file() else None
        with self._transaction() as db:
            return all(unit in sources and (not source_filter or source_filter(sources[unit]))
                       and self._admitted(db, bundle["snapshot_id"], audience, unit, sources[unit])
                       for unit in units)

    @staticmethod
    def _unit_sources(bundle):
        sources = {source["id"]: source for source in bundle["sources"]}
        return {unit["id"]: sources[unit["source"]] for unit in bundle["units"]}

    def search(self, bundle, query, *, audience, consumer, case_version, claim=None, limit=6, facets=None,
               eligible_unit_ids=None):
        if audience not in AUDIENCES:
            raise PermissionError("This entry is for governed research retrieval")
        require_text("retrieval consumer", consumer, 120)
        if not is_sha(case_version):
            raise ValueError("Retrieval needs a traceable research revision")
        if claim is not None:
            require_text("claim ID", claim, 100)
        snapshot = bundle["snapshot_id"]
        sources = self._unit_sources(bundle)
        source_filter = self.visibility.source_filter() if self.visibility.path.is_file() else None
        with self._transaction() as db:
            def admission(unit_id):
                if eligible_unit_ids is not None and unit_id not in eligible_unit_ids:
                    return None
                return self._admitted(db, snapshot, audience, unit_id, sources[unit_id])

            result = retrieve(bundle, query, audience=audience, limit=limit, admission=admission,
                              facets=facets, source_filter=source_filter)
            hit_ids = [hit["id"] for hit in result["hits"]]
            cursor = db.execute(
                """INSERT INTO retrieval (snapshot,audience,query,limit_rows,case_version,consumer,claim,created,hits)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (snapshot, audience, json.dumps({"query": query, "facets": result["facets"]}, ensure_ascii=False),
                 limit, case_version, consumer, claim, utc(), json.dumps(hit_ids)),
            )
            lookup = cursor.lastrowid
            db.executemany("INSERT INTO retrieval_unit VALUES (?,?)", ((lookup, uid) for uid in hit_ids))
            return {**result, "lookup_id": lookup}

    def downstream(self, unit_id):
        with self._transaction() as db:
            rows = db.execute(
                """SELECT r.seq AS lookup_id,r.snapshot,r.case_version,r.consumer,r.claim,r.created
                   FROM retrieval r JOIN retrieval_unit u ON r.seq=u.retrieval
                   WHERE u.unit=? ORDER BY r.seq""", (unit_id,)
            )
            return [dict(row) for row in rows]
