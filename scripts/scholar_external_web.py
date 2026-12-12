"""HTTP adapter for the local Scholar exchange and human evaluation queue."""
import json
import logging
from pathlib import Path
from shutil import copyfileobj
from urllib.parse import parse_qs, urlencode, urlsplit

from scholar_external import format_contract
from scholar_guidance import START, extend_contract, material
from scholar_paper_details import PaperIssue
from remote_development import get_file


class ExternalRoutes:
    def external_route(self):
        raw = urlsplit(self.path)
        path = raw.path.rstrip("/")
        if not (path.startswith("/api/s/") or path.startswith("/api/h/research/")):
            return False
        store = self.server.external
        if store is None:
            self.send_error(404)
            return True
        try:
            query = parse_qs(raw.query, keep_blank_values=True, max_num_fields=6)
            if path.startswith("/api/s/") and query.keys() & {"token", "access_token", "authorization", "key"}:
                raise ValueError("請在 Authorization 標頭傳送連線憑證。")
            def value(key):
                return query.get(key, [""])[0]
            if path.startswith("/api/h/research/"):
                self.human_research_route(store, path, value)
            elif path == "/api/s/connect" and self.command == "GET" and not self.headers.get("Authorization"):
                invitation = {"format": "alphaquant.agent-invitation.v1", "method": "GET",
                              "description": "Keep the invitation fragment private. Send it as Authorization: Bearer TOKEN to this URL without the fragment. Then open /api/s/contract."}
                if hasattr(store, "guidance"):
                    invitation["description"] = "取原 URL 的 # 片段當成 Bearer 憑證，重送不含 # 片段的 GET。成功後持同一授權讀 onboarding，再按需取資源與契約。勿把憑證寫入稿件或日誌。"
                    invitation["next"] = START["onboarding"]
                self.send_json(invitation)
            else:
                if self.headers.get("Origin") and not self.browser_origin():
                    raise PermissionError("請使用已授權的同站科研客戶端。")
                auth = self.headers.get_all("Authorization", [])
                if len(auth) != 1:
                    raise PermissionError("需要有效的 Agent 連線。")
                grant = store.authenticate(auth[0])
                if grant["local_resources"]:
                    if getattr(self, "external_agent", lambda: False)():
                        raise PermissionError("此授權限於本機服務。")
                    has_admin = getattr(getattr(self.server, "human_login", None), "has_admin", None)
                    if has_admin and not has_admin(grant["owner"]):
                        raise PermissionError("授權者的管理權限已失效。")
                self.agent_research_route(store, grant, path, value)
        except PermissionError as error:
            self.send_json({"error": str(error)}, status=403)
        except LookupError as error:
            self.send_json({"error": str(error)}, status=404)
        except OverflowError as error:
            self.send_json({"error": str(error)}, status=413)
        except RuntimeError as error:
            self.send_json({"error": str(error)}, status=409)
        except TimeoutError:
            self.send_json({"error": "讀取逾時。可重新提交未完成的附件。"}, status=408)
        except PaperIssue as error:
            if path in {"/api/h/research/connections", "/api/h/research/connections/update"}:
                logging.getLogger("alphaquant.invitation").warning("Rejected invitation: path=%s status=400 field=%s", path, error.detail["field"])
            self.send_json({"error": str(error), "errors": [error.detail]}, status=400)
        except (ValueError, TypeError) as error:
            self.send_json({"error": str(error)}, status=400)
        return True

    def exchange_json(self, limit):
        if self.headers.get("Transfer-Encoding") or self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
            raise ValueError("需要具有 Content-Length 的 JSON。")
        length = int(self.headers.get("Content-Length", "0"))
        if not 1 <= length <= limit:
            raise OverflowError("文件超過此入口的大小限制。")
        self.connection.settimeout(30)
        return json.loads(self.rfile.read(length), parse_constant=lambda _: reject_number())

    def human_record(self, store, account, identity):
        record = store.read_record(account, identity)
        if (getattr(self, "external_agent", lambda: False)() and account.role == "admin"
                and record.get("submitted_by") != account.username):
            # Azure administrators may govern other papers; local-only artifacts do not become downloadable.
            from scholar_formal import portable
            allowed = set((record.get("decision") or {}).get("reuse", [])) if record["state"] == "admitted" else set()
            record["artifact_downloads"] = [item["id"] for item in record["srp"]["artifacts"]
                                            if item["id"] in allowed and portable(item)]
        return record

    def human_research_route(self, store, path, value):
        account = self.human_identity()
        if not account or not self.browser_origin(required=self.command != "GET"):
            raise PermissionError("請先登入人類研究空間。")
        if path == "/api/h/research/members":
            if getattr(self, "external_agent", lambda: False)() or account.role != "admin":
                raise PermissionError("只有本機管理者可以管理成員。")
            if self.command == "GET":
                return self.send_json(self.server.human_login.members(account))
            if self.command == "POST":
                body = self.exchange_json(24 * 1024)
                if not isinstance(body, dict) or set(body) != {"changes"}:
                    raise ValueError("請核對權限變更資料。")
                return self.send_json(self.server.human_login.change_members(account, body["changes"]))
        if self.command == "GET":
            if path == "/api/h/research/development":
                if account.role != "admin":
                    raise PermissionError("已發佈的開發資源限管理者下載。")
                from remote_development import catalog
                root, entries = catalog(store.directory, account.username, getattr(store, "development_source", None))
                if not value("id") and not value("version"):
                    return self.send_json({"files": entries})
                asset, name = get_file(root, entries, value("id"), value("version"))
                return self.external_file(asset, name)
            if path == "/api/h/research/records":
                records = store.human_records(account)
                if hasattr(store, "development_options"):
                    try:
                        records["development_options"] = store.development_options(account)
                    except RuntimeError as error:
                        records["development_options"] = []
                        records["development_error"] = str(error)
                return self.send_json(records)
            if path == "/api/h/research/progress-v2" and hasattr(store, "human_progress_v2"):
                return self.send_json(store.human_progress_v2(account))
            if path == "/api/h/research/research-evolution" and hasattr(store, "human_progress_v2"):
                from research_evolution import research_evolution
                return self.send_json(research_evolution(store, account))
            if path == "/api/h/research/progress" and hasattr(store, "human_progress"):
                return self.send_json(store.human_progress(account))
            if path == "/api/h/research/record":
                return self.send_json(self.human_record(store, account, value("id")))
            if path == "/api/h/research/rubric":
                if getattr(self, "external_agent", lambda: False)() and account.role != "admin":
                    raise PermissionError("需要人類評審權限。")
                return self.send_review((Path(__file__).parents[1] / "config/evaluation/extension-v1/rubric.json").read_bytes(), "application/json")
            if path == "/api/h/research/guidance" and hasattr(store, "guidance"):
                return self.send_json(store.guidance(mode=value("mode") or "exploration"))
            if path == "/api/h/research/artifact":
                research = self.human_record(store, account, value("id"))
                artifact = next((a for a in research["srp"]["artifacts"] if a["id"] == value("artifact")), None)
                if not artifact or ("artifact_downloads" in research and artifact["id"] not in research["artifact_downloads"]):
                    raise LookupError("找不到此研究附件。")
                return self.external_file(store.blobs / artifact["sha256"], artifact["name"])
        if self.command == "POST":
            body = self.exchange_json(48 * 1024)
            if path == "/api/h/research/connections":
                result = store.create(account, body)
                if hasattr(self, "invitation_url"):
                    result["invitation_url"] = self.invitation_url(result, body.get("local_resources", False))
                    del result["token"]
                return self.send_json(result, status=201)
            actions = {"/api/h/research/connections/update": "update",
                       "/api/h/research/connections/rotate": "rotate",
                       "/api/h/research/connections/hide": "hide"}
            if path in actions and hasattr(store, "connection_action"):
                result = store.connection_action(account, actions[path], body)
                if "token" in result:
                    result["invitation_url"] = self.invitation_url(result, result.pop("local_resources"))
                    del result["token"]
                return self.send_json(result)
            if path == "/api/h/research/revoke" and isinstance(body, dict):
                return self.send_json(store.revoke(account, body.get("id")))
            if path == "/api/h/research/decision":
                return self.send_json(store.set_decision(account, value("id"), body))
            if path == "/api/h/research/kaggle-refresh" and hasattr(store,"refresh_kaggle"):
                return self.send_json(store.refresh_kaggle(account, value("id"), value("check")))
            if path == "/api/h/research/kaggle-retry" and hasattr(store, "refresh_kaggle"):
                return self.send_json(store.refresh_kaggle(account, value("id"), value("check"), retry=True))
            if path == "/api/h/research/reconsider" and hasattr(store, "begin_reconsideration"):
                if account.role != "admin":
                    raise PermissionError("需要人類評審權限。")
                revision = value("id")
                self.server.start_evaluation(revision, reconsideration=(account, body))
                return self.send_json({"id": revision, "review_state": "running"}, status=202)
            if path == "/api/h/research/evaluate":
                if account.role != "admin":
                    raise PermissionError("需要人類評審權限。")
                revision = value("id")
                self.server.start_evaluation(revision)
                return self.send_json({"id": revision, "state": "reviewing"}, status=202)
        self.send_error(404)

    def agent_development_scope(self, store, grant):
        scope = store.development_scope(grant)
        has_admin = getattr(getattr(self.server, "human_login", None), "has_admin", None)
        return scope if scope and has_admin and has_admin(grant["owner"]) else ""

    def agent_research_route(self, store, grant, path, value):
        if self.command == "GET":
            if path in {"/api/s/connect", "/api/s/discover"}:
                result = store.discover(grant)
                if hasattr(self, "origin"):
                    result["base_url"] = self.origin()
                    result["routes"]["inheritance"] = "GET /api/s/inheritance"
                    result["routes"]["inherited_artifact"] = "GET /api/s/inheritance/artifact?revision=...&artifact=..."
                if hasattr(store, "guidance"):
                    result["routes"].update(START)
                if hasattr(store, "development_scope") and self.agent_development_scope(store, grant):
                    result["resource_scope"] = "development"
                    result["routes"]["development"] = "GET /api/s/development"
                return self.send_json(result)
            if path == "/api/s/development" and hasattr(store, "development_assets"):
                if not self.agent_development_scope(store, grant):
                    raise PermissionError("此邀請沒有核准的 Agent 開發資源權限。")
                root, release, entries = store.development_assets(grant)
                if value("id") or value("version"):
                    file, name = get_file(root, entries, value("id"), value("version"))
                    return self.external_file(file, name)
                for entry in entries:
                    query = urlencode({"id": entry["id"], "version": entry["version"]})
                    entry["url"] = self.origin() + "/api/s/development?" + query
                return self.send_json({"release": release, "files": entries})
            if hasattr(store, "guidance"):
                if path == "/api/s/onboarding":
                    guide = store.guidance(grant)
                    if self.agent_development_scope(store, grant):
                        guide["routes"]["development"] = "GET /api/s/development"
                        guide["development"] = "先讀開發資源清單及規約，以 Bearer 下載釘選版本並核對 SHA-256。"
                    return self.send_json(guide)
                if path == "/api/s/tools":
                    return self.send_json({"tools": material("tools")})
                if path == "/api/s/authoring":
                    item = {"schema": "evidence.schema", "example": "submission-example"}.get(value("item"))
                    if not item:
                        raise LookupError("可請求 item=schema 或 item=example。")
                    return self.send_json(material(item))
            if path == "/api/s/solution":
                result = store.solution(grant, value("id"), value("revision"))
                if hasattr(store, "guidance") and value("piece"):
                    piece = next((p for p in result["pieces"] if p["id"] == value("piece")), None)
                    if not piece:
                        raise LookupError("找不到這塊拼圖。")
                    return self.send_json({"ref": result["ref"], "piece": piece})
                if hasattr(self, "origin"):
                    for demo in result["demonstrations"]:
                        for resource in demo["resources"]:
                            if resource["available"]:
                                query = urlencode({"id": demo["id"], "revision": demo["revision"],
                                                   "resource": resource["id"]})
                                resource["url"] = self.origin() + "/api/s/resource?" + query
                return self.send_json(result)
            if path == "/api/s/resource":
                if value("resource") == "published-guide" and hasattr(store, "published_guide"):
                    return self.send_json(store.published_guide(grant, value("id"), value("revision")))
                resource = store.resource(grant, value("id"), value("revision"), value("resource"))
                return self.external_file(resource, resource.name)
            if path == "/api/s/knowledge":
                return self.send_json(store.approved(grant))
            if path == "/api/s/contract":
                contract = format_contract()
                if hasattr(store, "inherited"):
                    target = contract["types"]["submit"]["srp"]
                    target["sharing"] = {"research": False, "artifacts": []}
                    contract["instructions"].append("分享選填。核准的程式與文件可繼承。資料、模型與逐筆預測需另有資源發佈核准、開發授權及版本釘選，Holdout 和官方提交檔維持隔離。")
                if hasattr(store, "guidance"):
                    extend_contract(contract)
                    contract["research_context"] = store.mode_for_grant(grant)
                return self.send_json(contract)
            if path == "/api/s/inheritance" and hasattr(store, "inherited"):
                development = bool(self.agent_development_scope(store, grant))
                records = store.inherited(grant, revision=value("revision") or None, development=development)
                for record in records:
                    for item in record["artifacts"]:
                        query = urlencode({"revision": record["revision"], "artifact": item["id"]})
                        item["url"] = self.origin() + "/api/s/inheritance/artifact?" + query
                return self.send_json(records)
            if path == "/api/s/inheritance/artifact" and hasattr(store, "inheritance_file"):
                development = bool(self.agent_development_scope(store, grant))
                file, name = store.inheritance_file(grant, value("revision"), value("artifact"), development=development)
                return self.external_file(file, name)
            if path == "/api/s/submissions":
                return self.send_json(store.agent_status(grant))
        if self.command == "POST":
            if path == "/api/s/validate" and hasattr(store, "validate_draft"):
                return self.send_json(store.validate_draft(grant, self.exchange_json(768 * 1024)))
            if path == "/api/s/preflight":
                return self.send_json(store.preflight(grant, self.exchange_json(48 * 1024)))
            if path == "/api/s/submissions":
                return self.send_json(store.submit(grant, self.exchange_json(768 * 1024)), status=201)
        if self.command == "PUT" and path.startswith("/api/s/artifacts/"):
            if self.headers.get("Transfer-Encoding") or self.headers.get("Content-Type") != "application/octet-stream":
                raise ValueError("請直接上傳固定大小的檔案。")
            length = int(self.headers.get("Content-Length", "0"))
            self.connection.settimeout(60)
            return self.send_json(store.upload(grant, path.rsplit("/", 1)[1], length, self.rfile), status=201)
        self.send_error(404)

    def external_file(self, path, name):
        if not path.is_file():
            raise LookupError("找不到附件實體。")
        with path.open("rb") as handle:
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(path.stat().st_size))
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            copyfileobj(handle, self.wfile, 2 ** 20)


def reject_number():
    raise ValueError("請用有限數值。")
