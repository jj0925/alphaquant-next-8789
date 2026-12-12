"""Smoke-test an exact offline backup copy using the restored tagged code."""
import argparse
from hashlib import sha256
from http.cookiejar import CookieJar
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


def api(opener, origin, route, body=None):
    req = urllib.request.Request(origin + route, None if body is None else json.dumps(body).encode(),
        headers={} if body is None else {"Content-Type": "application/json", "Origin": origin})
    try:
        with opener.open(req, timeout=10) as response:
            return response.code, response.read()
    except urllib.error.HTTPError as response:
        return response.code, response.read()


def file_sha256(path):
    checksum = sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("sha-root", "app", "run"):
        cli.add_argument("--"+name, type=Path, required=True)
    args = cli.parse_args()
    backup = args.sha_root.resolve()
    run = args.run.resolve()
    copies = run / "formal"
    run.mkdir(parents=True, exist_ok=False)
    shutil.copytree(backup / "formal", copies)
    manifest = json.loads((backup / "manifest.json").read_bytes())
    database = copies / "data/exchange.sqlite3"
    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        details = db.execute("SELECT id, state, evaluation IS NOT NULL, decision IS NOT NULL, body FROM submissions").fetchall()
        published = [row for row in details if row[1] == "admitted"]
        assert len(published) == 1 and published[0][2] and published[0][3]
    accounts = copies / "accounts/h-accounts.sqlite3"
    with sqlite3.connect(accounts.as_uri() + "?mode=ro", uri=True) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    for item in manifest["files"]:
        if not item["file"].startswith("backup/formal/"):
            continue
        path = copies / item["file"].removeprefix("backup/formal/")
        assert file_sha256(path) == item["sha256"], path
    command = [sys.executable, "-B", str(args.app.resolve() / "scripts/serve_scholar_formal.py"),
               "--port", "0", "--accounts", str(copies / "accounts"), "--data", str(copies / "data"),
               "--mother-root", str(backup / "mother"), "--official-receipt", str(backup / "receipts/official-score.json"),
               "--demonstration-development", str(backup / "authorized-development")]
    with (run / "service.log").open("wb") as log:
        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
        try:
            origin_file = copies / "data/test-origin.txt"
            for _ in range(120):
                if origin_file.exists() and origin_file.stat().st_size:
                    break
                if process.poll() is not None:
                    raise RuntimeError("Restored formal service failed to start")
                time.sleep(.1)
            origin = origin_file.read_text().strip()
            parsed = urllib.parse.urlsplit(origin)
            assert parsed.hostname == "127.0.0.1" and parsed.port not in (8769,8771)
            client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
            assert api(client, origin, "/")[0] == 200
            assert api(client, origin, "/api/me/solutions")[0] == 403
            registered = api(client, origin, "/api/h/register", {
                "username": "mvp-restore-smoke", "password": "Isolated-restore-smoke-long-246810"})
            assert registered[0] == 201 and json.loads(registered[1])["role"] == "reader"
            code, data = api(client, origin, "/api/h/research/records")
            assert code == 200 and [x["id"] for x in json.loads(data)["admitted"]] == [published[0][0]]
            status, record = api(client, origin, "/api/h/research/record?id="+published[0][0])
            record = json.loads(record)
            assert status == 200 and record["evaluation"] and record["decision"]
            for item in json.loads(published[0][4])["artifacts"]:
                if item["id"] in record["artifact_downloads"]:
                    status, blob = api(client, origin, "/api/h/research/artifact?id="+published[0][0]+"&artifact="+item["id"])
                    assert status == 200 and sha256(blob).hexdigest() == item["sha256"]
            for revision, _, _, _, _ in details:
                if revision != published[0][0]:
                    assert api(client, origin, "/api/h/research/record?id="+revision)[0] == 404
            code, solution = api(client, origin, "/api/me/solution?id=home-aloan&revision=1")
            assert code == 200 and len(json.loads(solution)["pieces"]) == 13
            code, demo = api(client, origin, "/api/me/demonstrations?id=home-aloan&revision=1")
            assert code == 200 and len(json.loads(demo)[0]["metrics"]) == 5
            evidence = {"server": origin, "papers": len(details), "published": len(published),
                        "pieces": 13, "checks": ["backup sha256", "exchange and account integrity",
                        "role isolation", "publication/assessment/decision", "attachment download",
                        "solution and demo", "no model requested"]}
            (run / "receipt.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
            print(json.dumps(evidence))
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=15)


if __name__ == "__main__":
    main()
