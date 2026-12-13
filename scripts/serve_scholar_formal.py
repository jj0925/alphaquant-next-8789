"""Clean 8769 research service. Historical stores are not part of this process."""
import argparse
from http.cookies import CookieError, SimpleCookie
from http.server import ThreadingHTTPServer
import hmac
import json
from pathlib import Path
import re
import ssl
from urllib.parse import parse_qs, urlsplit

from cloud_edge import https_origin, mint, reading_cookie, secret
from h_formal_session import FormalHumanLogin
from h_login import HumanAccount, SESSION_LIFETIME
from m_demonstrations import Demonstrations
from m_solution_catalog import SolutionCatalog
from r2_query import wire
from research_verification import VERSION as CHECK_VERSION
from serve_scholar_goal import evaluation_launcher
from serve_scholar_review import ReviewHandler
from scholar_external import GIB
from scholar_external_web import ExternalRoutes
from scholar_formal import FormalScholar


COOKIE = "alphaquant_h"
CLOUD_ROUTES = frozenset({
    "/api/health", "/api/revision", "/api/h/session", "/api/h/register", "/api/h/logout",
    "/api/me/solutions", "/api/me/solution", "/api/me/demonstrations",
    "/api/h/research/records", "/api/h/research/progress", "/api/h/research/record", "/api/h/research/artifact", "/api/h/research/guidance",
    "/api/h/research/progress-v2", "/api/h/research/research-evolution",
    "/api/h/research/rubric", "/api/h/research/decision", "/api/h/research/evaluate",
    "/api/h/research/kaggle-refresh", "/api/h/research/kaggle-retry", "/api/h/research/reconsider", "/api/h/research/development",
    "/api/h/research/connections", "/api/h/research/revoke",
    "/api/h/research/connections/update", "/api/h/research/connections/rotate", "/api/h/research/connections/hide",
})
ACCOUNT_ROUTES = {
    "/api/h/session": {"username", "password"},
    "/api/h/register": {"username", "password"},
    "/api/h/setup": {"username", "password", "bootstrap_code"},
}


class FormalHTTPServer(ThreadingHTTPServer):
    # Parallel tabs and mobile clients request scripts and styles in bursts.
    request_queue_size = 64


class FormalReader(ExternalRoutes, ReviewHandler):
    static = {**ReviewHandler.static, "/formal-reader.js": ("formal-reader.js", "application/javascript"),
              "/showcase.css": ("showcase.css", "text/css"),
              "/showcase.js": ("showcase.js", "application/javascript"),
              "/research-progress.js": ("research-progress.js", "application/javascript"),
              "/research-progress-v2.js": ("research-progress-v2.js", "application/javascript"),
              "/research-progress-v2.css": ("research-progress-v2.css", "text/css"),
              "/research-evolution.js": ("research-evolution.js", "application/javascript"),
              "/research-evolution.css": ("research-evolution.css", "text/css"),
              "/member-settings.js": ("member-settings.js", "application/javascript")}

    def origin(self):
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1:
            return None
        host = hosts[0].lower()
        external = self.server.public_origin
        if external and host == urlsplit(external).netloc:
            if isinstance(self.connection, ssl.SSLSocket):
                return external
            claimed = self.headers.get_all("X-AlphaQuant-Proxy", [])
            protocol = self.headers.get_all("X-Forwarded-Proto", [])
            if (self.server.proxy_key and len(claimed) == 1 and protocol == ["https"]
                    and hmac.compare_digest(claimed[0].encode(), self.server.proxy_key)):
                return external
            return None
        if host == urlsplit(self.server.local_origin).netloc and not self.headers.get_all("X-AlphaQuant-Proxy", []):
            return self.server.local_origin
        return None

    def external_agent(self):
        return bool(self.server.public_origin and self.origin() == self.server.public_origin)

    def valid_host(self):
        origin = self.origin()
        route = urlsplit(self.path).path
        return bool(origin and (not self.external_agent() or route.startswith("/api/s/")
                                or (self.server.reading_key and route in CLOUD_ROUTES)))

    def browser_origin(self, *, required=False):
        value = self.headers.get_all("Origin", [])
        return value == [self.origin()] if value else not required

    def cookie(self):
        header = self.headers.get("Cookie", "")
        if len(header) > 4096:
            return None
        parsed = SimpleCookie()
        try:
            parsed.load(header)
        except CookieError:
            return None
        return parsed[COOKIE].value if COOKIE in parsed else None

    def human_identity(self):
        external = self.external_agent()
        if self.browser_origin() and (not external or self.server.reading_key):
            identity = self.server.human_login.identity(self.cookie(), "cloud" if external else "local")
            if identity and external:
                return HumanAccount(identity.username, identity.role, False)
            return identity
        return None

    def authorized(self):
        return bool(self.human_identity())

    def send_json(self, body, status=200, *, cookie=None, offline=None):
        self.cookie_headers = tuple(item for item in (cookie, offline) if item is not None)
        return self.send_review(wire(body).encode("utf-8"), "application/json", status=status)

    def end_headers(self):
        for cookie in getattr(self, "cookie_headers", ()):
            self.send_header("Set-Cookie", cookie)
        super().end_headers()

    def account_cookie(self, token="", lifetime=0):
        secure = "; Secure" if self.origin().startswith("https://") else ""
        return f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={lifetime}{secure}"

    def invitation_url(self, result, local):
        origin = self.server.local_origin if local else (self.server.public_origin or self.server.local_origin)
        return origin + "/api/s/connect#" + result["token"]

    def do_GET(self):
        if not self.valid_host():
            return self.send_error(403)
        route = urlsplit(self.path)
        if self.external_route():
            return
        if route.path in self.static:
            return super().do_GET()
        account = self.human_identity()
        if route.path == "/api/health":
            return self.send_json({"backend_online":True})
        if route.path == "/api/h/session":
            cloud = self.external_agent()
            ticket = None
            if cloud:
                ticket = (mint(self.server.reading_key,self.origin(),account.username,
                               self.server.human_login.deadline(self.cookie(),"cloud")) if account else reading_cookie())
            return self.send_json({**(account.public() if account else {"role":None}),
                                   "session_mode":"cookie", "cloud":cloud, "backend_online":True,
                                   "setup_available":not cloud and not account and self.server.human_login.setup_available()},
                                  offline=ticket)
        if route.path == "/api/revision":
            if "case" in parse_qs(route.query, keep_blank_values=True):
                return self.send_error(404)
            return self.send_json({"formal":True,"me":True,"library":True,"matrix_only":True,"verification":CHECK_VERSION,"official_score_refresh":True,"e_governance_repair":"v1","verification_supplements":True,"human_progress":"v2","research_evolution":"v1","research_evolution_ui":"v2.3","member_admin":"v1","agent_development":"v2","artifact_inheritance":"v1","invitation_contract":"v2"})
        if route.path in {"/api/me/solutions", "/api/me/solution", "/api/me/demonstrations", "/api/me/demonstration/resource"}:
            if not account:
                return self.send_error(403)
            try:
                query = parse_qs(route.query, max_num_fields=5)
                identity = query.get("id", [""])[0]
                revision = query.get("revision", [""])[0]
                resource = query.get("resource", [""])[0]
                catalog = self.server.solution_catalog
                demos = self.server.demonstrations
                if route.path == "/api/me/solutions":
                    return self.send_json(catalog.index)
                if route.path == "/api/me/solution":
                    solution = catalog.get(identity, revision)
                    return self.send_json(solution) if solution else self.send_error(404)
                if route.path == "/api/me/demonstrations":
                    if not revision.isascii() or not revision.isdigit() or len(revision) > 9:
                        raise ValueError()
                    entries = [demos.projection(demo, local=account.role == "admin" and not self.external_agent())
                               for demo in demos.demos.values()
                               if demo["parent"] == {"solution_id":identity,"solution_revision":int(revision)}]
                    return self.send_json(entries)
                if account.role != "admin":
                    return self.send_error(403)
                path = demos.resource(identity, revision, resource)
                return self.external_file(path, path.name)
            except LookupError:
                return self.send_error(404)
            except PermissionError:
                return self.send_error(403)
            except ValueError:
                return self.send_error(400)
        return self.send_error(404)

    def do_POST(self):
        if not self.valid_host():
            return self.send_error(403)
        if self.external_route():
            return
        route = urlsplit(self.path).path
        if route not in ACCOUNT_ROUTES and route != "/api/h/logout":
            return self.send_error(404)
        if not self.browser_origin(required=True):
            return self.send_error(403)
        login = self.server.human_login
        if route == "/api/h/logout":
            login.revoke(self.cookie())
            return self.send_json({"role":None}, cookie=self.account_cookie(),
                                  offline=reading_cookie() if self.external_agent() else None)
        try:
            body = self.exchange_json(8192)
            if not isinstance(body, dict) or set(body) != ACCOUNT_ROUTES[route]:
                raise ValueError("請核對表單欄位。")
            if not login.allow_attempt(body["username"], route):
                return self.send_json({"error":"嘗試次數過多，請稍後再試。"}, 429)
            if route == "/api/h/setup" and not isinstance(body["bootstrap_code"], str):
                raise ValueError("請輸入首次設定憑證。")
            session = login.login(**body) if route == "/api/h/session" else login.create_account(**body)
            if not session:
                return self.send_json({"error":"帳號或密碼有誤。"}, 403)
            login.revoke(self.cookie())
            token = session.pop("session")
            cookie = self.account_cookie(token, SESSION_LIFETIME)
            ticket = None
            if self.external_agent():
                login.bind_cloud(token)
                session = HumanAccount(session["username"], session["role"], False).public()
                ticket = mint(self.server.reading_key,self.origin(),session["username"],login.deadline(token,"cloud"))
            return self.send_json(session, 200 if route == "/api/h/session" else 201, cookie=cookie, offline=ticket)
        except (ValueError, TypeError, OverflowError) as error:
            return self.send_json({"error":str(error)}, 400)
        except PermissionError as error:
            return self.send_json({"error":str(error)}, 403)
        except FileExistsError as error:
            return self.send_json({"error":str(error)}, 409)

    def do_PUT(self):
        if not self.valid_host():
            return self.send_error(403)
        if not self.external_route():
            return self.send_error(404)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, choices=(0,8769,8789,18789), default=8769)
    cli.add_argument("--accounts", type=Path, required=True)
    cli.add_argument("--data", type=Path, required=True)
    cli.add_argument("--mother-root", type=Path)
    cli.add_argument("--official-receipt", type=Path)
    cli.add_argument("--demonstration-development", type=Path)
    cli.add_argument("--public-origin")
    cli.add_argument("--proxy-key-file", type=Path)
    cli.add_argument("--cloud-reading-key-file", type=Path)
    cli.add_argument("--tls-cert", type=Path)
    cli.add_argument("--tls-key", type=Path)
    cli.add_argument("--operator-setup", action="store_true")
    cli.add_argument("--artifact-single-gib", type=float, default=2)
    cli.add_argument("--artifact-research-gib", type=float, default=5)
    cli.add_argument("--artifact-reserve-gib", type=float, default=2)
    args = cli.parse_args()
    try:
        public = https_origin(args.public_origin)
    except ValueError as error:
        cli.error(str(error))
    if bool(args.tls_cert) != bool(args.tls_key) or (args.tls_cert and args.proxy_key_file):
        cli.error("Use either a TLS certificate and key or an authenticated HTTPS proxy.")
    if public and not (args.tls_cert or args.proxy_key_file):
        cli.error("The external origin requires TLS or an authenticated HTTPS proxy.")
    if args.proxy_key_file and not public:
        cli.error("An HTTPS proxy requires its configured public origin.")
    if args.cloud_reading_key_file and not public:
        cli.error("Cloud reading requires an external HTTPS origin.")
    reading_key = secret(args.cloud_reading_key_file) if args.cloud_reading_key_file else None
    proxy_key = args.proxy_key_file.read_bytes().strip() if args.proxy_key_file else None
    if reading_key and reading_key == proxy_key:
        cli.error("Use distinct proxy and cloud reading keys.")
    if proxy_key is not None and not re.fullmatch(rb"[A-Za-z0-9_-]{32,128}", proxy_key):
        cli.error("Invalid HTTPS proxy authentication file.")
    args.accounts.mkdir(parents=True, exist_ok=True)
    if (not args.operator_setup and not (args.accounts / "h-accounts.sqlite3").is_file()
            or args.data.resolve() == args.accounts.resolve()):
        cli.error("Use the existing account database, separate from the research environment.")
    global COOKIE
    if args.port in (8789,18789):
        COOKIE = 'aq_graduation_dev'
    with FormalHTTPServer(("127.0.0.1",args.port), FormalReader) as server:
        server.local_origin = f"{'https' if args.tls_cert else 'http'}://127.0.0.1:{server.server_port}"
        server.public_origin, server.proxy_key, server.reading_key = public, proxy_key, reading_key
        if public == server.local_origin:
            cli.error("Use a different origin for the Agent endpoint.")
        if args.tls_cert:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(args.tls_cert, args.tls_key)
            server.socket = context.wrap_socket(server.socket, server_side=True)
        server.solution_catalog = SolutionCatalog()
        server.demonstrations = Demonstrations(server.solution_catalog,
            {"home-aloan-mother":args.mother_root} if args.mother_root else None,
            args.official_receipt, args.demonstration_development)
        server.external = FormalScholar(args.data, server.solution_catalog, server.demonstrations,
            single=int(args.artifact_single_gib * GIB), per_research=int(args.artifact_research_gib * GIB),
            reserve=int(args.artifact_reserve_gib * GIB), recover=True)
        server.human_login = FormalHumanLogin(args.accounts, args.operator_setup)
        server.start_evaluation = evaluation_launcher(server.external, args.demonstration_development)
        if args.port == 0:
            (server.external.directory / "test-origin.txt").write_text(server.local_origin + "\n", encoding="ascii")
        print(f"AlphaQuant formal research: {server.local_origin}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
