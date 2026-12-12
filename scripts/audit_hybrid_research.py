"""Exercise actual Caddy HTTPS, streamed uploads, and offline publication on loopback."""
import argparse
from hashlib import sha256
from http.client import HTTPConnection, HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import mimetypes
from urllib.parse import urlsplit
import json
import os
from pathlib import Path
import secrets
import select
import socket
from socketserver import BaseRequestHandler, ThreadingTCPServer
import ssl
import subprocess
import sys
from threading import Thread
from time import sleep, time

from audit_formal_research import response, REF
from cloud_edge import COOKIE, EdgeServer, decode, identity, ingest, mint, secret
from export_cloud_snapshot import export
from m_demonstrations import Demonstrations
from m_solution_catalog import SolutionCatalog
from scholar_external import ARM, canonical
from scholar_formal import FormalScholar


ROOT=Path(__file__).resolve().parents[1]
READER={"username":"hybrid-reader","password":"Hybrid-example-reader123456"}
MANAGER={"username":"hybrid-admin","password":"Hybrid-example-admin123456"}


class RelayHandler(BaseRequestHandler):
    def handle(self):
        with socket.create_connection(("127.0.0.1",self.server.backend),timeout=15) as remote:
            peers={remote:self.request,self.request:remote}
            while True:
                ready,_,_=select.select(list(peers),[],[],35)
                if not ready:
                    return
                for connection in ready:
                    data=connection.recv(256*1024)
                    if not data:
                        return
                    peers[connection].sendall(data)


class FixtureGateway(BaseHTTPRequestHandler):
    """Development-only TLS edge when the Caddy binary has not been retrieved."""
    def log_message(self, *_):
        pass

    def transfer(self):
        route = urlsplit(self.path)
        if not route.path.startswith("/api/"):
            entry = (ROOT/"web/scholar"/(route.path.lstrip("/") or "index.html")).resolve()
            if entry.parent != ROOT/"web/scholar" or not entry.is_file():
                return self.send_error(404)
            body = entry.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type",mimetypes.guess_type(entry.name)[0] or "application/octet-stream")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        headers = {k:v for k,v in self.headers.items() if k in {"Accept","Authorization","Cookie","Origin","Content-Type","Content-Length"}}
        headers["Host"] = urlsplit(self.server.public_origin).netloc
        try:
            upstream = HTTPConnection("127.0.0.1",self.server.edge if route.path=="/api/cloud/meta" else self.server.channel,timeout=20)
            upstream.connect()
        except OSError:
            upstream = HTTPConnection("127.0.0.1",self.server.edge,timeout=10)
            upstream.connect()
        else:
            if route.path!="/api/cloud/meta":
                headers["X-AlphaQuant-Proxy"]=self.server.proxy
                headers["X-Forwarded-Proto"]="https"
        try:
            upstream.putrequest(self.command,self.path,skip_host=True,skip_accept_encoding=True)
            for name,value in headers.items():
                upstream.putheader(name,value)
            upstream.endheaders()
            rest=int(self.headers.get("Content-Length",0))
            while rest:
                chunk=self.rfile.read(min(rest,512*1024))
                if not chunk:
                    raise ValueError("Truncated fixture upload.")
                upstream.send(chunk)
                rest-=len(chunk)
            reply=upstream.getresponse()
            self.send_response(reply.status)
            for name,value in reply.getheaders():
                if name.lower() in {"content-type","content-length","cache-control","set-cookie","content-disposition"}:
                    self.send_header(name,value)
            self.end_headers()
            for chunk in iter(lambda: reply.read(256*1024), b""):
                self.wfile.write(chunk)
        finally:
            upstream.close()

    do_GET = do_POST = do_PUT = transfer


class Relay(ThreadingTCPServer):
    allow_reuse_address=True
    daemon_threads=True


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1",0))
        return listener.getsockname()[1]


def wait(condition, proc=None):
    for _ in range(100):
        if proc and proc.poll() is not None:
            raise ValueError(f"Test service exited with {proc.returncode}. See its log.")
        try:
            result=condition()
            if result:
                return result
        except (OSError, ValueError):
            pass
        sleep(.15)
    raise RuntimeError("A local fixture did not become ready.")


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out",required=True,type=Path)
    cli.add_argument("--openssl",required=True,type=Path)
    cli.add_argument("--caddy",type=Path)
    cli.add_argument("--node",type=Path)
    cli.add_argument("--official-receipt",type=Path)
    args=cli.parse_args()
    path=args.out.resolve()
    path.mkdir(parents=True,exist_ok=False)
    data=path/"data"
    accounts=path/"accounts"
    key,proxy=path/"reading.key",path/"proxy.key"
    key.write_text(secrets.token_urlsafe(48),encoding="ascii")
    proxy.write_text(secrets.token_urlsafe(48),encoding="ascii")
    cert,tls_key=path/"tls.pem",path/"tls.key"
    subprocess.run([str(args.openssl),"req","-x509","-newkey","rsa:2048","-nodes","-days","1",
                    "-subj","/CN=127.0.0.1","-addext","subjectAltName=IP:127.0.0.1",
                    "-keyout",str(tls_key),"-out",str(cert)],check=True,capture_output=True)
    port=free_port()
    host=f"127.0.0.1:{port}"
    origin="https://"+host
    trust=ssl.create_default_context(cafile=str(cert))
    snapshot=path/"snapshot.json"
    edge=EdgeServer(0,origin,snapshot,secret(key))
    Thread(target=edge.serve_forever,daemon=True).start()
    processes=[]
    relay=None
    gateway=None

    def launch(command,filename,env=None):
        with (path/filename).open("ab") as fh:
            proc=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=fh,stderr=fh,env=env,
                                  creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        processes.append(proc)
        return proc

    def switch(port,backend):
        relay=Relay(("127.0.0.1",port),RelayHandler)
        relay.backend=backend
        Thread(target=relay.serve_forever,daemon=True).start()
        return relay

    def close_relay():
        nonlocal relay
        if relay:
            relay.shutdown()
            relay.server_close()
            relay=None

    def api(method, route, body=None, cookie=None, bearer=None, local=False, **extra):
        hdr={**extra}
        if method!="GET":
            hdr.setdefault("Origin",backend_origin if local else origin)
        if cookie:
            hdr["Cookie"]=cookie
        if bearer:
            hdr["Authorization"]="Bearer "+bearer
        conn=HTTPConnection("127.0.0.1",backend,timeout=15) if local else HTTPSConnection("127.0.0.1",port,context=trust,timeout=25)
        return response(conn,method,route,body=body,**hdr)

    def browser(mode):
        if args.node:
            subprocess.run([str(args.node),str(ROOT/"scripts/audit_hybrid_browser.cjs"),mode,origin,
                            str(path/"browser")],check=True,timeout=120)

    try:
        command=[sys.executable,"-B",str(ROOT/"scripts/serve_scholar_formal.py"),"--port","0",
                 "--accounts",str(accounts),"--data",str(data),"--operator-setup","--public-origin",origin,
                 "--proxy-key-file",str(proxy),"--cloud-reading-key-file",str(key)]
        if args.official_receipt:
            command.extend(["--official-receipt",str(args.official_receipt.resolve())])
        service=launch(command,"backend.log")
        marker=data/"test-origin.txt"
        backend_origin=wait(lambda:marker.read_text().strip() if marker.exists() else None,service)
        backend=int(backend_origin.rsplit(":",1)[1])
        relay=switch(0,backend)
        channel=relay.server_address[1]
        caddyfile=(ROOT/"deploy/azure-hybrid/Caddyfile.template").read_text(encoding="utf-8")
        caddyfile=caddyfile.replace("__HOST__",host).replace(host+" {",origin+" {\n\ttls "+f'"{cert.as_posix()}" "{tls_key.as_posix()}"',1)
        caddyfile=caddyfile.replace("/opt/alphaquant/web",(ROOT/"web/scholar").as_posix())
        # Repository paths on Windows contain spaces, so quote the root directive.
        caddyfile=caddyfile.replace("root * "+(ROOT/"web/scholar").as_posix(),'root * "'+(ROOT/"web/scholar").as_posix()+'"')
        caddyfile=caddyfile.replace("127.0.0.1:18769",f"127.0.0.1:{channel}").replace("127.0.0.1:18770",f"127.0.0.1:{edge.server_port}")
        config=path/"Caddyfile"
        config.write_text(caddyfile,encoding="utf-8")
        env={**os.environ,"AQ_PROXY_KEY":proxy.read_text().strip(),"XDG_DATA_HOME":str(path/"caddy-data")}
        if args.caddy:
            subprocess.run([str(args.caddy),"validate","--config",str(config),"--adapter","caddyfile"],env=env,check=True,capture_output=True)
            vm=launch([str(args.caddy),"run","--config",str(config),"--adapter","caddyfile"],"caddy.log",env)
            wait(lambda:api("GET","/api/health")[0]==200,vm)
        else:
            gateway=ThreadingHTTPServer(("127.0.0.1",port),FixtureGateway)
            gateway.public_origin,gateway.edge,gateway.channel,gateway.proxy=origin,edge.server_port,channel,env["AQ_PROXY_KEY"]
            tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(cert,tls_key)
            gateway.socket=tls.wrap_socket(gateway.socket,server_side=True)
            Thread(target=gateway.serve_forever,daemon=True).start()
            wait(lambda:api("GET","/api/health")[0]==200)
        assert b"AlphaQuant" in api("GET","/")[1]
        assert api("GET","/api/me/solutions")[0]==403
        assert api("GET","/api/h/research/records")[0]==403
        assert api("GET","/api/health",local=True,Host=host,**{"X-Forwarded-Proto":"https"})[0]==403

        code,_,header=api("POST","/api/h/setup",{**MANAGER,"bootstrap_code":(accounts/"human-admin.txt").read_text().strip()},local=True)
        assert code==201
        manager=header.split(";")[0]
        assert api("POST","/api/h/setup",{**MANAGER,"bootstrap_code":"invalid"})[0]==403
        code,reader_info,header=api("POST","/api/h/register",READER)
        assert code==201 and reader_info["role"]=="reader" and "Secure" in header
        # http.client's helper returns the first of the two Set-Cookie headers. Refreshing session yields
        # only the separate offline ticket. Keep the two capabilities distinct in the fixture.
        reader=header.split(";")[0]
        assert api("GET","/api/h/session",cookie=reader,local=True)[1]["role"] is None
        assert api("GET","/api/h/session",cookie=manager)[1]["role"] is None
        _,session,ticket=api("GET","/api/h/session",cookie=reader)
        assert session["role"]=="reader" and session["backend_online"] and ticket.startswith(COOKIE+"=")
        access_root=data/"remote-development"
        sample=b"fold,score\n0,0.125\n1,0.875\n"
        digest=sha256(sample).hexdigest()
        (access_root/"blobs").mkdir(parents=True)
        (access_root/"blobs"/digest).write_bytes(sample)
        entry={"id":"fixture-oof","version":"v1","name":"fixture-oof.csv","kind":"development-oof",
               "bytes":len(sample),"sha256":digest,"scope":"development-only",
               "rights_ref":"Synthetic integration fixture","members":[READER["username"]]}
        (access_root/"manifest.json").write_text(canonical({"version":1,"files":[entry]}),encoding="utf-8")
        members="/api/h/research/members"
        download="/api/h/research/development?id=fixture-oof&version=v1"
        change={"username":READER["username"],"previous":"reader","admin":True}
        assert api("GET",members,cookie=manager,local=True)[1]["members"][1]["role"]=="reader"
        assert api("GET",download,cookie=reader)[0]==403
        assert api("GET","/api/h/research/rubric",cookie=reader)[0]==403
        assert api("POST",members,{"changes":[change]},cookie=reader)[0]==403
        assert api("POST",members,{"changes":[change]},cookie=manager,local=True,
                   Origin="https://unrelated.test")[0]==403
        assert api("POST",members,{"changes":[change]},cookie=manager,local=True)[0]==200
        public=api("GET","/api/h/session",cookie=reader)[1]
        assert public["role"]=="admin" and public["private_read"] is False
        assert api("GET","/api/h/research/rubric",cookie=reader)[0]==200
        assert api("GET",members,cookie=reader)[0]==403
        assert api("GET","/api/me/demonstration/resource",cookie=reader)[0]==403
        assert api("GET","/api/h/research/development",cookie=reader)[1]["files"][0]["sha256"]==digest
        status,downloaded,_=api("GET",download,cookie=reader)
        assert status==200 and sha256(downloaded).hexdigest()==digest and downloaded==sample
        assert api("GET",download.replace("v1","unknown"),cookie=reader)[0]==404
        (access_root/"blobs"/digest).write_bytes(b"z"*len(sample))
        assert api("GET",download,cookie=reader)[0]==409
        (access_root/"blobs"/digest).write_bytes(sample)
        login_status,_,local_reader_header=api("POST","/api/h/session",READER,local=True)
        assert login_status==200
        local_reader=local_reader_header.split(";")[0]
        local_status,local_grant,_=api("POST","/api/h/research/connections",{"local_resources":True},
                                       cookie=local_reader,local=True)
        assert local_status==201
        local_token=local_grant["invitation_url"].split("#",1)[1]
        assert api("GET","/api/s/connect",local=True,bearer=local_token)[0]==200
        assert api("GET","/api/s/connect",bearer=local_token)[0]==403
        assert api("POST",members,{"changes":[change]},cookie=manager,local=True)[0]==409
        change.update({"previous":"admin","admin":False})
        code,result,_=api("POST",members,{"changes":[change]},cookie=manager,local=True)
        assert code==200 and [r["after"] for r in result["recent_changes"]]==["reader","admin"]
        assert api("GET","/api/h/session",cookie=reader)[1]["role"]=="reader"
        assert api("GET",download,cookie=reader)[0]==403
        assert api("GET","/api/s/connect",local=True,bearer=local_token)[0]==403
        fixture_entry = {**entry, "members": ["*"], "agent_release": "fixture-dev-v1",
                         "solution": {"solution_id": "home-aloan", "solution_revision": 1}}
        manifest_path = access_root/"manifest.json"
        manifest_path.write_text(canonical({"version":1,"files":[fixture_entry]}),encoding="utf-8")
        request = {"development_release":"fixture-dev-v1", "hours":1}
        assert api("POST","/api/h/research/connections",request,cookie=reader)[0]==403
        issued, grant, _ = api("POST","/api/h/research/connections",request,cookie=manager,local=True)
        assert issued==201
        dev_token = grant["invitation_url"].split("#",1)[1]
        assert api("GET","/api/s/connect",bearer=dev_token)[1]["resource_scope"]=="development"
        assert "development" in api("GET","/api/s/onboarding",bearer=dev_token)[1]["routes"]
        route = "/api/s/development"
        reply = api("GET",route,bearer=dev_token)[1]
        assert reply["release"]=="fixture-dev-v1" and reply["files"][0]["sha256"]==digest
        download_path = route + "?id=fixture-oof&version=v1"
        status, downloaded, _ = api("GET",download_path,bearer=dev_token)
        assert status==200 and downloaded==sample and sha256(downloaded).hexdigest()==digest
        assert api("GET",route+"?id=holdout-labels&version=v1",bearer=dev_token)[0]==404
        updated = {**fixture_entry,"version":"v2"}
        manifest_path.write_text(canonical({"version":1,"files":[updated]}),encoding="utf-8")
        assert api("GET",route,bearer=dev_token)[1]["files"]==[]
        assert api("GET",download_path.replace("version=v1","version=v2"),bearer=dev_token)[0]==404
        manifest_path.write_text(canonical({"version":1,"files":[fixture_entry]}),encoding="utf-8")
        assert api("POST","/api/h/research/revoke",{"id":grant["id"]},cookie=manager,local=True)[0]==200
        assert api("GET",download_path,bearer=dev_token)[0]==403
        change.update({"previous":"reader","admin":True})
        assert api("POST",members,{"changes":[change]},cookie=manager,local=True)[0]==200
        status, promoted_grant, _ = api("POST","/api/h/research/connections",request,cookie=reader)
        assert status==201
        promoted_token = promoted_grant["invitation_url"].split("#",1)[1]
        assert api("GET",download_path,bearer=promoted_token)[1]==sample
        change.update({"previous":"admin","admin":False})
        assert api("POST",members,{"changes":[change]},cookie=manager,local=True)[0]==200
        assert api("GET",download_path,bearer=promoted_token)[0]==403
        print("Agent development: external Bearer real download, pinned version, no holdout, and revoke.",flush=True)
        print("Member roles: local-only changes, azure session parity, scoped byte-exact download and immediate revoke.",flush=True)
        assert api("GET","/api/h/research/progress-v2")[0]==403
        status,progress,_=api("GET","/api/h/research/progress-v2",cookie=reader)
        assert status==200 and progress["research"]==[]
        assert api("POST","/api/h/research/progress-v2",{},cookie=reader)[0]==404
        offline=ticket.split(";")[0]
        value=offline.split("=",1)[1]
        assert identity(secret(key),origin,value)==READER["username"]
        assert identity(secret(key),origin,value,now=int(time())+1201) is None
        assert identity(secret(key),"https://unrelated.test",value) is None
        grant_payload = {"title":"邀請驗收", "solutions":[REF], "hours":24, "local_resources":False,
                         "research_mode":"optimization"}
        for invalid, field in (({"hours":0}, "hours"), ({"hours":24.5}, "hours"),
                               ({"local_resources":"false"}, "local_resources"), ({"solutions":[]}, "solutions"),
                               ({"research_mode":"bad"}, "research_mode"), ({"development_release":None}, "development_release")):
            code, failure, _ = api("POST","/api/h/research/connections",{**grant_payload,**invalid},cookie=reader)
            assert code==400 and failure["errors"][0]["field"]==field
        assert api("POST","/api/h/research/connections",{**grant_payload,"local_resources":True},cookie=reader)[0]==403
        assert api("POST","/api/h/research/connections",{**grant_payload,"local_resources":True},cookie=manager)[0]==403
        code, issued, _ = api("POST","/api/h/research/connections",grant_payload,cookie=reader)
        assert code==201 and 86390 <= issued["expires"] - int(time()) <= 86400
        old_token = issued["invitation_url"].split("#",1)[1]
        update = {**grant_payload, "id":issued["id"]}
        del update["local_resources"]
        code, failure, _ = api("POST","/api/h/research/connections/update",update,cookie=reader)
        assert code==400 and failure["errors"][0]["field"]=="local_resources"
        assert api("GET","/api/s/connect",bearer=old_token)[0]==200
        code, renewed, _ = api("POST","/api/h/research/connections/update",{**update,"local_resources":False},cookie=reader)
        assert code==200 and renewed["id"]==issued["id"] and 86390 <= renewed["expires"] - int(time()) <= 86400
        assert api("GET","/api/s/connect",bearer=old_token)[0]==403
        assert api("GET","/api/s/connect",bearer=renewed["invitation_url"].split("#",1)[1])[1]["resource_scope"]=="summary"
        assert api("POST","/api/h/research/revoke",{"id":issued["id"]},cookie=reader)[0]==200
        invite=api("POST","/api/h/research/connections",{},cookie=reader)[1]
        summary_token=invite["invitation_url"].split("#",1)[1]
        assert api("GET","/api/s/connect",bearer=summary_token)[1]["resource_scope"]=="summary"
        assert api("GET","/api/s/development?id=fixture-oof&version=v1",bearer=summary_token)[0]==403
        assert invite["invitation_url"].startswith(origin+"/api/s/connect#")
        token=invite["invitation_url"].split("#")[1]
        assert api("GET","/api/s/connect",bearer=token)[1]["base_url"]==origin
        assert api("GET","/api/s/contract",bearer=token)[1]["protocol"]=="srp.external.v1"
        assert len(api("GET","/api/s/solution?id=home-aloan&revision=1",bearer=token)[1]["pieces"])==13
        guide="/api/s/resource?id=home-aloan-mother&revision=home-aloan-mother-v1&resource=published-guide"
        assert api("GET",guide,bearer=token)[1]["version"]=="home-aloan-mother-v1"
        assert api("GET",guide.replace("published-guide","predictions"),bearer=token)[0]==403
        assert api("GET","/api/h/research/records",bearer=token)[0]==403
        assert api("GET","/api/s/solution?id=home-aloan&revision=2",bearer=token)[0]==403

        uploaded=[]
        for mib in (1,10,100):
            block=b"x"*(2**20)
            h=sha256()
            for _ in range(mib):
                h.update(block)
            fingerprint=h.hexdigest()
            size=mib*2**20
            checked=api("POST","/api/s/preflight",{"artifacts":[{"sha256":fingerprint,"bytes":size}]},bearer=token)
            assert checked[0]==200 and checked[1]["allowed"]
            conn=HTTPSConnection("127.0.0.1",port,context=trust,timeout=65)
            try:
                conn.putrequest("PUT","/api/s/artifacts/"+fingerprint)
                conn.putheader("Authorization","Bearer "+token)
                conn.putheader("Content-Type","application/octet-stream")
                conn.putheader("Content-Length",str(size))
                conn.endheaders()
                start=time()
                for _ in range(mib):
                    conn.send(block)
                answer=conn.getresponse()
                result=json.loads(answer.read())
                assert answer.status==201 and result["bytes"]==size
                assert (data/"blobs"/fingerprint).stat().st_size==size
                uploaded.append({"mib":mib,"sha256":fingerprint,"seconds":round(time()-start,3)})
                print(f"Streamed {mib} MiB over local HTTPS.",flush=True)
            finally:
                conn.close()
        item=uploaded[0]
        paper={"format":"srp.external.v1","title":"可同步的發表研究","area":"evaluation_validation","tags":["fixture"],
               "arm":{name:"混合部署的合成流程樣本。" for name in ARM},"solutions":[REF],
               "changes":[{"solution":REF,"piece_id":"P10","piece_revision":1,"origin":"human","action":"retain","description":"合成驗收。"}],
               "artifacts":[{"id":"D1","name":"fixture.txt","kind":"document","bytes":2**20,"sha256":item["sha256"],"purpose":"合成附件。"}],
               "claims":[{"id":"C1","statement":"已測試固定大小附件。","scope":"合成流程","artifacts":["D1"],"limits":"工程樣本。"}]}
        def submit(nonce,title):
            code,receipt,_=api("POST","/api/s/submissions",{"idempotency_key":nonce,"srp":{**paper,"title":title}},bearer=token)
            assert code==201
            return receipt["id"]
        approved=submit("snapshot","可同步的發表研究")
        hidden=submit("private","private-research-must-never-be-synced")
        no_share=submit("online-only","published-online-only-do-not-copy")
        solutions=SolutionCatalog()
        store=FormalScholar(data,solutions,Demonstrations(solutions))
        for revision,allow in ((approved,True),(no_share,False)):
            store.begin_evaluation(revision)
            store.finish_evaluation(revision,{"summary":"合成核驗。","session":"private-model-session-never-synced"},
                                    failed=False)
            result=api("POST","/api/h/research/decision?id="+revision,
                       {"decision":"admit","reason":"fixture","knowledge":["C1"],"cloud_snapshot":allow},cookie=manager,local=True)
            assert result[0]==200
        release_item = {**fixture_entry, "id": "approved-document", "kind": "recipe",
                        "name": "fixture.txt", "bytes": 2**20, "sha256": item["sha256"],
                        "source": {"revision":approved, "artifact":"D1"}}
        other = {**release_item, "id": "private-document", "source":{"revision":hidden, "artifact":"D1"}}
        altered = {**release_item, "id":"changed-document", "bytes":2**20+1}
        manifest_path.write_text(canonical({"version":1,"files":[release_item,other,altered]}),encoding="utf-8")
        status,inherit_grant,_ = api("POST","/api/h/research/connections",request,cookie=manager,local=True)
        assert status==201
        inherit_token = inherit_grant["invitation_url"].split("#",1)[1]
        inherit = "/api/s/inheritance"
        catalog = api("GET",inherit+"?revision="+approved,bearer=inherit_token)[1]
        assert len(catalog)==1 and len(catalog[0]["artifacts"])==1
        source = catalog[0]["artifacts"][0]["source"]
        assert source["artifact"]=="D1" and source["artifact_sha256"]==item["sha256"]
        assert source["submission_sha256"]==api("GET","/api/h/research/record?id="+approved,cookie=manager,local=True)[1]["sha256"]
        file_route = inherit+"/artifact?revision="+approved+"&artifact=D1"
        code, content,_ = api("GET",file_route,bearer=inherit_token)
        assert code==200 and sha256(content).hexdigest()==item["sha256"]
        assert api("GET",file_route.replace(approved,hidden),bearer=inherit_token)[0]==404
        assert api("GET",file_route,bearer=token)[0]==404
        assert api("GET",route,bearer=inherit_token)[1]["files"][0]["id"]=="approved-document"
        print("Inheritance: original submitted blob, provenance and SHA checked; draft and summary denied.",flush=True)
        assert api("GET","/api/h/research/record?id="+hidden,cookie=reader)[0]==200
        assert api("POST","/api/h/research/evaluate?id="+hidden,{},cookie=reader)[0]==403

        def sync():
            blob=export(data,args.official_receipt)
            view=decode(blob)
            assert ingest(snapshot,BytesIO(blob))==view["sha256"]
            return view
        original=sync()
        raw=snapshot.read_bytes()
        assert set(original["content"]["research"])=={approved}
        assert all(term not in raw for term in (b"private-research-must-never-be-synced",b"published-online-only-do-not-copy",
                                                  b"private-model-session-never-synced",token.encode(),key.read_bytes()))
        browser("online")
        close_relay()
        assert b"AlphaQuant" in api("GET","/")[1]
        assert api("GET","/api/me/solutions")[0]==403
        assert api("GET","/api/me/solutions",cookie="alphaquant_snapshot=invalid")[0]==403
        assert api("GET","/api/me/solutions",cookie=offline)[0]==200
        assert not api("GET","/api/h/session",cookie=offline)[1]["backend_online"]
        publications=api("GET","/api/h/research/records",cookie=offline)[1]["admitted"]
        assert [record["id"] for record in publications]==[approved]
        assert api("GET","/api/h/research/record?id="+hidden,cookie=offline)[0]==404
        assert api("GET","/api/h/research/record?id="+no_share,cookie=offline)[0]==404
        assert api("POST","/api/h/register",READER)[0]==503
        assert api("POST","/api/h/research/connections",{},cookie=offline)[0]==503
        assert api("POST","/api/s/submissions",{},bearer=token)[0]==503
        expired_cookie=mint(secret(key),origin,READER["username"],int(time())-60,now=int(time())-300).split(";")[0]
        assert api("GET","/api/me/solutions",cookie=expired_cookie)[0]==403
        browser("offline")
        relay=switch(channel,backend)
        assert api("GET","/api/health")[1]["backend_online"]
        reopened=api("POST","/api/h/research/decision?id="+approved,{"decision":"reopen","reason":"fixture withdrawal","knowledge":[]},
                     cookie=manager,local=True)
        assert reopened[0]==200 and not sync()["content"]["research"]
        assert api("GET",file_route,bearer=inherit_token)[0]==404
        assert api("POST","/api/h/research/revoke",{"id":invite["id"]},cookie=reader)[0]==200
        assert api("GET","/api/s/connect",bearer=token)[0]==403
        entry="Caddy" if args.caddy else "Python fixture gateway"
        record={"environment":f"same-machine HTTPS test using {entry}, not Azure","uploads":uploaded,
                "verification":["origin guard and all roles","online authentication","independent static assets","draft and opt-out exclusion",
                                "offline authorization and expiry","offline mutations deny","online restoration and withdrawal","grant revocation"],
                "first_snapshot":original["sha256"],"withdrawal_snapshot":decode(snapshot.read_bytes())["sha256"]}
        (path/"audit-receipt.json").write_text(json.dumps(record,indent=2),encoding="utf-8")
        print("Local hybrid acceptance passed: HTTPS, offline read, safe writes and restoration.",flush=True)
    finally:
        close_relay()
        if gateway:
            gateway.shutdown()
            gateway.server_close()
        edge.shutdown()
        edge.server_close()
        for proc in reversed(processes):
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)


if __name__=="__main__":
    main()
