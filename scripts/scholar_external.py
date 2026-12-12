"""Local research exchange for independently executed Scholar work."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import tempfile
from threading import Lock
from time import time
from uuid import uuid4

GIB = 2 ** 30
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
DIGEST = re.compile(r"[0-9a-f]{64}")
IDENTIFIER = re.compile(r"[A-Za-z0-9._-]{1,80}")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}")
ARM = ("abstract", "background", "hypothesis_value", "methods", "results",
       "discussion_limits", "conclusion", "references")
ARTIFACT_KINDS = ("data", "code", "model", "predictions", "analysis", "experiment", "figure", "document")
QUEUE = ("queued", "reviewing", "interrupted", "needs_material", "ready")
FORMAT = "srp.external.v1"


def format_contract():
    return json.loads((Path(__file__).parents[1] / "config/scholar/external-v1/exchange.json").read_bytes())


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def utc():
    return datetime.now(timezone.utc).isoformat()


def token_hash(token):
    return sha256(token.encode("ascii")).hexdigest()


def fields(value, required, optional=()):
    if not isinstance(value, dict) or not set(required) <= value.keys() or value.keys() - set(required) - set(optional):
        raise ValueError("請核對必要欄位與交換契約。")


def short(value, maximum=4000):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError("文字欄位為空或超過允許長度。")
    return value.strip()


def list_of(value, maximum=48, *, empty=False):
    if not isinstance(value, list) or len(value) > maximum or not (empty or value):
        raise ValueError("請確認清單數量與必要項目。")
    return value


class ExternalScholar:
    def __init__(self, directory, solutions, demos, *, single=2 * GIB, per_research=5 * GIB, reserve=2 * GIB, recover=False):
        self.directory = Path(directory).resolve()
        self.blobs = self.directory / "blobs"
        self.blobs.mkdir(parents=True, exist_ok=True)
        self.db_path = self.directory / "exchange.sqlite3"
        self.solutions = solutions
        self.demos = demos
        self.single, self.per_research, self.reserve = single, per_research, reserve
        if not 0 < single <= per_research or reserve < 0:
            raise ValueError("Invalid artifact limits.")
        self.lock = Lock()
        self.reserved = {}
        for candidate in self.blobs.glob("upload-*.part"):
            if candidate.is_file() and time() - candidate.stat().st_mtime > 24 * 3600:
                candidate.unlink()
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS grants (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, token TEXT UNIQUE NOT NULL,
                    expires INTEGER NOT NULL, revoked INTEGER NOT NULL DEFAULT 0, refs TEXT NOT NULL,
                    local_resources INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS uploads (
                    task TEXT NOT NULL REFERENCES grants(id), digest TEXT NOT NULL, size INTEGER NOT NULL,
                    PRIMARY KEY(task,digest)
                );
                CREATE TABLE IF NOT EXISTS submissions (
                    id TEXT PRIMARY KEY, task TEXT NOT NULL REFERENCES grants(id), nonce TEXT NOT NULL,
                    digest TEXT NOT NULL, body TEXT NOT NULL, state TEXT NOT NULL, at TEXT NOT NULL,
                    evaluation TEXT, decision TEXT, UNIQUE(task,nonce)
                );
                CREATE TABLE IF NOT EXISTS audit (
                    task TEXT NOT NULL, kind TEXT NOT NULL, detail TEXT NOT NULL, at TEXT NOT NULL
                );
            """)
            # After a process exit an unfinished assessment can be taken over explicitly.
            if recover:
                db.execute("UPDATE submissions SET state='interrupted' WHERE state='reviewing'")

    def connect(self):
        db = sqlite3.connect(self.db_path, timeout=10, factory=ClosingConnection)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def event(self, db, task, kind, detail):
        db.execute("INSERT INTO audit VALUES (?,?,?,?)", (task, kind, canonical(detail), utc()))

    def create(self, account, body, *, on_create=None):
        fields(body, ("title", "solutions", "hours"), ("local_resources",))
        title = short(body["title"], 120)
        hours = body["hours"]
        local = body.get("local_resources", False)
        if type(hours) is not int or not 1 <= hours <= 168 or type(local) is not bool:
            raise ValueError("有效期限需為 1～168 小時。")
        if local and not account.private_read:
            raise PermissionError("此帳號可使用研究摘要及公開來源。")
        refs = self.validate_solutions(body["solutions"])
        task, token = uuid4().hex, secrets.token_urlsafe(32)
        expires = int(time()) + hours * 3600
        with self.connect() as db:
            db.execute("INSERT INTO grants VALUES (?,?,?,?,?,0,?,?,?)",
                       (task, account.username, title, token_hash(token), expires, canonical(refs), int(local), utc()))
            self.event(db, task, "connection_created", {"owner": account.username, "refs": refs})
            if on_create:
                on_create(db, task)
        return {"id": task, "token": token, "expires": expires}

    def validate_solutions(self, refs):
        selected = []
        for ref in list_of(refs, 12):
            fields(ref, ("solution_id", "solution_revision"))
            identity = short(ref["solution_id"], 80)
            revision = ref["solution_revision"]
            if type(revision) is not int or not self.solutions.get(identity, str(revision)):
                raise ValueError("人類方案或版本無法解析。")
            selected.append(ref)
        if len({canonical(ref) for ref in selected}) != len(selected):
            raise ValueError("請合併重複的人類方案。")
        return selected

    def revoke(self, account, task):
        with self.connect() as db:
            result = db.execute("UPDATE grants SET revoked=1 WHERE id=? AND owner=?", (task, account.username))
            if not result.rowcount:
                raise LookupError("找不到此連線。")
            self.event(db, task, "connection_revoked", {"owner": account.username})
        return {"id": task, "revoked": True}

    def authenticate(self, header):
        scheme, _, token = header.partition(" ")
        if scheme != "Bearer" or not TOKEN.fullmatch(token):
            raise PermissionError("需要有效的 Agent 連線。")
        with self.connect() as db:
            item = db.execute("SELECT * FROM grants WHERE token=? AND revoked=0 AND expires>?",
                              (token_hash(token), int(time()))).fetchone()
        if item is None:
            raise PermissionError("Agent 連線已失效或已撤銷。")
        return item

    def ensure_active(self, db, grant):
        if not db.execute("SELECT 1 FROM grants WHERE id=? AND token=? AND revoked=0 AND expires>?",
                          (grant["id"], grant["token"], int(time()))).fetchone():
            raise PermissionError("此連線已失效。")

    def discover(self, grant):
        refs = json.loads(grant["refs"])
        return {"format": "alphaquant.scholar.exchange.v1", "task": grant["id"], "title": grant["title"],
                "expires": grant["expires"], "resource_scope": "local_metadata" if grant["local_resources"] else "summary",
                "solutions": refs, "limits": {"file_bytes": self.single, "research_bytes": self.per_research},
                "routes": {"solution": "GET /api/s/solution?id=...&revision=...", "knowledge": "GET /api/s/knowledge",
                           "resource": "GET /api/s/resource?id=...&revision=...&resource=...",
                           "preflight": "POST /api/s/preflight", "upload": "PUT /api/s/artifacts/<sha256>",
                           "submit": "POST /api/s/submissions", "status": "GET /api/s/submissions",
                           "contract": "GET /api/s/contract"}}

    def solution(self, grant, identity, revision):
        solution = self.solutions.get(identity, revision)
        ref = {"solution_id": identity, "solution_revision": int(revision)} if solution else None
        if ref not in json.loads(grant["refs"]):
            raise PermissionError("此連線未獲該方案版本授權。")
        with self.connect() as db:
            self.event(db, grant["id"], "solution_read", ref)
        return {**solution, "demonstrations": [
            self.demos.projection(demo, local=bool(grant["local_resources"]))
            for demo in self.demos.demos.values() if demo["parent"] == ref
        ]}

    def resource(self, grant, identity, revision, resource):
        demo = self.demos.demos.get((identity, revision))
        if not grant["local_resources"] or not demo or demo["parent"] not in json.loads(grant["refs"]):
            raise PermissionError("此連線未獲該資源授權。")
        path = self.demos.resource(identity, revision, resource)
        with self.connect() as db:
            self.event(db, grant["id"], "resource_read", {"id": resource, "revision": revision})
        return path

    def preflight(self, grant, body):
        fields(body, ("artifacts",))
        proposed = {}
        for item in list_of(body["artifacts"], 128, empty=True):
            fields(item, ("sha256", "bytes"))
            size, digest = item["bytes"], item["sha256"]
            if not isinstance(digest, str) or not DIGEST.fullmatch(digest) or type(size) is not int or not 0 < size <= self.single:
                raise ValueError("附件需要有效的 SHA-256 與合乎上限的位元組數。")
            if digest in proposed and proposed[digest] != size:
                raise ValueError("相同的雜湊須有一致的大小。")
            proposed[digest] = size
        with self.lock, self.connect() as db:
            uploaded = dict(db.execute("SELECT digest,size FROM uploads WHERE task=?", (grant["id"],)))
            for key, size in proposed.items():
                if key in uploaded and uploaded[key] != size:
                    raise ValueError("已有同雜湊的檔案大小不同。")
            missing = {key: size for key, size in proposed.items() if key not in uploaded}
            added = sum(missing.values())
            available = max(0, shutil.disk_usage(self.blobs).free - self.reserve - sum(size for _, size in self.reserved.values()))
            total = sum(uploaded.values()) + added
            in_quota = total <= self.per_research and added <= available
            return {"allowed": in_quota, "missing": list(missing), "logical_bytes": total,
                    "available_bytes": available, "limits": {"file_bytes": self.single, "research_bytes": self.per_research}}

    def upload(self, grant, digest, size, reader):
        task = grant["id"]
        if not DIGEST.fullmatch(digest) or not 0 < size <= self.single:
            raise ValueError("附件的大小或 SHA-256 不符合限制。")
        with self.lock, self.connect() as db:
            self.ensure_active(db, grant)
            existing = db.execute("SELECT size FROM uploads WHERE task=? AND digest=?", (task, digest)).fetchone()
            if existing and existing["size"] != size:
                raise ValueError("已收附件的大小不同。")
            if (task, digest) in self.reserved:
                raise RuntimeError("同一份附件正在上傳。請等候或重試。")
            charged = db.execute("SELECT COALESCE(SUM(size),0) FROM uploads WHERE task=?", (task,)).fetchone()[0]
            pending = sum(logical for (owner, _), (logical, _) in self.reserved.items() if owner == task)
            reserved_disk = sum(disk for _, disk in self.reserved.values())
            logical = 0 if existing else size
            if charged + pending + logical > self.per_research or size + reserved_disk + self.reserve > shutil.disk_usage(self.blobs).free:
                raise OverflowError("空間或研究額度不足。")
            self.reserved[(task, digest)] = (logical, size)
        temporary = None
        try:
            fingerprint = sha256()
            with tempfile.NamedTemporaryFile(dir=self.blobs, prefix="upload-", suffix=".part", delete=False) as stream:
                temporary = Path(stream.name)
                remaining = size
                while remaining:
                    chunk = reader.read(min(remaining, 2 ** 20))
                    if not chunk:
                        raise ValueError("上傳未完成。請重送這份附件。")
                    stream.write(chunk)
                    fingerprint.update(chunk)
                    remaining -= len(chunk)
                stream.flush()
                os.fsync(stream.fileno())
            if fingerprint.hexdigest() != digest:
                raise ValueError("附件 SHA-256 不符。請重新核對。")
            with self.lock, self.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                self.ensure_active(db, grant)
                target = self.blobs / digest
                if not target.exists():
                    os.replace(temporary, target)
                db.execute("INSERT OR IGNORE INTO uploads VALUES (?,?,?)", (task, digest, size))
                self.event(db, task, "artifact_received", {"sha256": digest, "bytes": size})
            return {"sha256": digest, "bytes": size, "received": True, "duplicate": existing is not None}
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
            with self.lock:
                self.reserved.pop((task, digest), None)

    def validate_paper(self, grant, paper, db, *, preview=False, detailed=False, independent_method=False):
        fields(paper, ("format", "title", "area", "tags", "arm", "solutions", "changes", "artifacts", "claims"),
               ("supersedes",))
        if paper["format"] != FORMAT:
            raise ValueError("請使用目前支援的 SRP 交換版本。")
        short(paper["title"], 120)
        short(paper["area"], 80)
        for tag in list_of(paper["tags"], 9):
            short(tag, 80)
        arm = paper["arm"]
        if type(arm) is not dict or not set(ARM) <= set(arm) or len(arm) > 16:
            raise ValueError("請提供八個 ARM 核心章節。")
        for label, text in arm.items():
            short(label, 80)
            short(text, 10000)
        refs = self.validate_solutions(paper["solutions"])
        if any(ref not in json.loads(grant["refs"]) for ref in refs):
            raise PermissionError("研究引用未授權的人類方案。")
        for change in list_of(paper["changes"], 64, empty=detailed or independent_method):
            fields(change, ("solution", "piece_id", "piece_revision", "origin", "action", "description"))
            ref = change["solution"]
            identity = self.solutions.get(ref["solution_id"], str(ref["solution_revision"])) if ref in refs else None
            if not identity or type(change["piece_revision"]) is not int or not any(
                    p["id"] == change["piece_id"] and p["revision"] == change["piece_revision"] for p in identity["pieces"]):
                raise ValueError("知識改動須綁定已選方案及拼圖版本。")
            if change["action"] not in {"retain", "modify", "replace", "combine", "extend", "add"} or change["origin"] not in {
                    "human", "demonstration", "scholar"}:
                raise ValueError("請標明方法來源及改動類型。")
            short(change["description"], 3000)
        received = dict(db.execute("SELECT digest,size FROM uploads WHERE task=?", (grant["id"],)))
        ids = set()
        for artifact in list_of(paper["artifacts"], 128, empty=detailed):
            fields(artifact, ("id", "sha256", "bytes", "name", "kind", "purpose"))
            ident, digest, size = artifact["id"], artifact["sha256"], artifact["bytes"]
            if (not isinstance(ident, str) or not IDENTIFIER.fullmatch(ident) or ident in ids or
                    not isinstance(digest, str) or not DIGEST.fullmatch(digest) or
                    type(size) is not int or not 0 < size <= self.single or
                    (not preview and received.get(digest) != size) or
                    (digest in received and received[digest] != size) or
                    not isinstance(artifact["name"], str) or not NAME.fullmatch(artifact["name"]) or
                    artifact["kind"] not in ARTIFACT_KINDS):
                raise ValueError("附件尚未收妥或索引有誤。可補傳後使用相同提交鍵重送。")
            ids.add(ident)
            short(artifact["purpose"], 800)
        claim_ids = set()
        for claim in list_of(paper["claims"], 64, empty=detailed):
            optional = ("metric", "value", "baseline", "evaluation")
            fields(claim, ("id", "statement", "scope", "artifacts", "limits"),
                   optional + (("evidence",) if detailed else ()))
            ident = short(claim["id"], 80)
            if not IDENTIFIER.fullmatch(ident) or ident in claim_ids:
                raise ValueError("主張 ID 有誤或重複。")
            claim_ids.add(ident)
            for key in ("statement", "scope", "limits"):
                short(claim[key], 3000)
            if not set(list_of(claim["artifacts"], 24, empty=detailed)) <= ids:
                raise ValueError("主張的證據索引缺件。")
            if "evaluation" in claim:
                fields(claim["evaluation"], ("dataset", "revision", "split", "procedure"))
                for detail in claim["evaluation"].values():
                    short(detail, 400)
            if "baseline" in claim:
                short(claim["baseline"], 1000)
            if "metric" in claim:
                if claim["metric"] != "ROC-AUC" or type(claim.get("value")) not in {int, float} or not 0 <= claim["value"] <= 1:
                    raise ValueError("請核對數值主張的指標與範圍。")
        return paper

    def submit(self, grant, body):
        fields(body, ("idempotency_key", "srp"))
        nonce = short(body["idempotency_key"], 80)
        task = grant["id"]
        paper = body["srp"]
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self.ensure_active(db, grant)
            prior = db.execute("SELECT * FROM submissions WHERE task=? AND nonce=?", (task, nonce)).fetchone()
            paper, mode = self.seal_submission(db, grant, paper, prior)
            normalized = canonical(paper)
            digest = sha256(normalized.encode("utf-8")).hexdigest()
            if prior:
                if prior["digest"] != digest:
                    raise RuntimeError("提交鍵已用於不同內容。請改用新鍵。")
                return self.receipt(prior, db=db)
            self.validate_paper(grant, paper, db)
            previous = paper.get("supersedes")
            if previous is not None:
                old = db.execute("SELECT state FROM submissions WHERE id=? AND task=?", (previous, task)).fetchone()
                if not old or old["state"] not in {"needs_material", "admitted", "rejected"}:
                    raise ValueError("可補交的研究版本不存在。")
                if old["state"] == "needs_material":
                    db.execute("UPDATE submissions SET state='superseded' WHERE id=?", (previous,))
            ident, at = uuid4().hex, utc()
            db.execute("INSERT INTO submissions VALUES (?,?,?,?,?,'queued',?,NULL,NULL)", (ident, task, nonce, digest, normalized, at))
            self.record_submission_context(db, ident, mode)
            self.event(db, task, "submission_received", {"revision": ident, "sha256": digest})
            return self.receipt(db.execute("SELECT * FROM submissions WHERE id=?", (ident,)).fetchone(), db=db)

    def seal_submission(self, db, grant, paper, prior):
        return paper, None

    def record_submission_context(self, db, ident, context):
        pass

    def receipt(self, row, *, db=None):
        return {"id": row["id"], "task": row["task"], "state": row["state"], "sha256": row["digest"], "submitted_at": row["at"]}

    def agent_status(self, grant):
        with self.connect() as db:
            return [self.receipt(row) for row in db.execute("SELECT * FROM submissions WHERE task=? ORDER BY at DESC", (grant["id"],))]

    def human_record_card(self, row, account):
        return {**self.receipt(row), "title": json.loads(row["body"])["title"], "owner": row["owner"]}

    def human_records(self, account):
        owner = account.username
        with self.connect() as db:
            conn = db.execute("SELECT id,title,expires,revoked FROM grants WHERE owner=? ORDER BY created DESC", (owner,))
            connected = [dict(row) for row in conn]
            sql = "SELECT s.*,g.owner FROM submissions s JOIN grants g ON g.id=s.task"
            rows = db.execute(sql + (" ORDER BY at DESC" if account.role == "admin" else " WHERE g.owner=? OR s.state='admitted' ORDER BY at DESC"),
                              () if account.role == "admin" else (owner,))
            records = [self.human_record_card(row, account) for row in rows]
            return {"connections": connected, "queue": [r for r in records if r["state"] in QUEUE],
                    "admitted": [r for r in records if r["state"] == "admitted"],
                    "trash": [r for r in records if r["state"] == "rejected"]}

    def read_record(self, account, ident):
        with self.connect() as db:
            row = db.execute("SELECT s.*,g.owner FROM submissions s JOIN grants g ON g.id=s.task WHERE s.id=?", (ident,)).fetchone()
        if not row or (account.role != "admin" and row["owner"] != account.username and row["state"] != "admitted"):
            raise LookupError("找不到此研究。")
        return {**self.receipt(row), "srp": json.loads(row["body"]),
                "evaluation": json.loads(row["evaluation"]) if row["evaluation"] else None,
                "decision": json.loads(row["decision"]) if row["decision"] else None}

    def approved(self, grant):
        refs = json.loads(grant["refs"])
        result = []
        with self.connect() as db:
            rows = db.execute("SELECT * FROM submissions WHERE state='admitted' AND decision IS NOT NULL ORDER BY at DESC")
            for row in rows:
                paper = json.loads(row["body"])
                decision = json.loads(row["decision"])
                if not any(ref in refs for ref in paper["solutions"]):
                    continue
                claims = [claim for claim in paper["claims"] if claim["id"] in decision["knowledge"]]
                if claims:
                    result.append({"revision":row["id"], "title":paper["title"], "solutions":paper["solutions"], "claims":claims})
                if len(result) == 30:
                    break
        return result

    def begin_evaluation(self, ident):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM submissions WHERE id=?", (ident,)).fetchone()
            if not row or row["state"] not in {"queued", "interrupted"}:
                raise RuntimeError("該研究沒有可開始的評估。")
            db.execute("UPDATE submissions SET state='reviewing' WHERE id=?", (ident,))
            self.event(db, row["task"], "evaluation_started", {"revision": ident})
        return json.loads(row["body"])

    def finish_evaluation(self, ident, result, *, failed=False):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT task,state FROM submissions WHERE id=?", (ident,)).fetchone()
            if not row or row["state"] != "reviewing":
                raise RuntimeError("該評估已失效。")
            state = "interrupted" if failed else "ready"
            db.execute("UPDATE submissions SET state=?,evaluation=? WHERE id=?", (state, canonical(result), ident))
            self.event(db, row["task"], "evaluation_finished", {"revision": ident, "state": state, "evaluation": result})

    def publication_choices(self, paper, body):
        return {}

    def set_decision(self, account, ident, body):
        if account.role != "admin":
            raise PermissionError("需要人類評審權限。")
        fields(body, ("decision", "reason", "knowledge"), ("inherit_research", "reuse", "cloud_snapshot"))
        action = body["decision"]
        reason = short(body["reason"], 2000)
        knowledge = list_of(body["knowledge"], 64, empty=True)
        transitions = {"admit": ("ready", "admitted"), "reject": ("ready", "rejected"),
                       "restore": ("rejected", "ready"), "reopen": ("admitted", "ready"),
                       "request_material": ("ready", "needs_material"),
                       "withdraw_material": ("needs_material", "ready"),
                       "retry": ("interrupted", "queued")}
        if action not in transitions or (action != "admit" and (knowledge or body.get("inherit_research") or body.get("reuse") or body.get("cloud_snapshot"))):
            raise ValueError("請確認處置與主張准入。")
        before, after = transitions[action]
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM submissions WHERE id=?", (ident,)).fetchone()
            if row and action == "withdraw_material" and row["state"] == "superseded":
                raise RuntimeError("研究員已提交補件版本。原版本及補件紀錄會保留，請處理新版。")
            if not row or row["state"] != before:
                raise RuntimeError("研究狀態已變更，請重新讀取。")
            paper = json.loads(row["body"])
            if not set(knowledge) <= {c["id"] for c in paper["claims"]}:
                raise ValueError("知識准入需指向研究原始主張。")
            decision = {"actor": account.username, "decision": action, "reason": reason, "knowledge": knowledge, "at": utc()}
            if action == "admit":
                decision.update(self.publication_choices(paper, body))
            if action == "withdraw_material":
                prior = json.loads(row["decision"]) if row["decision"] else {}
                if prior.get("decision") != "request_material":
                    raise RuntimeError("找不到可撤回的補件決定。")
                self.event(db, row["task"], "material_withdrawn",
                           {"revision":ident, "withdrawn_request":prior, **decision})
            db.execute("UPDATE submissions SET state=?, decision=? WHERE id=?", (after, canonical(decision), ident))
            self.event(db, row["task"], "human_decision", {"revision": ident, **decision})
        return {"id": ident, "state": after, "decision": decision}


class ClosingConnection(sqlite3.Connection):
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()
