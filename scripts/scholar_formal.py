"""Research and permission projections for the live research environment."""
from hashlib import sha256
import json
from pathlib import Path
import re
import secrets
from time import time

from scholar_external import ExternalScholar, QUEUE, canonical, fields, list_of, short, token_hash, utc
from scholar_guidance import onboarding
from research_verification import authorized, checked_specs, preflight as evidence_preflight, resource_registry
from scholar_modes import (DEFAULT, VERSION, checked, grant_context, init_modes, mode_context,
                           put_grant, submission_context)
from scholar_paper_details import DETAIL_FIELDS, PaperIssue, issue_detail, validate_details
from scholar_reader_labels import display_context
from remote_development import agent_options, get_file, pin, pin_release, public_entry, within_solutions


PORTABLE_TYPES = {
    "code": {".py", ".r", ".sql", ".js", ".txt"},
    "analysis": {".txt", ".md", ".json"},
    "experiment": {".txt", ".md", ".json"},
    "document": {".txt", ".md", ".pdf"},
    "figure": {".png", ".jpg", ".jpeg", ".webp"},
}


CONNECTION_LABELS = {
    "id": "連線識別碼",
    "title": "研究方向",
    "solutions": "授權方案",
    "hours": "有效期限",
    "local_resources": "本機受限資源",
    "research_mode": "科研模式",
    "development_release": "Agent 雲端開發資源",
}


def connection_fields(body, required):
    if not isinstance(body, dict):
        raise PaperIssue("request", "科研連線表單格式有誤。", "請重新整理後再送出。")
    for key in required:
        if key not in body:
            raise PaperIssue(key, f"缺少「{CONNECTION_LABELS[key]}」設定。", "請重新整理並核對表單。")
    if body.keys() - CONNECTION_LABELS.keys() or ("id" in body and "id" not in required):
        raise PaperIssue("request", "科研連線表單包含目前版本不支援的欄位。", "請重新整理頁面後再試。")


def connection_mode(value):
    try:
        return checked(value)
    except ValueError as error:
        raise PaperIssue("research_mode", str(error), "請重新選擇科研模式。") from None


def portable(artifact):
    return Path(artifact["name"]).suffix.lower() in PORTABLE_TYPES.get(artifact["kind"], set())


class FormalScholar(ExternalScholar):
    def guidance(self, grant=None, *, mode=DEFAULT):
        return onboarding(self, grant, mode=mode)

    def discover(self, grant):
        result = super().discover(grant)
        return {**result, **self.mode_for_grant(grant)}

    def mode_for_grant(self, grant):
        with self.connect() as db:
            self.ensure_active(db, grant)
            return mode_context(*grant_context(db, grant["id"]), origin="authorization")

    def __init__(self, directory, *args, **kwargs):
        directory = Path(directory).resolve()
        directory.mkdir(parents=True, exist_ok=True)
        boundary = directory / "research-environment.json"
        if boundary.exists():
            if json.loads(boundary.read_bytes()) != {"environment": "alphaquant.formal.v1"}:
                raise ValueError("Unrecognized formal environment.")
        else:
            if any(directory.iterdir()):
                raise ValueError("Formal research requires a new directory or a formal environment marker.")
            with boundary.open("x", encoding="utf-8") as stream:
                json.dump({"environment": "alphaquant.formal.v1"}, stream)
        super().__init__(directory, *args, **kwargs)
        with self.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS hidden_connections (
                       task TEXT PRIMARY KEY REFERENCES grants(id), at TEXT NOT NULL)""")
            init_modes(db)
            from e_reconsideration import initialize
            initialize(db, kwargs.get("recover", False))
            db.execute("""CREATE TABLE IF NOT EXISTS agent_development_grants (
                       task TEXT PRIMARY KEY REFERENCES grants(id), release TEXT NOT NULL, pins TEXT NOT NULL)""")

    def development_source(self, entry):
        source = entry["source"]
        with self.connect() as db:
            row = db.execute("SELECT body,digest FROM submissions WHERE id=? AND state='admitted'",
                             (source["revision"],)).fetchone()
        if row is None:
            return None
        paper = json.loads(row["body"])
        if entry["solution"] not in paper["solutions"]:
            return None
        item = next((a for a in paper["artifacts"] if a["id"] == source["artifact"]), None)
        if not item:
            return None
        if source.get("derived"):
            if entry["kind"] not in {"recipe", "evaluation-protocol"} or item["kind"] not in {"code", "document"}:
                return None
        elif any(item[key] != entry[key] for key in ("name", "bytes", "sha256")):
            return None
        if any(spec.get("artifact") == item["id"] and spec.get("kind") == "kaggle"
               for spec in paper.get("verification", [])):
            return None
        if entry["kind"] in {"recipe", "evaluation-protocol"}:
            if item["kind"] not in {"code", "document", "analysis", "experiment", "figure"}:
                return None
        else:
            expected = {"development-model": "model", "development-oof": "predictions"}.get(entry["kind"], "data")
            if item["kind"] != expected or re.search(r"hold[-_ ]?out|submission|official[-_ ]?test", item["name"], re.I):
                return None
        return {**source, "title": paper["title"], "submission_sha256": row["digest"],
                "artifact_sha256": item["sha256"], "solutions": paper["solutions"]}

    def development_options(self, account):
        if account.role != "admin":
            return []
        return [{"id": key, "files": len(group)} for key, group in agent_options(self.directory, account.username, self.development_source).items()]

    def development_grant(self, account, release, refs, local):
        if not isinstance(release, str):
            raise PaperIssue("development_release", "Agent 雲端開發資源格式有誤。", "請重新選擇可用的資源包。")
        if not release:
            return []
        if account.role != "admin":
            raise PermissionError("只有管理者可授權 Agent 開發資源。")
        if local:
            raise ValueError("Azure 開發資源與本機受限資源請分開授權。")
        return pin_release(self.directory, account.username, release, refs, self.development_source)

    def development_assets(self, grant):
        with self.connect() as db:
            self.ensure_active(db, grant)
            row = db.execute("SELECT release,pins FROM agent_development_grants WHERE task=?", (grant["id"],)).fetchone()
        if row is None:
            raise PermissionError("此邀請只有摘要或本機資源權限。")
        approved = json.loads(row["pins"])
        refs = json.loads(grant["refs"])
        group = agent_options(self.directory, grant["owner"], self.development_source).get(row["release"], [])
        files = [public_entry(item) for item in group if within_solutions(item, refs) and pin(item) in approved]
        return self.directory / "remote-development", row["release"], files

    def development_scope(self, grant):
        with self.connect() as db:
            self.ensure_active(db, grant)
            row = db.execute("SELECT release FROM agent_development_grants WHERE task=?", (grant["id"],)).fetchone()
        return row["release"] if row else ""

    def connection_options(self, body):
        title = body["title"]
        if not isinstance(title, str) or len(title.strip()) > 120:
            raise PaperIssue("title", "研究方向須為 120 字以內的文字。", "可縮短文字，或留空以自主科研。")
        hours = body["hours"]
        if type(hours) is not int or not 1 <= hours <= 168:
            raise PaperIssue("hours", "有效期限須為 1～168 小時的整數。", "例如填入 24 小時。")
        local = body.get("local_resources", False)
        if type(local) is not bool:
            raise PaperIssue("local_resources", "本機受限資源須為勾選或未勾選。", "請核對資源權限。")
        if body["solutions"] == []:
            raise PaperIssue("solutions", "請至少勾選一個授權方案。", "可選擇 Home Aloan · v1。")
        try:
            refs = self.validate_solutions(body["solutions"])
        except (ValueError, TypeError):
            raise PaperIssue("solutions", "授權方案或版本有誤。", "請重新勾選有效方案，避免重複。") from None
        return {"title": title.strip() or "自主科研", "solutions": refs, "hours": hours, "local_resources": local}

    def connection_action(self, account, action, body):
        if action == "update":
            connection_fields(body, ("id", "title", "solutions", "hours", "local_resources"))
        else:
            fields(body, ("id",))
        task = short(body["id"], 32)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT g.* FROM grants g LEFT JOIN hidden_connections h ON h.task=g.id
                              WHERE g.id=? AND g.owner=? AND h.task IS NULL""", (task, account.username)).fetchone()
            if not row:
                raise LookupError("找不到此連線。")
            if action == "hide":
                db.execute("UPDATE grants SET revoked=1 WHERE id=?", (task,))
                db.execute("INSERT INTO hidden_connections VALUES (?,?)", (task, utc()))
                self.event(db, task, "connection_hidden", {"owner": account.username})
                return {"id": task, "hidden": True, "revoked": True}
            if row["revoked"]:
                raise ValueError("已撤銷的授權不能再使用。請建立新授權。")
            title, expires, refs, local = row["title"], row["expires"], row["refs"], row["local_resources"]
            mode, version = grant_context(db, task)
            current_development = db.execute("SELECT release FROM agent_development_grants WHERE task=?", (task,)).fetchone()
            release = current_development["release"] if current_development else ""
            if release and account.role != "admin":
                raise PermissionError("只有管理者可變更 Agent 開發資源邀請。")
            if local and account.role != "admin":
                raise PermissionError("請從本機管理受限資源的連線。")
            if action == "update":
                options = self.connection_options(body)
                if options["local_resources"] and (account.role != "admin" or not account.private_read):
                    raise PermissionError("本機受限產物需由本機管理者授權。")
                title = options["title"]
                refs = canonical(options["solutions"])
                expires, local = int(time()) + options["hours"] * 3600, int(options["local_resources"])
                requested = connection_mode(body.get("research_mode", mode))
                if "development_release" in body:
                    release = body["development_release"]
                    pins = self.development_grant(account, release, json.loads(refs), local)
                    db.execute("DELETE FROM agent_development_grants WHERE task=?", (task,))
                    if pins:
                        db.execute("INSERT INTO agent_development_grants VALUES (?,?,?)", (task, release, canonical(pins)))
                elif release and (local or refs != row["refs"]):
                    raise ValueError("變更方案或本機權限時，請同時確認 Agent 開發資源包。")
            elif expires <= int(time()):
                raise ValueError("連線已過期。請先設定新的有效期限。")
            token = secrets.token_urlsafe(32)
            db.execute("UPDATE grants SET title=?,expires=?,refs=?,local_resources=?,token=? WHERE id=?",
                       (title, expires, refs, local, token_hash(token), task))
            detail = {"owner": account.username, "development_release": release}
            if action == "update":
                detail.update({"prior_title": row["title"], "prior_expires": row["expires"],
                               "prior_refs": json.loads(row["refs"]), "prior_local_resources": bool(row["local_resources"]),
                               "prior_research_mode": mode, "prior_mode_guidance_version": version})
                if requested != mode:
                    mode, version = requested, VERSION
            put_grant(db, task, mode, version)
            self.event(db, task, "connection_updated" if action == "update" else "connection_rotated", detail)
            return {"id": task, "token": token, "expires": expires, "local_resources": bool(local),
                    **mode_context(mode, version, "authorization")}

    def create(self, account, body):
        connection_fields(body, ())
        current = [{"solution_id": item["ref"]["solution_id"], "solution_revision": item["ref"]["revision"]}
                   for item in self.solutions.index["solutions"]]
        options = self.connection_options({"title": "", "solutions": current, "hours": 24, **body})
        mode = connection_mode(body.get("research_mode", DEFAULT))
        if options["local_resources"] and (account.role != "admin" or not account.private_read):
            raise PermissionError("本機受限產物需由本機管理者授權。")
        release = body.get("development_release", "")
        pins = self.development_grant(account, release, options["solutions"], options["local_resources"])

        def store_context(db, task):
            put_grant(db, task, mode, VERSION)
            if pins:
                db.execute("INSERT INTO agent_development_grants VALUES (?,?,?)", (task, release, canonical(pins)))
                self.event(db, task, "development_granted", {"owner": account.username, "release": release, "pins": pins})

        created = super().create(account, options, on_create=store_context)
        return {**created, **mode_context(mode, VERSION, "authorization")}

    def solution(self, grant, identity, revision):
        result = super().solution(grant, identity, revision)
        for demo in result["demonstrations"]:
            demo["resources"].append({"id":"published-guide","title":"版本化研究與繼承指南","access":"published",
                                      "summary":"方法、實驗邊界、依賴及可用資源索引。","upstream":[],"available":True})
        return result

    def published_guide(self, grant, identity, revision):
        demo = self.demos.demos.get((identity,revision))
        if not demo or demo["parent"] not in json.loads(grant["refs"]):
            raise PermissionError("此連線未授權該版指引。")
        methods = self.demos.projection(demo, local=False)
        return {"version":revision,"parent":demo["parent"],"methods":methods,
                "exchange":"GET /api/s/contract",
                "scope":"人類方案、研究說明與可繼承性索引。個別原始資料、模型及逐筆結果需取得額外授權。"}

    def validate_paper(self, grant, paper, db, *, preview=False):
        if not isinstance(paper, dict):
            return super().validate_paper(grant, paper, db, preview=preview)
        detailed = any(key in paper for key in DETAIL_FIELDS)
        super().validate_paper(grant, {k:v for k,v in paper.items() if k not in (*DETAIL_FIELDS, "sharing", "research_mode", "verification")},
                               db, preview=preview, detailed=detailed,
                               independent_method=paper.get("research_mode") == "optimization")
        checked_specs(paper)
        if detailed:
            validate_details(paper)
        if "sharing" in paper:
            sharing = paper["sharing"]
            fields(sharing, ("research", "artifacts"))
            selected = list_of(sharing["artifacts"], 128, empty=True)
            if type(sharing["research"]) is not bool or (selected and not sharing["research"]):
                raise ValueError("需先同意研究可繼承，再選擇附件。")
            if not all(isinstance(item, str) for item in selected) or len(set(selected)) != len(selected):
                raise ValueError("可繼承附件需使用不同的附件 ID。")
            allowed = {artifact["id"] for artifact in paper["artifacts"] if portable(artifact)}
            if not set(selected) <= allowed:
                raise ValueError("資料、模型、逐筆預測或其他受限格式需另行審核，無法在此選為可繼承。")
        return paper

    def seal_submission(self, db, grant, paper, prior):
        sealed = json.loads(prior["body"]) if prior else None
        if sealed is not None and "research_mode" not in sealed:
            return paper, None
        mode = (sealed["research_mode"], None) if prior else grant_context(db, grant["id"])
        if not isinstance(paper, dict):
            return paper, None
        if "research_mode" in paper and checked(paper["research_mode"]) != mode[0]:
            raise PaperIssue("srp.research_mode", "科研模式與授權不符。", "省略此欄，由平台自動保留授權模式。")
        return {**paper, "research_mode": mode[0]}, mode

    def record_submission_context(self, db, ident, context):
        db.execute("""INSERT INTO submission_research_modes (revision,mode,version,origin)
                      VALUES (?,?,?,'authorization')""", (ident, *context))

    def receipt(self, row, *, db=None):
        data = super().receipt(row, db=db)
        if db is None:
            with self.connect() as conn:
                return {**data, **submission_context(conn, row["id"])}
        return {**data, **submission_context(db, row["id"])}

    def verification_resources(self, grant, solutions, *, registry=None):
        if registry is None:
            try:
                registry = resource_registry(self.directory)
            except (OSError, ValueError, TypeError, OverflowError):
                return {}
        paper = {"solutions": solutions}
        return {ident: {"protocol": row["protocol"], "aggregations": row["aggregations"],
                        "title": row.get("title", ident), "score_columns": row.get("score_columns", [])}
                for ident, row in registry.get("resources", {}).items()
                if authorized(row, paper, None) and grant["local_resources"] and row.get("agent_metadata") is True}

    def validate_draft(self, grant, body):
        try:
            fields(body, ("idempotency_key", "srp"))
            key = short(body["idempotency_key"], 80)
            paper = body["srp"]
            with self.connect() as db:
                self.ensure_active(db, grant)
                prior = db.execute("SELECT digest,body FROM submissions WHERE task=? AND nonce=?",
                                   (grant["id"], key)).fetchone()
                paper, _ = self.seal_submission(db, grant, paper, prior)
                if prior:
                    if prior["digest"] != sha256(canonical(paper).encode()).hexdigest():
                        raise PaperIssue("idempotency_key", "此鍵已有不同內容的稿件。", "改稿使用新的提交鍵。")
                    return {"valid": True, "ready_to_submit": True, "existing_submission": True, "missing": [], "errors": []}
                self.validate_paper(grant, paper, db, preview=True)
                previous = paper.get("supersedes")
                if previous is not None:
                    if not isinstance(previous, str):
                        raise PaperIssue("srp.supersedes", "前版 ID 須為文字。", "使用本任務可修訂的正式稿件 ID。")
                    old = db.execute("SELECT state FROM submissions WHERE id=? AND task=?",
                                     (previous, grant["id"])).fetchone()
                    if not old or old["state"] not in {"needs_material", "admitted", "rejected"}:
                        raise PaperIssue("srp.supersedes", "此任務沒有可補交的指定版本。",
                                         "核對自己的正式稿件及其狀態，或新研究省略 supersedes。")
            stats = self.preflight(grant, {"artifacts":[{k:a[k] for k in ("sha256", "bytes")} for a in paper["artifacts"]]})
            try:
                registry = resource_registry(self.directory)
            except (OSError, ValueError, TypeError, OverflowError):
                registry = {}
            available = self.verification_resources(grant, paper["solutions"], registry=registry)
            return {"valid": True, "ready_to_submit": stats["allowed"] and not stats["missing"], "errors": [],
                    "verification_preflight": evidence_preflight(paper, stats["missing"], available, self.blobs, registry=registry),
                    "received": [a["sha256"] for a in paper["artifacts"] if a["sha256"] not in stats["missing"]], **stats}
        except (ValueError, TypeError, OverflowError) as error:
            return {"valid": False, "ready_to_submit": False, "errors": [issue_detail(error)]}

    def agent_status(self, grant):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM submissions WHERE task=? ORDER BY at DESC", (grant["id"],))
            result = []
            for row in rows:
                receipt = self.receipt(row)
                if row["state"] == "needs_material" and row["decision"]:
                    receipt["material_requested"] = json.loads(row["decision"]).get("reason", "")
                if row["state"] == "ready" and row["decision"]:
                    decision = json.loads(row["decision"])
                    if decision.get("decision") == "withdraw_material":
                        receipt["material_withdrawn"] = {"reason":decision["reason"], "at":decision["at"]}
                result.append(receipt)
            return result

    def publication_choices(self, paper, body):
        share = paper.get("sharing", {})
        inherit = body.get("inherit_research", False)
        resources = list_of(body.get("reuse", []), 128, empty=True)
        if type(inherit) is not bool or not all(isinstance(item, str) for item in resources):
            raise ValueError("請核對研究及附件繼承設定。")
        if (inherit and not share.get("research")) or (resources and not inherit):
            raise ValueError("繼承需要作者同意與人工准入。")
        if set(resources) - set(share.get("artifacts", [])):
            raise ValueError("只能准入作者同意提供的可繼承附件。")
        snapshot = body.get("cloud_snapshot", False)
        if type(snapshot) is not bool:
            raise ValueError("請確認雲端快照的閱讀授權。")
        return {"inherit_research": inherit, "reuse": list(dict.fromkeys(resources)), "cloud_snapshot":snapshot}

    def human_record_card(self, row, account):
        paper = json.loads(row["body"])
        evaluation = json.loads(row["evaluation"]) if row["evaluation"] else {}
        decision = json.loads(row["decision"]) if row["decision"] else {}
        refs = []
        for ref in paper["solutions"]:
            solution = self.solutions.get(ref["solution_id"], str(ref["solution_revision"]))
            refs.append({**ref, "title": solution["title"] if solution else ref["solution_id"]})
        overview = paper.get("overview", {})
        card = {**self.receipt(row), "title": paper["title"], "owner": row["owner"],
                "area": paper["area"], "tags": paper["tags"], "solutions": refs,
                "finding": (overview.get("findings") or [""])[0][:330],
                "abstract": (overview.get("contribution") or paper["arm"]["abstract"])[:320],
                "counts": {"evidence": len(paper.get("evidence", [])), "claims": len(paper["claims"]),
                           "artifacts": len(paper["artifacts"])},
                "scores": [{k: layer[k] for k in ("id", "title", "score", "scored", "total")}
                           for layer in evaluation.get("layers", [])],
                "recommendation": evaluation.get("recommendation")}
        if account.role == "admin" and row["state"] in QUEUE:
            card["review_note"] = (decision.get("reason") or evaluation.get("summary") or "")[:180]
        return card

    def human_progress_v2(self, account):
        from h_progress import progress
        return progress(self, account)

    def human_progress(self, account):
        from research_progress import progress
        return progress(self, account)

    def human_records(self, account):
        result = super().human_records(account)
        with self.connect() as db:
            rows = db.execute("""SELECT g.id,g.title,g.created,g.expires,g.revoked,g.refs,g.local_resources,
                                     d.release AS development_release
                              FROM grants g LEFT JOIN agent_development_grants d ON d.task=g.id
                              LEFT JOIN hidden_connections h ON h.task=g.id
                              WHERE g.owner=? AND h.task IS NULL ORDER BY g.created DESC""", (account.username,))
            result["connections"] = [{**dict(row), "refs": json.loads(row["refs"]),
                                      "local_resources": bool(row["local_resources"]), "development_release": row["development_release"],
                                      **mode_context(*grant_context(db, row["id"]), origin="authorization")} for row in rows]
        own = [item for values in (result["queue"], result["admitted"], result["trash"])
               for item in values if item["owner"] == account.username]
        result["submissions"] = sorted(own, key=lambda record: record["submitted_at"], reverse=True)
        if account.role != "admin":
            result["queue"] = []
        from h_progress import ENGINEERING
        result["admitted"] = [{key:value for key,value in row.items() if key not in {"owner","task"}}
                              for row in result["admitted"]]
        for row in result["admitted"]:
            if row["id"] in ENGINEERING:
                row["engineering_sample"] = True
        return result

    def read_record(self, account, ident):
        record = super().read_record(account, ident)
        from research_progress import read_official_receipt
        if (receipt := read_official_receipt(self, ident)):
            record["verified_official_reference"] = receipt
        checks = (record["evaluation"] or {}).get("checks", [])
        from evaluation_supplements import load as supplemental_checks
        record["supplemental_checks"] = supplemental_checks(self.directory, ident, record["sha256"], record["srp"])
        if any(row.get("kind") == "kaggle" for row in checks):
            from research_verification_services import kaggle_updates
            registry = resource_registry(self.directory)
            record["kaggle_updates"] = kaggle_updates(registry.get("kaggle"), checks)
        with self.connect() as db:
            record["display_context"] = display_context(self, db, account, record["srp"])
            grant = db.execute("SELECT owner,title FROM grants WHERE id=?", (record["task"],)).fetchone()
            manager = grant["owner"] == account.username or account.role == "admin"
            if manager:
                direction = db.execute("""SELECT detail FROM audit WHERE task=? AND kind='connection_updated'
                                       AND at>=? ORDER BY at LIMIT 1""", (record["task"], record["submitted_at"])).fetchone()
                record["research_direction"] = json.loads(direction["detail"])["prior_title"] if direction else grant["title"]
            self.human_history(db, record, manager)
            if manager:
                record["material_withdrawals"] = [
                    detail for row in db.execute(
                        "SELECT detail FROM audit WHERE task=? AND kind='material_withdrawn' ORDER BY rowid DESC",
                        (record["task"],)) if (detail := json.loads(row["detail"])).get("revision") == ident
                ]
            if account.role == "admin":
                from e_reconsideration import history
                record["review_history"] = history(db, ident)
                record["kaggle_actions"] = [
                    {**detail, "at": row["at"]} for row in db.execute(
                        "SELECT detail,at FROM audit WHERE task=? AND kind='kaggle_action_finished' ORDER BY rowid DESC",
                        (record["task"],)) if (detail := json.loads(row["detail"])).get("revision") == ident
                ]
        if manager:
            record["submitted_by"] = grant["owner"]
        allowed = set((record["decision"] or {}).get("reuse", []))
        artifacts = record["srp"]["artifacts"]
        record["artifact_downloads"] = [item["id"] for item in artifacts if manager or (item["id"] in allowed and portable(item))]
        if not manager:
            record.pop("task")
            record["decision"] = {k:v for k,v in (record["decision"] or {}).items() if k in {"decision","knowledge","at"}}
            evaluation = record["evaluation"]
            if evaluation:
                record["evaluation"] = {k:v for k,v in evaluation.items() if k not in {"session","model_usage"}}
        return record


    def begin_reconsideration(self, account, ident, request):
        from e_reconsideration import begin
        return begin(self, account, ident, request)

    def finish_reconsideration(self, ident, review_id, result, *, failed=False):
        from e_reconsideration import finish
        finish(self, ident, review_id, result, failed=failed)

    def refresh_kaggle(self, account, ident, check_id, *, retry=False):
        if account.role != "admin":
            raise PermissionError("需要人類評審權限。")
        record = self.read_record(account, ident)
        if record["state"] not in {"ready", "needs_material", "admitted"}:
            raise LookupError("目前研究版本無法進行官方評分。請先檢查治理狀態。")
        from research_verification import linked_artifacts
        from research_verification_services import Services
        paper = record["srp"]
        spec = next((row for row in checked_specs(paper)
                     if "recipe:" + row["id"] == check_id and row["kind"] == "kaggle"), None)
        check = next((row for row in (record["evaluation"] or {}).get("checks", [])
                      if row["id"] == check_id and row.get("kind") == "kaggle"), None)
        if not spec or not check:
            raise LookupError("找不到由研究員指定、並經 E 接收的正式候選。")
        claim = next(item for item in paper["claims"] if item["id"] == spec["claim"])
        artifact = next(item for item in paper["artifacts"] if item["id"] == spec["artifact"])
        if (check.get("artifact") != artifact["id"] or check.get("sha256") != artifact["sha256"] or
                check.get("claim") != claim["id"] or artifact["id"] not in linked_artifacts(paper, claim) or
                artifact["kind"] != "predictions" or not artifact["name"].lower().endswith(".csv")):
            raise ValueError("原核驗回執與封存候選不符，無法送出。")
        event = {"revision": ident, "check": check_id, "sha256": artifact["sha256"],
                 "actor": account.username, "operation": "retry" if retry else "lookup"}
        with self.connect() as db:
            self.event(db, record["task"], "kaggle_action_started", event)
        try:
            policy = resource_registry(self.directory).get("kaggle")
            path = self.blobs / artifact["sha256"]
            if not path.is_file() or path.stat().st_size != artifact["bytes"]:
                raise ValueError("封存候選已不存在或大小不一致，無法送出。")
            result = Services.kaggle(policy, paper, ident, artifact, path, check["claim"], refresh_only=not retry)
        except (OSError, ValueError) as error:
            with self.connect() as db:
                self.event(db, record["task"], "kaggle_action_finished",
                           {**event, "outcome":"invalid_candidate", "reason":str(error) if isinstance(error, ValueError)
                                                                   else "無法讀取官方評分設定或封存候選。"})
            if isinstance(error, ValueError):
                raise
            raise RuntimeError("無法讀取官方評分設定或封存候選。") from error
        reply = {key: result[key] for key in ("status", "outcome", "reason")}
        official = result.get("official", {})
        with self.connect() as db:
            self.event(db, record["task"], "kaggle_action_finished",
                       {**event, **reply, "official": {key:official[key] for key in ("id", "private", "public", "state") if key in official}})
        return reply

    def human_history(self, db, record, manager):
        task = record["task"]
        prior = record["srp"].get("supersedes")
        versions = []
        for row in db.execute("SELECT * FROM submissions WHERE task=? ORDER BY at DESC", (task,)):
            if row["id"] == record["id"] or (not manager and row["state"] != "admitted"):
                continue
            paper = json.loads(row["body"])
            if row["id"] == prior or paper.get("supersedes") == record["id"]:
                versions.append({"id": row["id"], "title": paper["title"], "state": row["state"], "at": row["at"],
                                 "relation": "prior" if row["id"] == prior else "later"})
        record["versions"] = versions
        if not manager:
            return
        events = db.execute("""SELECT kind,detail,at FROM audit WHERE task=? AND kind IN
                            ('connection_created','submission_received','evaluation_started','evaluation_finished','human_decision','material_requested',
                            'material_withdrawn','reconsideration_started','reconsideration_finished','kaggle_action_finished')
                            ORDER BY at""", (task,))
        record["history"] = []
        for event in events:
            detail = json.loads(event["detail"])
            if event["kind"] == "connection_created" or detail.get("revision") == record["id"]:
                record["history"].append({"kind": event["kind"], "at": event["at"]})
        receipt_hashes = {artifact["sha256"]: artifact["id"] for artifact in record["srp"]["artifacts"]}
        reads = db.execute("""SELECT kind,detail,at FROM audit WHERE task=? AND at<=? AND kind IN
                           ('solution_read','resource_read','artifact_received') ORDER BY at DESC LIMIT 80""",
                           (task, record["submitted_at"]))
        record["activity"] = []
        for event in reads:
            detail = json.loads(event["detail"])
            if event["kind"] == "artifact_received":
                item = receipt_hashes.get(detail.get("sha256"))
                if item:
                    record["activity"].append({"kind": event["kind"], "at": event["at"], "item": item})
            else:
                item = detail.get("solution_id") or detail.get("id")
                if item:
                    record["activity"].append({"kind": event["kind"], "at": event["at"], "item": item})

    def approved(self, grant):
        return self.inherited(grant, knowledge_only=True)

    def inherited(self, grant, *, knowledge_only=False, revision=None, development=False):
        refs = {(ref["solution_id"], ref["solution_revision"]) for ref in json.loads(grant["refs"])}
        result = []
        where = "WHERE state='admitted' AND decision IS NOT NULL"
        if revision:
            where += " AND id=?"
        with self.connect() as db:
            rows = db.execute("SELECT id,body,decision FROM submissions " + where + " ORDER BY at DESC",
                              (revision,) if revision else ())
            for row in rows:
                paper = json.loads(row["body"])
                decision = json.loads(row["decision"])
                required = {(ref["solution_id"], ref["solution_revision"]) for ref in paper["solutions"]}
                if not required <= refs:
                    continue
                claims = [claim for claim in paper["claims"] if claim["id"] in decision["knowledge"]]
                record = {"revision":row["id"], "title":paper["title"], "solutions":paper["solutions"], "claims":claims,
                          **submission_context(db, row["id"])}
                if knowledge_only:
                    if claims:
                        result.append(record)
                elif decision.get("inherit_research") and paper.get("sharing", {}).get("research"):
                    assets = [asset for asset in paper["artifacts"] if asset["id"] in decision.get("reuse", []) and portable(asset)]
                    result.append({**record, "arm":paper["arm"], "changes":paper["changes"], "artifacts":assets})
                if len(result) == 30:
                    break
        if development and not knowledge_only:
            _, _, entries = self.development_assets(grant)
            by_revision = {item["revision"]: item for item in result}
            for entry in entries:
                source = entry.get("source")
                if not source or (revision and source["revision"] != revision):
                    continue
                details = by_revision.get(source["revision"])
                if details is None:
                    if len(result) >= 30:
                        continue
                    details = {"revision": source["revision"], "title": source["title"], "artifacts": []}
                    result.append(details)
                    by_revision[source["revision"]] = details
                asset = {**entry, "release_id": entry["id"], "id": source["artifact"]}
                existing = details["artifacts"]
                if not any(x.get("id") == asset["id"] for x in existing):
                    existing.append(asset)
        return result

    def inheritance_file(self, grant, revision, artifact, *, development=False):
        records = self.inherited(grant, revision=revision, development=development)
        if not revision or not records:
            raise LookupError("找不到這份可繼承研究。")
        item = next((asset for asset in records[0]["artifacts"] if asset["id"] == artifact), None)
        if not item:
            raise LookupError("找不到這項授權附件。")
        if "release_id" in item:
            root, _, entries = self.development_assets(grant)
            return get_file(root, entries, item["release_id"], item["version"])
        return self.blobs / item["sha256"], item["name"]
