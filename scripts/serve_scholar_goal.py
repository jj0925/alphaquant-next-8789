"""Loopback-only research library and authenticated Scholar reader."""
import argparse
from contextlib import ExitStack
from threading import BoundedSemaphore, Thread
import hmac
from http.server import ThreadingHTTPServer
import json
import os
import re
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from h_login import HumanLogin
from h_visibility import LEDGER_NAME, ResearchVisibility
from me_memory import sha_file
from m_solution_catalog import SolutionCatalog
from m_demonstrations import Demonstrations
from me_web import WebReview, copy_review_databases
from r2_query import wire
from run_scholar_goal import PRIVATE,PRINCIPAL,research_cases
from serve_scholar_review import VERSION24, VERSION25, ReviewHandler,read_view
from srp_v023 import VERSION
from scholar_external import ExternalScholar, GIB
from scholar_external_web import ExternalRoutes

LABELS=("問題與目標","資料與表徵","方法與建模","評估與驗證","發現與解釋","決策與應用")


DEEP_CASES = {
    "01-prediction": "預測比較",
    "02-data": "資料覆蓋率",
    "03-verification": "獨立驗證的退回草稿與研究紀錄",
    "04-method-note": "方法研究",
    "05-figure-check": "證據圖表",
    "06-reproduction": "重現性研究",
}
DEEP_PRINCIPAL = ("scholar-deep-external", "authorized-local-agent")
H_ACCOUNT_FIELDS = {
    "/api/h/session": {"username", "password"},
    "/api/h/register": {"username", "password"},
    "/api/h/setup": {"username", "password", "bootstrap_code"},
    "/api/h/reading": {"username", "enabled"},
}


class MatrixReader(ExternalRoutes, ReviewHandler):
    def browser_origin(self, *, required=False):
        origin = self.headers.get("Origin")
        if origin is None:
            return not required
        return origin == f"http://127.0.0.1:{self.server.server_port}"

    def human_identity(self):
        if self.server.human_login and self.browser_origin():
            if not hasattr(self, "_human_identity"):
                self._human_identity = self.server.human_login.identity(self.headers.get("X-AlphaQuant-Session"))
            return self._human_identity
        return None

    def can_read_private(self):
        account = self.human_identity()
        return account.private_read if account else super().authorized()

    def authorized(self):
        if self.command == "GET" and self.server.server_port == 8769 and self.server.me_review is not None:
            return True
        return bool(self.human_identity() or super().authorized())

    def case_name(self):
        return parse_qs(urlsplit(self.path).query).get("case", [""])[0]

    def revision_payload(self):
        name = self.case_name()
        if name:
            return self.server.cases.get(name)
        visibility = self.server.visibility
        trashed = visibility.hidden()[0] if visibility else set()
        account = self.human_identity()
        private = account.private_read if account else super().authorized()
        can_manage = account.role == "admin" if account else private
        active, trash = [], []
        restricted = {"research": 0, "trash": 0, "unsealed": 0}
        for study in self.server.library:
            research = study["research"]
            in_trash = bool(research and research["revision_id"] in trashed)
            if study["case"] in self.server.deep_cases and not private:
                if in_trash:
                    restricted["trash"] += 1
                elif research:
                    restricted["research"] += 1
                elif study["status"] == "trace":
                    restricted["unsealed"] += 1
                continue
            (trash if in_trash else active).append(study)
        return wire({
            "library": True, "matrix_only": True, "studies": active, "trashed": trash,
            "me": bool(self.server.me_review), "visibility_controls": bool(visibility and self.server.operator_key and can_manage),
            "protected_archive": bool(self.server.deep_cases and not private),
            "trash_count": len(trash) + restricted["trash"], "restricted": restricted,
        }).encode("utf-8")

    def send_json(self, body, status=200):
        self.send_review(wire(body).encode("utf-8"), "application/json", status=status)

    def do_GET(self):
        path = urlsplit(self.path)
        if not self.valid_host():
            return self.send_error(403)
        if self.external_route():
            return
        if path.path == "/api/h/session" and self.server.human_login:
            account = self.human_identity()
            return self.send_json({
                **(account.public() if account else {"role": None}),
                "setup_available": not account and self.server.human_login.setup_available(),
            })
        if not path.path.startswith("/api/me/"):
            private = ((path.path == "/api/revision" and self.case_name() in self.server.deep_cases)
                       or (path.path.startswith("/api/artifact/")
                           and path.path.removeprefix("/api/artifact/") in self.server.deep_artifacts))
            if private and not self.can_read_private():
                return self.send_json({"error": "此研究需要私人閱讀權限。"}, status=403)
            return super().do_GET()
        catalog_read = path.path in {"/api/me/solutions", "/api/me/solution", "/api/me/demonstrations"}
        if not catalog_read and not self.authorized():
            return self.send_error(403)
        review = self.server.me_review
        if review is None:
            return self.send_error(404)
        try:
            params = parse_qs(path.query, max_num_fields=6)
        except ValueError:
            return self.send_error(400)
        if path.path == "/api/me/demonstrations":
            identity = params.get("id", [""])[0]
            revision = params.get("revision", [""])[0]
            if not revision.isdigit() or len(revision) > 9:
                return self.send_error(400)
            local = bool(self.human_identity() and self.human_identity().private_read)
            demos = self.server.demonstrations
            return self.send_json([demos.projection(demo, local=local) for demo in demos.demos.values()
                                   if demo["parent"] == {"solution_id": identity, "solution_revision": int(revision)}])
        if path.path == "/api/me/demonstration/resource":
            account = self.human_identity()
            if not account or not account.private_read:
                return self.send_error(403)
            try:
                resource = self.server.demonstrations.resource(*(params.get(k, [""])[0] for k in ("id", "revision", "resource")))
            except PermissionError:
                return self.send_error(403)
            except LookupError:
                return self.send_error(404)
            return self.external_file(resource, resource.name)
        if path.path == "/api/me/solutions":
            return self.send_json(self.server.solution_catalog.index)
        if path.path == "/api/me/solution":
            solution = self.server.solution_catalog.get(params.get("id", [""])[0],
                                                       params.get("revision", [""])[0])
            if solution is None:
                return self.send_json({"error": "此方案或版本尚未收錄。"}, status=404)
            return self.send_json(solution)
        if path.path == "/api/me/memory":
            try:
                return self.send_json(review.memory(params.get("q", [""])[0],
                                                    {key: params[key] for key in ("table", "grain") if key in params}))
            except ValueError:
                return self.send_json({"error": "查詢需在 500 字內。"}, status=400)
        if path.path == "/api/me/evolution":
            return self.send_json(review.evolution(self.server.studies))
        if path.path == "/api/me/case":
            record = review.case(params.get("case", [""])[0])
            if record is not None:
                return self.send_json(record)
        return self.send_error(404)

    def read_json_request(self):
        length = int(self.headers.get("Content-Length", 0))
        if not 1 <= length <= 8192 or self.headers.get("Content-Type") != "application/json":
            raise ValueError("請確認送出的資料格式。")
        return json.loads(self.rfile.read(length))

    def human_action(self, path):
        if not self.browser_origin(required=True):
            return self.send_error(403)
        login = self.server.human_login
        token = self.headers.get("X-AlphaQuant-Session")
        if path == "/api/h/logout":
            login.revoke(token)
            return self.send_json({"role": None})
        if path == "/api/h/reading":
            account = self.human_identity()
            if not self.server.operator_key or account is None or account.role != "admin":
                return self.send_error(403)
        elif not login.allow_auth_attempt():
            return self.send_json({"error": "嘗試次數過多，請稍後再試。"}, status=429)
        try:
            request = self.read_json_request()
            if not isinstance(request, dict) or set(request) != H_ACCOUNT_FIELDS[path]:
                raise ValueError("請確認表單欄位。")
            if path == "/api/h/reading":
                login.set_private_read(request["username"], request["enabled"])
                return self.send_json({"updated": True})
            if path == "/api/h/setup":
                if not isinstance(request["bootstrap_code"], str):
                    raise ValueError("請輸入首次設定憑證。")
                session = login.create_account(**request)
            elif path == "/api/h/register":
                session = login.create_account(**request)
            else:
                session = login.login(**request)
        except (ValueError, TypeError) as error:
            message = str(error) if isinstance(error, ValueError) and not isinstance(error, json.JSONDecodeError) else "請確認表單欄位。"
            return self.send_json({"error": message}, status=400)
        except PermissionError as error:
            return self.send_json({"error": str(error)}, status=403)
        except FileExistsError as error:
            return self.send_json({"error": str(error)}, status=409)
        except LookupError as error:
            return self.send_json({"error": str(error)}, status=404)
        if session is None:
            return self.send_json({"error": "帳號或密碼有誤。"}, status=403)
        login.revoke(token)
        return self.send_json(session, status=200 if path == "/api/h/session" else 201)

    def do_POST(self):
        if not self.valid_host():
            return self.send_error(403)
        if self.external_route():
            return
        path = urlsplit(self.path).path
        if self.server.human_login and (path in H_ACCOUNT_FIELDS or path == "/api/h/logout"):
            return self.human_action(path)
        account = self.human_identity()
        if account is not None:
            if account.role != "admin" or not self.browser_origin(required=True):
                return self.send_error(403)
        elif not super().authorized():
            return self.send_error(403)
        if path not in {"/api/me/decision", "/api/me/visibility"} or self.server.me_review is None:
            return self.send_error(404)
        if path == "/api/me/visibility" and self.server.visibility is None:
            return self.send_error(404)
        operator = self.headers.get("X-Review-Operator", "").encode("utf-8")
        if not self.server.operator_key or (
            account is None and not hmac.compare_digest(operator, self.server.operator_key.encode("ascii"))
        ):
            return self.send_error(403)
        actor = "h:" + account.username if account else self.server.actor
        try:
            request = self.read_json_request()
            if path == "/api/me/visibility":
                if (not isinstance(request, dict) or set(request) != {"submission_id", "trashed"}
                        or not isinstance(request["submission_id"], str) or type(request["trashed"]) is not bool):
                    raise ValueError("Invalid visibility action")
                return self.send_json(self.server.visibility.set_trashed(
                    request["submission_id"], request["trashed"], actor))
            outcome = self.server.me_review.decide(request, actor)
        except PermissionError:
            return self.send_json({"error": "這份研究的證據狀態仍需覆核。"}, status=403)
        except RuntimeError:
            return self.send_json({"error": "已有較新的決定，請重新開啟審查。"}, status=409)
        except (TypeError, ValueError):
            message = "請確認研究及垃圾桶操作。" if path == "/api/me/visibility" else "請確認研究版本與審查理由。"
            return self.send_json({"error": message}, status=400)
        return self.send_json(outcome, status=201)

    def do_PUT(self):
        if not self.valid_host():
            return self.send_error(403)
        if not self.external_route():
            return self.send_error(404)


def evaluation_launcher(store, development=None):
    from evaluate_external_research import evaluate
    slot = BoundedSemaphore(1)

    def launch(revision, *, reconsideration=None):
        if not slot.acquire(blocking=False):
            raise RuntimeError("有一份評估正在執行。可稍後啟動。")
        try:
            paper, context = (store.begin_reconsideration(reconsideration[0], revision, reconsideration[1])
                              if reconsideration else (store.begin_evaluation(revision), None))
        except Exception:
            slot.release()
            raise

        def work():
            try:
                evaluate(store, revision, paper, trusted_development=development, reconsideration=context)
            finally:
                slot.release()
        try:
            Thread(target=work, daemon=True, name="independent-evaluation").start()
        except RuntimeError:
            failure = {"summary":"無法啟動評估工作。請稍後再試。"}
            try:
                if context:
                    store.finish_reconsideration(revision, context["id"], failure, failed=True)
                else:
                    store.finish_evaluation(revision, failure, failed=True)
            finally:
                slot.release()
            raise

    return launch


def research_card(view):
    content=view["content"]
    if not content:
        return None
    overview=content.get("overview",{})
    position=overview.get("positioning",{})
    details=overview.get("content",{})
    contribution=content.get("contribution",{})
    contribution_summary=contribution.get("summary")
    summary=details.get("summary") or contribution_summary
    return {"research_id":view["research"],"revision_id":view["submission"],
            "title":content.get("title"),
            "area":position.get("primary_area"),
            "primary_tag":contribution.get("primary"),
            "secondary_tags":contribution.get("secondary") or [],
            "summary":summary,
            "contribution":contribution_summary if contribution_summary!=summary else None,
            "type":details.get("deliverable_type"),
            "review_status":view.get("review"),
            "publication_status":view.get("publication"),
            "evidence_count":len(view["evidence"].get("evidence",{})),
            "artifact_count":len(view["artifacts"])}


def inventory(archive=PRIVATE, database=None):
    matrix,supplements=research_cases()
    entries,cases,artifacts=[],{},{}
    database=database or archive/"workspace.sqlite3"
    labels=LABELS + ("資料與表徵 · Luna 補測","評估與驗證 · Luna 補測")
    for case,label in zip(matrix | supplements,labels):
        folder=archive/case
        run_file=folder/"run.json"
        run=json.loads(run_file.read_bytes()) if run_file.exists() else None
        status="waiting"
        if run:
            status="running"
            if "closed_at" in run:
                cases[case]=read_view(folder,PRINCIPAL,VERSION,artifacts=artifacts,database=database)
                status="sealed" if run["submission_id"] else "trace"
        research=research_card(cases[case]) if status=="sealed" else None
        entries.append({"case":case,"label":label,"status":status,"research":research})
    return entries,cases,artifacts


def deep_inventory(archive, database):
    entries, cases, artifacts = [], {}, {}
    for name, label in DEEP_CASES.items():
        folder = archive / name
        state = json.loads((folder / "run.json").read_bytes())
        if "closed_at" not in state:
            raise ValueError(f"Deep Session is still running: {name}")
        case = "deep-" + name
        view = read_view(folder, DEEP_PRINCIPAL, VERSION24, artifacts=artifacts, database=database)
        cases[case] = view
        entries.append({"case": case, "label": label, "status": "sealed" if view["submission"] else "trace",
                        "research": research_card(view)})
    return entries, cases, artifacts


def trial_inventory(archive, scratch):
    entries, cases, artifacts, revisions = [], {}, {}, {}
    for state in sorted(archive.glob("*/research/run.json")):
        run = json.loads(state.read_bytes())
        if "closed_at" not in run:
            continue
        name = state.parent.parent.name
        if not re.fullmatch(r"[a-z][a-z0-9-]{1,60}", name) or run["brief"]["case"] != name:
            raise ValueError("Invalid trial archive identity")
        target = scratch / name
        target.mkdir()
        database = copy_review_databases(state.parent.parent, target)
        view = read_view(state.parent, ("scholar-knowledge-v024",name), VERSION25, artifacts=artifacts, database=database)
        case = "knowledge-" + name
        cases[case] = view
        card = research_card(view)
        entries.append({"case":case,"label":run["brief"]["label"],"status":"sealed" if card else "trace","research":card})
        if card:
            submission = view["submission"]
            if submission in revisions:
                raise ValueError("Duplicate trial submission")
            revisions[submission] = sha_file(state.parent/"revision-v0.2.5.json")
    return entries, cases, artifacts, revisions


def archive_revisions(archive, cases, deep_archive, deep_cases):
    revisions = {}
    for root, prefix, version, entries in ((archive, "", VERSION, cases),
                                           (deep_archive, "deep-", VERSION24, deep_cases)):
        for case, view in entries.items():
            if view["submission"]:
                if view["submission"] in revisions:
                    raise ValueError("Duplicate Submission identity in the research archives")
                revision = root / case.removeprefix(prefix) / ("revision-" + version.removeprefix("srp.") + ".json")
                revisions[view["submission"]] = sha_file(revision)
    return revisions


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8769)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--deep-archive", type=Path)
    parser.add_argument("--trial-archive", type=Path)
    parser.add_argument("--me", nargs=3, type=Path, metavar=("BASELINE", "SNAPSHOT", "LEDGER"))
    parser.add_argument("--experiment", type=Path)
    parser.add_argument("--reference-experiment", type=Path)
    parser.add_argument("--entry-directory", type=Path)
    parser.add_argument("--operator", action="store_true")
    parser.add_argument("--human-login", action="store_true")
    parser.add_argument("--mother-root", type=Path)
    parser.add_argument("--official-receipt", type=Path)
    parser.add_argument("--demonstration-development", type=Path)
    parser.add_argument("--exchange", type=Path)
    parser.add_argument("--artifact-single-gib", type=float, default=2)
    parser.add_argument("--artifact-research-gib", type=float, default=5)
    parser.add_argument("--artifact-reserve-gib", type=float, default=2)
    args=parser.parse_args()
    if args.exchange and (not args.human_login or args.port not in {0, 8769}):
        parser.error("External exchange requires the 8769 human login.")
    if args.human_login and (not args.me or args.port not in {0, 8769}):
        parser.error("Human login is for the integrated 8769 reader and its staging port")
    if (args.archive or args.me or args.operator or args.experiment or args.reference_experiment) and not all((
        args.archive, args.me, args.entry_directory
    )):
        parser.error("M/E review needs the original archive, three M/E records and a private entry directory")
    if (args.deep_archive or args.trial_archive) and not args.me:
        parser.error("Private archives need the integrated local reader")
    if args.trial_archive and not args.deep_archive:
        parser.error("Load the review archive before adding new trials")
    for archive in (args.archive, args.deep_archive, args.trial_archive):
        if archive and (args.entry_directory.resolve().is_relative_to(archive.resolve())
                        or args.me[2].resolve().parent.is_relative_to(archive.resolve())):
            parser.error("Write locations must be outside the research archives")
    with ExitStack() as stack:
        database = None
        if args.archive:
            scratch = Path(stack.enter_context(TemporaryDirectory(prefix="alphaquant-me-review-")))
            database = copy_review_databases(args.archive, scratch)
        entries,cases,artifacts=inventory(args.archive or PRIVATE, database)
        deep_entries, deep_cases, deep_artifacts = [], {}, {}
        visibility = None
        if args.deep_archive:
            (scratch / "deep").mkdir()
            deep_db = copy_review_databases(args.deep_archive, scratch / "deep")
            deep_entries, deep_cases, deep_artifacts = deep_inventory(args.deep_archive, deep_db)
            if artifacts.keys() & deep_artifacts.keys() or cases.keys() & deep_cases.keys():
                raise ValueError("Research archives contain overlapping route or artifact identities")
            revisions = archive_revisions(args.archive, cases, args.deep_archive, deep_cases)
            if args.trial_archive:
                private_trials = scratch/"trials"
                private_trials.mkdir()
                trial_entries, trial_cases, trial_artifacts, trial_revisions = trial_inventory(args.trial_archive, private_trials)
                if (trial_cases.keys() & (cases.keys() | deep_cases.keys())
                        or trial_artifacts.keys() & (artifacts.keys() | deep_artifacts.keys())
                        or trial_revisions.keys() & revisions.keys()):
                    raise ValueError("Trial archive identity collides with an existing study")
                deep_entries.extend(trial_entries)
                deep_cases.update(trial_cases)
                deep_artifacts.update(trial_artifacts)
                revisions.update(trial_revisions)
            visibility = ResearchVisibility(args.me[2].parent / LEDGER_NAME)
            visibility.initialize(revisions)
        directory = args.entry_directory or PRIVATE
        directory.mkdir(exist_ok=True, parents=True)
        server = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", args.port), MatrixReader))
        server.artifacts = {**artifacts, **deep_artifacts}
        server.deep_artifacts = frozenset(deep_artifacts)
        server.deep_cases = frozenset(deep_cases)
        server.visibility = visibility
        server.library = entries + deep_entries
        server.key=secrets.token_urlsafe(24)
        server.studies = entries
        server.me_review = WebReview(*args.me, experiment=args.experiment, archive=args.archive,
                                    reference_experiment=args.reference_experiment,
                                    visibility=visibility) if args.me else None
        server.solution_catalog = SolutionCatalog() if args.me else None
        server.demonstrations = Demonstrations(server.solution_catalog,
            {"home-aloan-mother": args.mother_root} if args.mother_root else None,
            args.official_receipt, args.demonstration_development) if args.me else None
        server.external = ExternalScholar(args.exchange, server.solution_catalog, server.demonstrations,
            single=int(args.artifact_single_gib * GIB), per_research=int(args.artifact_research_gib * GIB),
            reserve=int(args.artifact_reserve_gib * GIB), recover=True) if args.exchange else None
        server.start_evaluation = evaluation_launcher(server.external, args.demonstration_development) if server.external else None
        server.operator_key = secrets.token_urlsafe(24) if args.operator else None
        server.actor = os.getlogin() if args.operator else None
        server.human_login = HumanLogin(directory, args.operator) if args.human_login else None
        server.cases = {case: wire({**result, "library": True, "case": case, "me": bool(args.me),
                                    "has_e_review": case not in deep_cases}).encode("utf-8")
                        for case, result in (cases | deep_cases).items()}
        (directory/"review-url.txt").write_text(f"http://127.0.0.1:{server.server_port}/#{server.key}",encoding="ascii")
        if args.operator:
            (directory/"review-operator.txt").write_text(server.operator_key, encoding="ascii")
        print("私人研究成果總覽已啟動。", flush=True)
        server.serve_forever()


if __name__=="__main__":
    main()
