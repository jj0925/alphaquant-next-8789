"""Versioned re-examination of a sealed SRP without changing its governance state."""
import json
from uuid import uuid4

from scholar_external import canonical, fields, list_of, short, utc


def initialize(db, recover):
    db.execute("""CREATE TABLE IF NOT EXISTS e_reconsiderations (
        id TEXT PRIMARY KEY, revision TEXT NOT NULL REFERENCES submissions(id),
        digest TEXT NOT NULL, request TEXT NOT NULL, prior TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('running','completed','failed')),
        finished TEXT, result TEXT)""")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS e_reconsiderations_active
                  ON e_reconsiderations(revision) WHERE state='running'""")
    if recover:
        db.execute("""UPDATE e_reconsiderations SET state='failed', finished=?, result=?
                      WHERE state='running'""", (utc(), canonical({"summary":"服務中斷。上一版正式評估仍然有效。"})))


def begin(store, account, revision, request):
    if account.role != "admin":
        raise PermissionError("需要人類評審權限。")
    fields(request, ("reason", "scope", "targets", "guidance"))
    scope = request["scope"]
    targets = list_of(request["targets"], 64, empty=True)
    if (scope not in ("targeted", "full") or (scope == "targeted") != bool(targets)
            or any(not isinstance(item, str) for item in targets) or len(set(targets)) != len(targets)):
        raise ValueError("局部重審需至少選擇一項主張或核驗；完整重審請清除項目。")
    guidance = request["guidance"]
    if not isinstance(guidance, str) or len(guidance) > 2400:
        raise ValueError("額外指引最多 2,400 字。")
    request = {"reason":short(request["reason"], 2000), "scope":scope,
               "targets":targets, "guidance":guidance.strip(), "actor":account.username, "at":utc()}
    review_id = uuid4().hex
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM submissions WHERE id=?", (revision,)).fetchone()
        if not row or row["state"] not in {"ready", "needs_material", "admitted", "rejected"}:
            raise RuntimeError("此版本目前不適用重審。請確認是否已有更新版本。")
        paper = json.loads(row["body"])
        prior = json.loads(row["evaluation"]) if row["evaluation"] else {}
        if not prior.get("layers"):
            raise RuntimeError("需先完成正式獨立評估。")
        from evaluation_supplements import load
        supplemental = load(store.directory, revision, row["digest"], paper)
        valid = {item["id"] for item in paper["claims"]} | {
            item["id"] for item in [*prior.get("checks", []), *supplemental]
        }
        if not set(targets) <= valid:
            raise ValueError("重審項目需指向此版本的主張或核驗。")
        if db.execute("SELECT 1 FROM e_reconsiderations WHERE revision=? AND state='running'", (revision,)).fetchone():
            raise RuntimeError("這份研究已有重審進行中。")
        db.execute("INSERT INTO e_reconsiderations VALUES (?,?,?,?,?,'running',NULL,NULL)",
                   (review_id, revision, row["digest"], canonical(request), canonical(prior)))
        store.event(db, row["task"], "reconsideration_started", {"revision":revision, "review_id":review_id, **request})
    return paper, {"id":review_id, "request":request, "previous":prior, "paper_sha256":row["digest"]}


def finish(store, revision, review_id, result, *, failed=False):
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""SELECT s.task,s.state,s.digest,r.digest AS pinned,r.state AS review_state
                            FROM submissions s JOIN e_reconsiderations r ON s.id=r.revision
                            WHERE s.id=? AND r.id=?""", (revision, review_id)).fetchone()
        if not row or row["review_state"] != "running":
            raise RuntimeError("此重審工作已結束。")
        if row["digest"] != row["pinned"] or row["state"] == "superseded":
            failed = True
            result = {**result, "summary":"研究版本已更新，這次重審已存檔，未取代先前正式評估。"}
        state = "failed" if failed else "completed"
        db.execute("UPDATE e_reconsiderations SET state=?,finished=?,result=? WHERE id=?",
                   (state, utc(), canonical(result), review_id))
        if not failed:
            db.execute("UPDATE submissions SET evaluation=? WHERE id=?", (canonical(result), revision))
        store.event(db, row["task"], "reconsideration_finished",
                   {"revision":revision, "review_id":review_id, "review_state":state})


def history(db, revision):
    return [{"id":row["id"], "request":json.loads(row["request"]), "state":row["state"],
             "finished":row["finished"], "previous":json.loads(row["prior"]),
             "result":json.loads(row["result"]) if row["result"] else None}
            for row in db.execute("SELECT * FROM e_reconsiderations WHERE revision=? ORDER BY rowid DESC", (revision,))]


def affected_targets(request, checks):
    """Include machine receipts linked to chosen claims, and claims linked to chosen receipts."""
    targets = set(request["targets"])
    selected = set(targets)
    for item in checks:
        related = {item.get("claim"), *item.get("claims", [])} - {None}
        if item["id"] in targets:
            selected.update(related)
        if targets & related:
            selected.add(item["id"])
    return selected


def preserve_unrelated(layers, previous, selected):
    old = {item["id"]:item for layer in previous["layers"] for item in layer["dimensions"]}
    for layer in layers:
        rows = layer["dimensions"]
        for i, item in enumerate(rows):
            prior = old[item["id"]]
            # A scoped review can use new evidence to fill an unassessed dimension.
            # Already-scored unrelated dimensions keep their original reasoning.
            scope_evidence = prior["evidence"] if prior["score"] is not None or prior["evidence"] else item["evidence"]
            if not selected.intersection(scope_evidence):
                rows[i] = prior
        scores = [item["score"] for item in rows if item["score"] is not None]
        layer.update(scored=len(scores), score=round(sum(scores) / len(scores), 2) if scores else None)
