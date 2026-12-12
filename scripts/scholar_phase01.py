"""Trusted local boundary for Scholar identity, R2 access and sealed SRP revisions."""
import json
from pathlib import Path
import sqlite3
import uuid
from datetime import datetime, timezone

from prepare_r2 import DEFAULT, ROOT, sha
from r2_query import wire
from r2_session import Session, read_events
from r3_contract import check_schema, load_object, parse_action
from r3_transport import digest_bytes

BASE = ROOT / "config/scholar/v0.1"
R3 = ROOT / "config/r3/v1"
SRP_VERSION = "srp.v0.1"
SCHEMA_PATH = BASE / "srp.schema.json"
R1_PATH = R3 / "r1-output.schema.json"


def read_json(path):
    return json.loads(path.read_bytes())


def now():
    return datetime.now(timezone.utc).isoformat()


def new_id():
    return uuid.uuid4().hex


def require(condition, code):
    if not condition:
        raise ValueError(code)


class Workspace:
    """Single trusted process. Resolve an authenticated local principal before acting."""

    def __init__(self, path, env=DEFAULT):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.journal = path.with_name(path.name + ".r2.sqlite3")
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS scholar(
                id TEXT PRIMARY KEY, issuer TEXT NOT NULL, subject TEXT NOT NULL,
                grants TEXT NOT NULL, UNIQUE(issuer,subject));
            CREATE TABLE IF NOT EXISTS research(
                id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES scholar(id),
                title TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS scholar_session(
                id TEXT PRIMARY KEY, research_id TEXT NOT NULL REFERENCES research(id),
                previous TEXT REFERENCES scholar_session(id),
                status TEXT NOT NULL CHECK(status IN ('active','closed','interrupted')),
                opened_at TEXT NOT NULL, closed_at TEXT, versions TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS submission(
                id TEXT PRIMARY KEY, research_id TEXT NOT NULL REFERENCES research(id),
                revision INTEGER NOT NULL, body TEXT NOT NULL, UNIQUE(research_id,revision));
        """)
        self.env = env
        self.active = {}
        self.capabilities = read_json(BASE/"capabilities.json")
        self.tools = read_json(R3/"tools.json")
        require(set(self.tools) == set(self.capabilities["r2_tools"]), "tool_catalog_mismatch")
        self.exchange = read_json(R3/"exchange.schema.json")
        self.schema = read_json(SCHEMA_PATH)
        self.r1 = read_json(R1_PATH)
        self.contracts = {"overview":"r1-output.v1","overview_sha256":sha(R1_PATH),"srp_sha256":sha(SCHEMA_PATH)}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        try:
            for session_id,runtime in self.active.items():
                try:
                    runtime.add("scholar_session_end",status="interrupted",reason="workspace_closed")
                    with self.db:
                        self.db.execute("UPDATE scholar_session SET status='interrupted',closed_at=? WHERE id=?",
                                        (now(),session_id))
                finally:
                    runtime.db.close()
        finally:
            self.active.clear()
            self.db.close()

    def provision(self, issuer, subject, grants=("brief","map","gaps","table","field","query")):
        """Operator-only provisioning. No authentication is performed here."""
        require(all(isinstance(x,str) and x.strip() for x in (issuer,subject)), "invalid_principal")
        grants = sorted(set(grants))
        require(set(grants) <= self.tools.keys(), "invalid_grant")
        identity = new_id()
        with self.db:
            self.db.execute("INSERT INTO scholar VALUES(?,?,?,?)",(identity,issuer,subject,wire(grants)))
        return identity

    def for_principal(self, issuer, subject):
        """The trusted host supplies an authenticated issuer and subject."""
        row = self.db.execute("SELECT id,grants FROM scholar WHERE issuer=? AND subject=?",(issuer,subject)).fetchone()
        require(row is not None,"not_found")
        return Scholar(self,row["id"],json.loads(row["grants"]))


class Scholar:
    """Operations scoped to a principal resolved at the trusted boundary."""

    def __init__(self, workspace, identity, grants):
        self.workspace = workspace
        self.db = workspace.db
        self.scholar_id = identity
        self.grants = frozenset(grants)

    def _owned(self, sql, identifier):
        row = self.db.execute(sql,(identifier,self.scholar_id)).fetchone()
        require(row is not None,"not_found")
        return dict(row)

    def research(self, research_id):
        return self._owned("SELECT * FROM research WHERE id=? AND owner=?",research_id)

    def create_research(self, title):
        require(isinstance(title,str) and title.strip(),"invalid_title")
        identity = new_id()
        with self.db:
            self.db.execute("INSERT INTO research VALUES(?,?,?,?)",(identity,self.scholar_id,title,now()))
        return self.research(identity)

    def session(self, session_id):
        row = self._owned("""SELECT s.* FROM scholar_session s JOIN research r ON s.research_id=r.id
                             WHERE s.id=? AND r.owner=?""",session_id)
        row["versions"] = json.loads(row["versions"])
        return row

    def open_session(self, research_id, previous=None, continuation_note=None, *, mode="simulation"):
        self.research(research_id)
        if previous is not None:
            parent = self.session(previous)
            require(parent["research_id"]==research_id and parent["status"]!="active","invalid_predecessor")
        require(continuation_note is None or isinstance(continuation_note,str),"invalid_continuation_note")
        ws = self.workspace
        runtime = Session(env=ws.env,mode=mode,store=ws.journal)
        report = runtime.events()[0]["resources"]
        versions = {"session_id":runtime.id,"snapshot":report["snapshot"],"split_sha256":report["split"],
                    "resources":report["artifacts"]}
        try:
            runtime.add("scholar_binding",scholar_id=self.scholar_id,research_id=research_id,
                        previous=previous,continuation_note=continuation_note,
                        mode="local_tool_session" if mode=="simulation" else mode)
            with self.db:
                self.db.execute("INSERT INTO scholar_session VALUES(?,?,?,?,?,?,?)",
                                (runtime.id,research_id,previous,"active",now(),None,wire(versions)))
        except Exception:
            runtime.db.close()
            raise
        ws.active[runtime.id] = runtime
        return self.session(runtime.id)

    def close_session(self, session_id, *, interrupted=False):
        row = self.session(session_id)
        require(row["status"]=="active","session_not_active")
        runtime = self.workspace.active.get(session_id)
        require(runtime is not None or interrupted,"session_not_active")
        status = "interrupted" if interrupted else "closed"
        if runtime is not None:
            runtime.add("scholar_session_end",status=status)
            runtime.db.close()
            del self.workspace.active[session_id]
        with self.db:
            self.db.execute("UPDATE scholar_session SET status=?,closed_at=? WHERE id=?",
                            (status,now(),session_id))
        return self.session(session_id)

    def session_events(self, session_id):
        self.session(session_id)
        uri = self.workspace.journal.resolve().as_uri()+"?mode=ro"
        with sqlite3.connect(uri,uri=True) as db:
            return read_events(db,session_id)

    def discover(self, session_id):
        session = self.session(session_id)
        ws = self.workspace
        active = session["status"]=="active" and session_id in ws.active
        registry = {name:spec for name,spec in ws.tools.items() if active and name in self.grants}
        return {"version":ws.capabilities["version"],"scope":ws.capabilities["scope"],
                "tools":registry,"planned":ws.capabilities["planned"],"errors":ws.capabilities["errors"]}

    def call(self, session_id, tool, args):
        session = self.session(session_id)
        ws = self.workspace
        runtime = ws.active.get(session_id)
        error = None
        if session["status"]!="active" or runtime is None:
            error = "session_not_active"
        elif not isinstance(tool,str) or tool not in self.grants:
            error = "permission_denied"
        else:
            try:
                request = {"type":"tool_request","decision":"Scholar request","output":None,
                           "calls":[{"tool":tool,"args_json":wire(args)}]}
                parse_action(wire(request),ws.exchange,ws.tools,runtime.catalog,1,1)
            except (ValueError, TypeError, RecursionError):
                error = "invalid_request"
        if error is not None:
            result = {"version":1,"snapshot":session["versions"]["snapshot"],"tool":tool if isinstance(tool,str) else None,
                      "source_refs":[],"error":{"code":error}}
            seq = runtime.add("scholar_tool_denied",response=result) if runtime else None
        else:
            seq,result = runtime.call(tool,args)
        return {"session_id":session_id,"event":seq,"response":result}

    def submission(self, submission_id):
        row = self._owned("""SELECT s.body FROM submission s JOIN research r ON r.id=s.research_id
                             WHERE s.id=? AND r.owner=?""",submission_id)
        payload = json.loads(row["body"])
        expected = payload.pop("payload_sha256")
        require(digest_bytes(wire(payload).encode())==expected,"submission_payload_mismatch")
        return dict(payload,payload_sha256=expected)

    def draft(self, research_id, body):
        self.research(research_id)
        draft = {"version":SRP_VERSION,"state":"draft","content":body}
        check_schema({"$defs":self.workspace.schema["$defs"],"$ref":"#/$defs/draft"},draft)
        check_schema(self.workspace.r1,body["overview"])
        return draft

    def _provenance(self, body, sessions):
        artifacts = body["artifacts"]
        keys = {a["artifact_id"] for a in artifacts}
        require(len(keys)==len(artifacts) and len({a["locator"] for a in artifacts})==len(artifacts),"duplicate_artifact")
        arm = body["manuscript"]
        if arm["mode"]=="artifact_ref":
            require(any(a["artifact_id"]==arm["artifact_id"] and a["kind"]=="document" for a in artifacts),
                    "invalid_manuscript_locator")
        locators = [e["location"] for e in body["evidence"]]
        overview = body["overview"]
        for entry in overview["lifecycle"]["evidence"] + overview["lifecycle"]["relations"]:
            refs = entry["refs"] if "refs" in entry else [entry["reference"]]
            locators.extend({"kind":"r2_response","session_id":body["overview_session_id"],**ref} for ref in refs)
        receipts, journals = {}, {}
        for location in locators:
            if location["kind"]=="artifact":
                require(location["artifact_id"] in keys,"unknown_artifact")
            if location["kind"]!="r2_response":
                continue
            sid,seq,source = (location[k] for k in ("session_id","event","source"))
            require(sid in sessions,"evidence_session_not_in_submission")
            if sid not in journals:
                journals[sid] = {e["seq"]:e["response"] for e in self.session_events(sid) if e["kind"]=="response"}
            result = journals[sid].get(seq,{})
            require("data" in result and source in result["source_refs"],"unknown_evidence")
            row,column = location.get("row"),location.get("column")
            if row is not None or column is not None:
                data = result["data"]
                require(type(row) is int and 0<=row<len(data.get("rows",[])) and column in data.get("columns",[]),
                        "unknown_result_cell")
            receipts[(sid,seq,source)] = {"session_id":sid,"event":seq,"source":source,"status":"journal_record_matched"}
        return {"author_artifact_digests":"unverified","execution":"not_independently_verified","r2_refs":list(receipts.values())}

    def submit(self, research_id, session_ids, body, *, supersedes=None):
        self.draft(research_id,body)
        require(isinstance(session_ids,list) and session_ids and len(set(session_ids))==len(session_ids),"invalid_sessions")
        sessions = {sid:self.session(sid) for sid in session_ids}
        require(all(s["research_id"]==research_id and s["status"]!="active" for s in sessions.values()),
                "sessions_must_be_closed_and_in_research")
        require(body["overview_session_id"] in sessions,"overview_session_not_in_submission")
        provenance = self._provenance(body,sessions)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            previous = self.db.execute("SELECT id,revision FROM submission WHERE research_id=? ORDER BY revision DESC LIMIT 1",
                                       (research_id,)).fetchone()
            require(supersedes==(previous["id"] if previous else None),"revision_conflict")
            revision = previous["revision"]+1 if previous else 1
            identity = new_id()
            payload = {"version":SRP_VERSION,"content":body,"platform":{
                "scholar_id":self.scholar_id,"research_id":research_id,"session_ids":session_ids,
                "submission_id":identity,"revision":revision,"supersedes":supersedes,"submitted_at":now(),
                "state":"submitted","review":{"review_status":"pending_review","review_ref":None,"publication_status":"private"},
                "session_versions":[s["versions"] for s in sessions.values()],
                "contracts":self.workspace.contracts,"provenance":provenance}}
            payload["payload_sha256"] = digest_bytes(wire(payload).encode())
            check_schema(self.workspace.schema,payload)
            self.db.execute("INSERT INTO submission VALUES(?,?,?,?)",(identity,research_id,revision,wire(payload)))
        return self.submission(identity)
