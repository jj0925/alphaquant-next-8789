"""End-to-end formal research smoke test with a disposable HTTPS gateway and fixtures."""
import argparse
from hashlib import sha256
from http.client import HTTPConnection, HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import sys
from threading import Thread
from time import sleep, time

from evaluate_external_research import POLICY, assessed_layers, deterministic
from m_demonstrations import Demonstrations
from m_solution_catalog import SolutionCatalog
from scholar_external import ARM, canonical
from scholar_formal import FormalScholar


PUBLIC = "https://scholar.example.test"
HOST = "scholar.example.test"
SETUP = {"username":"audit-admin", "password":"Example-local-audit-admin-only123"}
AUTHOR = {"username":"audit-author", "password":"Example-local-audit-author-only123"}
READER = {"username":"audit-reader", "password":"Example-local-audit-reader-only123"}
REF = {"solution_id":"home-aloan","solution_revision":1}


def response(conn, method, path, **headers):
    body = headers.pop("body", None)
    if body is not None and not isinstance(body, bytes):
        headers["Content-Type"] = "application/json"
        body = canonical(body).encode()
    try:
        conn.request(method,path,body=body,headers=headers)
        reply = conn.getresponse()
        raw = reply.read()
        result = json.loads(raw) if "application/json" in reply.getheader("Content-Type", "") else raw
        return reply.status, result, reply.getheader("Set-Cookie","")
    finally:
        conn.close()


class Gateway(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def transfer(self):
        if self.headers.get("Host") != HOST:
            self.send_error(403)
            return
        length = int(self.headers.get("Content-Length",0))
        headers = {k:v for k,v in self.headers.items() if k in {"Authorization","Origin","Content-Type","Content-Length"}}
        headers.update({"Host":HOST,"X-Forwarded-Proto":"https","X-AlphaQuant-Proxy":self.server.credential})
        upstream = HTTPConnection("127.0.0.1",self.server.port,timeout=10)
        upstream.request(self.command,self.path,body=self.rfile.read(length) if length else None,headers=headers)
        result = upstream.getresponse()
        data = result.read()
        self.send_response(result.status)
        for name in ("Content-Type","Content-Disposition","Cache-Control"):
            if result.getheader(name):
                self.send_header(name,result.getheader(name))
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        upstream.close()

    do_GET = do_POST = do_PUT = transfer


def archive_deny(call, auth):
    for path in ("/api/revision?case=02-data", "/api/artifact/legacy-material",
                 "/api/me/memory", "/api/me/evolution", "/api/me/case?case=02-data"):
        assert call("GET",path,auth=auth)[0] == 404, path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--mother", type=Path, required=True)
    parser.add_argument("--score", type=Path, required=True)
    parser.add_argument("--openssl", type=Path, required=True)
    parser.add_argument("--keep-listener", action="store_true")
    args = parser.parse_args()
    root = args.out.resolve()
    root.mkdir(parents=True,exist_ok=False)
    accounts = root / "accounts"
    data = root / "data"
    key = root / "gateway.key"
    cert = root / "gateway.pem"
    proxy = root / "proxy.txt"
    proxy.write_text(secrets.token_urlsafe(48),encoding="ascii")
    subprocess.run([str(args.openssl),"req","-x509","-newkey","rsa:2048","-nodes","-days","1",
                    "-subj","/CN="+HOST,"-addext","subjectAltName=DNS:"+HOST,"-keyout",str(key),"-out",str(cert)],
                   check=True,capture_output=True)
    command = [sys.executable,"-B",str(Path(__file__).with_name("serve_scholar_formal.py")),"--port","0",
               "--accounts",str(accounts),"--data",str(data),"--mother-root",str(args.mother.resolve()),
               "--official-receipt",str(args.score.resolve()),"--public-origin",PUBLIC,"--proxy-key-file",str(proxy),
               "--operator-setup"]

    def start():
        marker = data / "test-origin.txt"
        marker.unlink(missing_ok=True)
        with (root/"service.log").open("ab") as log:
            proc = subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=log,stderr=log,
                                    creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        for _ in range(160):
            if marker.exists() and marker.stat().st_size:
                return proc, int(marker.read_text().strip().split(":")[-1])
            if proc.poll() is not None:
                raise RuntimeError("Staging listener failed. See service.log.")
            sleep(.12)
        proc.terminate()
        raise RuntimeError("Staging listener was not ready.")

    proc, port = start()
    origin = f"http://127.0.0.1:{port}"
    def local(method,path,body=None,auth=None,**extra):
        headers = {**extra}
        if auth:
            headers["Cookie"] = auth
        if method != "GET":
            headers.setdefault("Origin",origin)
        return response(HTTPConnection("127.0.0.1",port,timeout=10),method,path,body=body,**headers)
    gateway = ThreadingHTTPServer(("127.0.0.1",0),Gateway)
    preserve = False
    try:
        gateway.port = port
        gateway.credential = proxy.read_text()
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert,key)
        gateway.socket = tls.wrap_socket(gateway.socket,server_side=True)
        Thread(target=gateway.serve_forever,daemon=True).start()
        trust = ssl.create_default_context(cafile=str(cert))

        def agent(method,path,token=None,body=None,**headers):
            conn = HTTPSConnection(HOST,context=trust,timeout=10)
            conn._create_connection = lambda _address, timeout, addr: socket.create_connection(("127.0.0.1",gateway.server_port),timeout,addr)
            if token:
                headers["Authorization"] = "Bearer "+token
            return response(conn,method,path,body=body,Host=HOST,**headers)

        def register(route,credentials):
            code, profile, raw = local("POST","/api/h/"+route,credentials)
            assert code == 201 and "session" not in profile
            assert "HttpOnly" in raw and "SameSite=Strict" in raw
            return raw.split(";")[0]

        admin = register("setup",{**SETUP,"bootstrap_code":(accounts/"human-admin.txt").read_text().strip()})
        author = register("register",AUTHOR)
        reader = register("register",READER)
        assert local("GET","/api/me/solutions")[0] == 403
        archive_deny(local,admin)
        assert local("GET","/api/h/research/records",auth=admin)[1] == {
            "connections":[],"queue":[],"admitted":[],"trash":[],"submissions":[],"development_options":[]}
        status,session_info,_ = local("GET","/api/h/session",auth=reader)
        assert status == 200 and session_info["role"] == "reader" and session_info["private_read"] is False
        assert len(local("GET","/api/me/solution?id=home-aloan&revision=1",auth=reader)[1]["pieces"]) == 13
        assert len(local("GET","/api/me/demonstrations?id=home-aloan&revision=1",auth=reader)[1][0]["metrics"]) == 5
        assert local("GET","/api/me/demonstration/resource?id=home-aloan-mother&revision=home-aloan-mother-v1&resource=guide",auth=reader)[0] == 403

        code, invite, _ = local("POST","/api/h/research/connections",{},auth=author)
        assert code == 201 and invite["invitation_url"].startswith(PUBLIC+"/api/s/connect#") and "token" not in invite
        token = invite["invitation_url"].split("#")[1]
        assert local("GET","/api/s/connect",Host=HOST,**{"X-Forwarded-Proto":"https"})[0] == 403
        assert agent("GET","/api/h/session",token)[0] == 403
        assert agent("GET","/api/s/connect?token=fixture")[0] == 400
        discovery = agent("GET","/api/s/connect",token)[1]
        assert discovery["base_url"] == PUBLIC and discovery["title"] == "自主科研" and discovery["solutions"] == [REF]
        assert 23*3600 < invite["expires"] - time() < 25*3600
        assert agent("GET","/api/s/contract",token)[1]["protocol"] == "srp.external.v1"
        assert agent("GET","/api/s/solution?id=home-aloan&revision=1",token)[0] == 200
        assert agent("GET","/api/s/solution?id=home-aloan&revision=2",token)[0] == 403
        assert agent("GET","/api/s/resource?id=home-aloan-mother&revision=home-aloan-mother-v1&resource=predictions",token)[0] == 403

        code, scoped, _ = local("POST","/api/h/research/connections",{"local_resources":True},auth=admin)
        assert code == 201 and scoped["invitation_url"].startswith(origin+"/api/s/connect#")
        within = scoped["invitation_url"].split("#")[1]
        assert agent("GET","/api/s/connect",within)[0] == 403
        assert local("GET","/api/s/resource?id=home-aloan-mother&revision=home-aloan-mother-v1&resource=guide",
                     Authorization="Bearer "+within)[0] == 200
        assert local("POST","/api/h/research/connections",{"local_resources":True},auth=reader)[0] == 403

        attachments = [("source","sample.py","code",b"print('formal access fixture')\n"),
                       ("rows","sample.csv","predictions",b"label,score\n0,0.1\n1,0.8\n")]
        files = [{"id":i,"name":name,"kind":kind,"bytes":len(blob),"sha256":sha256(blob).hexdigest(),"purpose":"測試附件"}
                 for i,name,kind,blob in attachments]
        statuses = [{"sha256":item["sha256"],"bytes":item["bytes"]} for item in files]
        assert agent("POST","/api/s/preflight",token,{"artifacts":statuses})[1]["allowed"]
        for item,(_,_,_,payload) in zip(files,attachments):
            code, _, _ = agent("PUT","/api/s/artifacts/"+item["sha256"],token,payload,**{"Content-Type":"application/octet-stream"})
            assert code == 201
        paper = {"format":"srp.external.v1","title":"融合重現與配對比較","area":"evaluation_validation",
                 "tags":["reproduction"],"arm":{k:"以隔離測試資料驗證發表與閱讀流程。" for k in ARM},
                 "solutions":[REF],"changes":[{"solution":REF,"piece_id":"P10","piece_revision":1,"origin":"demonstration",
                 "action":"retain","description":"保留既有分層切分。"}],
                 "claims":[{"id":"C1","statement":"同一批配對資料可重算 ROC-AUC。","scope":"測試資料","limits":"兩筆人工測試值。",
                            "metric":"ROC-AUC","value":1,"artifacts":["rows"]}],"artifacts":files,
                 "sharing":{"research":True,"artifacts":["source"]}}
        bad = {**paper,"sharing":{"research":True,"artifacts":["rows"]}}
        assert agent("POST","/api/s/submissions",token,{"idempotency_key":"bad","srp":bad})[0] == 400
        payload = {"idempotency_key":"fixture","srp":paper}
        code, receipt, _ = agent("POST","/api/s/submissions",token,payload)
        assert code == 201 and agent("POST","/api/s/submissions",token,payload)[1] == receipt
        ident = receipt["id"]
        record = "/api/h/research/record?id="+ident
        assert local("GET",record,auth=reader)[0] == 404
        assert local("GET","/api/h/research/records",auth=reader)[1]["queue"] == []
        assert local("GET","/api/h/research/records",auth=author)[1]["submissions"][0]["state"] == "queued"
        assert local("GET","/api/h/research/records",auth=admin)[1]["queue"][0]["id"] == ident
        assert agent("GET","/api/s/knowledge",token)[1] == []
        assert agent("GET","/api/s/inheritance",token)[1] == []
        assert agent("GET","/api/s/submissions",within)[0] == 403
        assert local("POST","/api/h/research/decision?id="+ident,{"decision":"admit","reason":"test","knowledge":[]},auth=reader)[0] == 403

        solutions = SolutionCatalog()
        store = FormalScholar(data,solutions,Demonstrations(solutions))
        rubric = json.loads((POLICY/"rubric.json").read_bytes())
        def review(revision):
            sealed = store.begin_evaluation(revision)
            assert local("GET","/api/h/research/records",auth=admin)[1]["queue"][0]["state"] == "reviewing"
            checks = deterministic(sealed,store.blobs)
            assert all(c["status"] == "confirmed" for c in checks)
            dims = [{"id":dim["id"],"score":score,"status":"confirmed","reason":"隔離 UI 驗收用判準樣本。",
                     "evidence":["C1"],"limitation":"畫面測試。"}
                    for score,layer in zip((4,4,3),rubric["layers"]) for dim in layer["dimensions"]]
            scores = assessed_layers({"summary":"隔離 UI 驗收資料","recommendation":"admit","dimensions":dims,"knowledge":["C1"]},
                                    rubric,{"C1"},{"C1"})
            store.finish_evaluation(revision,{"summary":"固定開發樣本的配對指標可以一致重算。","recommendation":"admit","knowledge":["C1"],
                                               "checks":checks,"rubric":rubric,"layers":scores,"test_fixture":True})
        review(ident)
        approval = {"decision":"admit","reason":"隔離測試准入","knowledge":["C1"],"inherit_research":True,"reuse":["source"]}
        route = "/api/h/research/decision?id="+ident
        assert local("POST",route,{**approval,"reuse":["rows"]},auth=admin)[0] == 400
        assert local("POST",route,approval,auth=admin)[1]["state"] == "admitted"
        assert local("GET",record,auth=reader)[1]["evaluation"]["layers"][0]["score"] == 4
        assert local("GET","/api/h/research/artifact?id="+ident+"&artifact=rows",auth=reader)[0] == 404
        have = local("GET","/api/h/research/artifact?id="+ident+"&artifact=source",auth=reader)
        assert have[0] == 200 and have[1] == attachments[0][3]
        assert agent("GET","/api/s/knowledge",token)[1][0]["claims"][0]["id"] == "C1"
        assert agent("GET","/api/s/inheritance",token)[1][0]["artifacts"][0]["id"] == "source"
        assert agent("GET","/api/s/inheritance/artifact?revision="+ident+"&artifact=source",token)[1] == attachments[0][3]
        assert agent("GET","/api/s/inheritance/artifact?revision="+ident+"&artifact=rows",token)[0] == 404

        second = agent("POST","/api/s/submissions",token,{"idempotency_key":"rejected","srp":{**paper,"title":"補充比較的退回紀錄"}})[1]["id"]
        review(second)
        reject = {"decision":"reject","reason":"隔離測試退回","knowledge":[]}
        second_route = "/api/h/research/decision?id="+second
        assert local("POST",second_route,reject,auth=admin)[1]["state"] == "rejected"
        assert local("GET","/api/h/research/record?id="+second,auth=reader)[0] == 404
        assert local("GET","/api/h/research/records",auth=admin)[1]["trash"][0]["id"] == second
        assert local("POST",second_route,{**reject,"decision":"restore"},auth=admin)[1]["state"] == "ready"
        assert local("POST",second_route,reject,auth=admin)[1]["state"] == "rejected"
        assert second not in {item["revision"] for item in agent("GET","/api/s/inheritance",token)[1]}

        managed = "/api/h/research/connections/"
        ref = {"id":invite["id"]}
        original = local("GET",record,auth=author)[1]
        assert local("POST",managed+"rotate",ref,auth=reader)[0] == 404
        assert local("POST",managed+"update",{**ref,"title":"改寫","solutions":[REF],"hours":3,
                                            "local_resources":True},auth=author)[0] == 403
        stale = store.authenticate("Bearer "+token)
        code, rotated, _ = local("POST",managed+"rotate",ref,auth=author)
        assert code == 200 and rotated["id"] == invite["id"] and rotated["expires"] == invite["expires"]
        assert "token" not in rotated and agent("GET","/api/s/connect",token)[0] == 403
        with store.connect() as db:
            try:
                store.ensure_active(db, stale)
            except PermissionError:
                pass
            else:
                raise AssertionError("In-flight writes must reject rotated credentials.")
        token = rotated["invitation_url"].split("#")[1]
        assert agent("GET","/api/s/connect",token)[0] == 200
        code, changed, _ = local("POST",managed+"update",{**ref,"title":"修訂科研授權","solutions":[REF],"hours":3,
                                                          "local_resources":False},auth=author)
        assert code == 200 and changed["id"] == invite["id"]
        assert agent("GET","/api/s/connect",token)[0] == 403
        token = changed["invitation_url"].split("#")[1]
        assert agent("GET","/api/s/connect",token)[1]["title"] == "修訂科研授權"
        assert local("GET",record,auth=author)[1]["research_direction"] == original["research_direction"]
        assert local("POST","/api/h/research/revoke",{"id":invite["id"]},auth=reader)[0] == 404
        assert local("POST","/api/h/research/revoke",{"id":invite["id"]},auth=author)[0] == 200
        assert agent("GET","/api/s/connect",token)[0] == 403
        assert local("POST",managed+"hide",ref,auth=author)[0] == 200
        assert all(item["id"] != invite["id"] for item in local("GET","/api/h/research/records",auth=author)[1]["connections"])
        preserved_record = local("GET",record,auth=author)[1]
        assert all(preserved_record[k] == original[k] for k in ("srp","sha256","evaluation","decision","history"))
        with store.connect() as db:
            db.execute("UPDATE grants SET expires=0 WHERE id=?", (scoped["id"],))
            assert db.execute("SELECT COUNT(*) FROM grants WHERE token=?", (within,)).fetchone()[0] == 0
        assert local("GET","/api/s/connect",Authorization="Bearer "+within)[0] == 403
        assert local("POST","/api/h/logout",auth=reader,Origin="https://invalid.example")[0] == 403

        proc.terminate()
        proc.wait(timeout=15)
        proc, port = start()
        origin = f"http://127.0.0.1:{port}"
        assert local("GET","/api/h/session",auth=reader)[1]["role"] == "reader"
        assert local("POST","/api/h/logout",auth=reader)[0] == 200
        assert local("GET","/api/h/session",auth=reader)[1]["role"] is None
        assert local("POST","/api/h/session",READER)[1]["role"] == "reader"
        preserve = args.keep_listener
        (root/"audit-receipt.json").write_text(json.dumps({"origin":origin,"published":ident,"rejected":second,
             "local_tests":"cookie, isolation, signup, login, queue, review, permissions, publication, inheritance, expiration, revocation, token rotation and non-destructive removal",
             "https":"verified TLS via loopback gateway and guarded Host forwarding; contract, grant, submit, upload and download verified",
             "fixture":True},indent=2),encoding="utf-8")
        print("Formal lifecycle and HTTPS acceptance passed.",origin,flush=True)
    finally:
        gateway.shutdown()
        gateway.server_close()
        if not preserve and proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=15)


if __name__ == "__main__":
    main()
