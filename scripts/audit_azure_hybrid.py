"""Verify upload and permission behavior through a deployed Azure TLS endpoint."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPSConnection
from http.cookies import SimpleCookie
import json
from pathlib import Path
import secrets
from time import monotonic, time
from urllib.parse import urlsplit

from cloud_edge import COOKIE, https_origin, mint, secret
from scholar_external import ARM


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("origin")
    cli.add_argument("evidence", type=Path)
    cli.add_argument("--gib", action="store_true")
    cli.add_argument("--mib", nargs="+", type=int, choices=(1,10,100), default=(1,10,100))
    cli.add_argument("--block", type=Path, help="Reuse an existing 1 MiB synthetic QA block")
    cli.add_argument("--offline-key", type=Path, help="Test Azure fallback with an expired synthetic reading ticket")
    args = cli.parse_args()
    origin = https_origin(args.origin)
    host = urlsplit(origin).netloc
    evidence = args.evidence
    account = json.loads((evidence / "reader.json").read_bytes())
    record = {"origin": origin, "scope": "laptop through public Azure endpoint",
              "checked_at": datetime.now(timezone.utc).isoformat(), "uploads": []}

    def api(method, route, payload=None, *, bearer=None, cookie=None):
        conn = HTTPSConnection(host, timeout=30)
        headers = {"Origin": origin}
        if cookie:
            headers["Cookie"] = cookie
        if bearer:
            headers["Authorization"] = "Bearer " + bearer
        if payload is not None:
            headers["Content-Type"] = "application/json"
        try:
            conn.request(method, route, json.dumps(payload).encode() if payload is not None else None, headers)
            reply = conn.getresponse()
            raw = reply.read()
            result = json.loads(raw) if "application/json" in reply.headers.get("Content-Type", "") else raw
            return reply.status, result, reply.headers
        finally:
            conn.close()

    def checked(method, route, expected, *params, **kwargs):
        result = api(method, route, *params, **kwargs)
        if result[0] != expected:
            raise RuntimeError(f"{method} {route} returned {result[0]}, expected {expected}")
        return result[1:]

    if args.offline_key:
        saved = json.loads((evidence / "reader-desktop.json").read_bytes())
        offline = next(c["name"]+"="+c["value"] for c in saved["cookies"] if c["name"]==COOKIE)
        session = checked("GET", "/api/h/session", 200, cookie=offline)[0]
        assert session["role"] == "reader" and not session["backend_online"] and session["last_sync"]
        assert b"AlphaQuant" in checked("GET", "/", 200)[0]
        checked("GET", "/api/me/solutions", 403)
        expiry = int(time()) - 1
        expired = mint(secret(args.offline_key), origin, account["username"], expiry, now=expiry-60).split(";")[0]
        checked("GET", "/api/me/solutions", 403, cookie=expired)
        solution = checked("GET", "/api/me/solution?id=home-aloan&revision=1", 200, cookie=offline)[0]
        assert len(solution["pieces"]) == 13
        demos = checked("GET", "/api/me/demonstrations?id=home-aloan&revision=1", 200, cookie=offline)[0]
        assert any(item["id"] == "home-aloan-mother" for item in demos)
        records = checked("GET", "/api/h/research/records", 200, cookie=offline)[0]
        assert not any(records[name] for name in ("queue","trash","submissions","connections"))
        for route in ("/api/h/session", "/api/h/register", "/api/h/research/connections", "/api/s/submissions"):
            checked("POST", route, 503, {}, cookie=offline)
        _, cleared = checked("POST", "/api/h/logout", 200, cookie=offline)
        cleared_cookies = cleared.get_all("Set-Cookie", [])
        assert len(cleared_cookies) == 2 and all("Max-Age=0" in value for value in cleared_cookies)
        offline_receipt = {"origin":origin, "last_sync":session["last_sync"], "pieces":len(solution["pieces"]),
                           "demonstrations":len(demos), "published":len(records["admitted"]),
                           "unauthenticated":403, "expired":403, "mutations":503, "logout":200}
        (evidence / "offline-receipt.json").write_text(json.dumps(offline_receipt, indent=2), encoding="utf-8")
        print("Azure offline snapshot, expiry and write rejection verified.", flush=True)
        return

    assert checked("GET", "/api/health", 200)[0]["backend_online"]
    checked("GET", "/api/me/solutions", 403)
    checked("GET", "/api/h/research/records", 403)
    assert checked("GET", "/api/cloud/meta", 200)[0]["last_sync"]
    session, headers = checked("POST", "/api/h/session", 200, account)
    assert session["role"] == "reader" and "no-store" in headers["Cache-Control"]
    cookies = SimpleCookie()
    for header in headers.get_all("Set-Cookie", []):
        cookies.load(header)
    assert all(c["secure"] and c["httponly"] for c in cookies.values())
    human = "; ".join(k + "=" + c.value for k, c in cookies.items())
    invite = checked("POST", "/api/h/research/connections", 201, {}, cookie=human)[0]
    assert invite["invitation_url"].startswith(origin + "/api/s/connect#")
    token = invite["invitation_url"].split("#", 1)[1]
    grant = {"bearer": token}
    guide = "/api/s/resource?id=home-aloan-mother&revision=home-aloan-mother-v1&resource=published-guide"
    ref = {"solution_id": "home-aloan", "solution_revision": 1}
    try:
        assert checked("GET", "/api/s/connect", 200, **grant)[0]["base_url"] == origin
        assert checked("GET", "/api/s/contract", 200, **grant)[0]["protocol"] == "srp.external.v1"
        assert len(checked("GET", "/api/s/solution?id=home-aloan&revision=1", 200, **grant)[0]["pieces"]) == 13
        assert checked("GET", guide, 200, **grant)[0]["version"] == "home-aloan-mother-v1"
        checked("GET", guide.replace("published-guide", "predictions"), 403, **grant)
        checked("GET", "/api/s/solution?id=home-aloan&revision=2", 403, **grant)
        checked("GET", "/api/h/research/records", 403, **grant)
        if args.block and args.block.stat().st_size != 2**20:
            raise ValueError("The synthetic block must be exactly 1 MiB.")
        block = args.block.read_bytes() if args.block else secrets.token_bytes(2**20)
        sizes = [*args.mib, 1024] if args.gib else args.mib
        for mib in sizes:
            if mib == 1024 and not any(item["mib"] == 100 and item["seconds"] <= 90 for item in record["uploads"]):
                record["gib_skipped"] = "The 100 MiB test did not demonstrate suitable bandwidth"
                break
            size = mib * len(block)
            h = sha256()
            for _ in range(mib):
                h.update(block)
            digest = h.hexdigest()
            result = checked("POST", "/api/s/preflight", 200, {"artifacts": [
                {"sha256": digest, "bytes": size}]}, **grant)[0]
            assert result["allowed"], f"Upload preflight denied for {mib} MiB"
            conn = HTTPSConnection(host, timeout=90)
            try:
                conn.putrequest("PUT", "/api/s/artifacts/" + digest)
                conn.putheader("Authorization", "Bearer " + token)
                conn.putheader("Content-Type", "application/octet-stream")
                conn.putheader("Content-Length", str(size))
                conn.endheaders()
                started = monotonic()
                for _ in range(mib):
                    conn.send(block)
                sent = monotonic()
                conn.sock.settimeout(2400)
                reply = conn.getresponse()
                data = json.loads(reply.read())
                assert reply.status == 201 and data["bytes"] == size, (reply.status, data)
                record["uploads"].append({"mib": mib, "sha256": digest, "http_status":reply.status,
                                          "seconds": round(monotonic()-started, 3),
                                          "awaiting_receipt_seconds":round(monotonic()-sent, 3)})
                (evidence / "transfer-receipt.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
                print(f"Azure HTTPS streamed {mib} MiB to 8769.", flush=True)
            finally:
                conn.close()
        item = record["uploads"][0]
        srp = {"format":"srp.external.v1", "title":"Hybrid Cloud V1 Azure 交換驗收（合成測試）",
               "area":"evaluation_validation","tags":["engineering-fixture"],
               "arm":{name:"Azure HTTPS 工程驗收，內容為合成樣本。" for name in ARM},
               "solutions":[ref], "changes":[{"solution":ref,"piece_id":"P10","piece_revision":1,
                 "origin":"human","action":"retain","description":"流程驗收，未進行實驗。"}],
               "artifacts":[{"id":"D1","name":"transport-probe.bin","kind":"data",
                 "bytes":item["mib"]*2**20,"sha256":item["sha256"],"purpose":"隨機位元組傳輸核驗。"}],
               "claims":[{"id":"C1","statement":"完整接收合成附件。","scope":"平台驗收",
                          "artifacts":["D1"],"limits":"沒有科研結論。"}]}
        payload = {"idempotency_key": "azure-transport-" + secrets.token_hex(10), "srp":srp}
        received = checked("POST", "/api/s/submissions", 201, payload, **grant)[0]
        assert checked("POST", "/api/s/submissions", 201, payload, **grant)[0]["id"] == received["id"]
        owned = checked("GET", "/api/h/research/records", 200, cookie=human)[0]
        assert received["id"] in {item["id"] for item in owned["submissions"]}
        assert received["id"] not in {item["id"] for item in owned["admitted"]}
        record["submission"] = received["id"]
    finally:
        checked("POST", "/api/h/research/revoke", 200, {"id":invite["id"]}, cookie=human)
        checked("GET", "/api/s/connect", 403, **grant)
        record["grant_revoked"] = True
        (evidence / "transfer-receipt.json").write_text(json.dumps(record, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
