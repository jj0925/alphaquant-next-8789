"""Verify the real HTTP exchange on a disposable 8769 staging listener."""
import argparse
from hashlib import sha256
from pathlib import Path
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from uuid import uuid4

from evaluate_external_research import deterministic, ranked_auc
from scholar_external import ARM


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("entry", type=Path)
    args = parser.parse_args()
    origin = (args.entry / "review-url.txt").read_text().split("#")[0].strip().rstrip("/")

    def call(route, *, body=None, session=None, agent=None, method=None, expected=200):
        headers = {}
        if agent:
            headers["Authorization"] = "Bearer " + agent
        if session:
            headers["X-AlphaQuant-Session"] = session
        if method != "GET" and (body is not None or method):
            headers["Origin"] = origin
        if isinstance(body, bytes):
            headers["Content-Type"] = "application/octet-stream"
        elif body is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(body).encode()
        request = Request(origin + route, data=body, headers=headers, method=method)
        try:
            response = urlopen(request, timeout=30)
        except HTTPError as exc:
            response = exc
        with response:
            payload = response.read()
            assert response.code == expected, (route, response.code, expected, payload[:400])
            if "json" in response.headers.get("Content-Type", ""):
                return json.loads(payload)
            return payload

    account = "review-" + uuid4().hex[:10]
    credentials = {"username": account, "password": uuid4().hex + uuid4().hex[:5]}
    setup = args.entry / "human-admin.txt"
    if setup.exists() and call("/api/h/session")["setup_available"]:
        admin = call("/api/h/setup", body={**credentials, "bootstrap_code":setup.read_text().strip()}, expected=201)["session"]
    else:
        raise ValueError("Use a fresh staging account store.")
    observer = call("/api/h/register", body={"username":"observer","password":uuid4().hex}, expected=201)["session"]
    ref = {"solution_id":"home-aloan", "solution_revision":1}
    options = {"title":"Exchange fixture", "solutions":[ref], "hours":1, "local_resources":True}
    call("/api/h/research/connections", session=observer, body=options, expected=403)
    grant = call("/api/h/research/connections", session=admin, body=options, expected=201)
    agent = grant["token"]
    assert call("/api/s/connect", agent=agent)["solutions"] == [ref]
    assert call("/api/s/contract", agent=agent)["protocol"] == "srp.external.v1"
    solution = call("/api/s/solution?id=home-aloan&revision=1", agent=agent)
    assert len(solution["pieces"]) == 13 and len(solution["demonstrations"][0]["metrics"]) == 5
    res = "/api/s/resource?" + urlencode({"id":"home-aloan-mother","revision":"home-aloan-mother-v1","resource":"guide"})
    assert b"Scholar" in call(res, agent=agent)
    call(res.replace("guide","predictions"), agent=agent, expected=403)
    call("/api/h/research/records", agent=agent, expected=403)
    call("/api/s/discover", session=admin, expected=403)
    call("/api/s/solution?id=home-aloan&revision=2", agent=agent, expected=403)
    prediction = b"label,score\n0,0.1\n0,0.4\n1,0.4\n1,0.7\n"
    digest = sha256(prediction).hexdigest()
    note = {"bytes":len(prediction), "sha256":digest}
    assert call("/api/s/preflight", agent=agent, body={"artifacts":[note]})["missing"] == [digest]
    route = "/api/s/artifacts/" + digest
    call(route, agent=agent, method="PUT", body=prediction[:-1]+b"x", expected=400)
    call(route, agent=agent, method="PUT", body=prediction, expected=201)
    assert call("/api/s/preflight", agent=agent, body={"artifacts":[note]})["missing"] == []
    paper = {"format":"srp.external.v1", "title":"Synthetic exchange-only fixture", "area":"evaluation_validation",
             "tags":["reproduction"],"solutions":[ref], "arm":{key:"Synthetic software test only." for key in ARM},
             "changes":[{"solution":ref,"piece_id":"P10","piece_revision":1,"origin":"demonstration","action":"retain",
                         "description":"Software fixture only. No new scientific claim about the mother."}],
             "artifacts":[{"id":"A","kind":"predictions","name":"fixture.csv","purpose":"Synthetic parser test.",**note}],
             "claims":[{"id":"C","statement":"Tie-aware AUC test fixture.", "scope":"four synthetic rows","limits":"Software fixture.",
                        "metric":"ROC-AUC","value":0.875,"artifacts":["A"]}]}
    payload = {"idempotency_key":"staging-only","srp":paper}
    result = call("/api/s/submissions", agent=agent, body=payload, expected=201)
    assert call("/api/s/submissions", agent=agent, body=payload, expected=201) == result
    payload["srp"]["title"] += " altered"
    call("/api/s/submissions", agent=agent, body=payload, expected=409)
    payload["srp"]["title"] = "Synthetic exchange-only fixture"
    assert call("/api/s/knowledge", agent=agent) == []
    key = result["id"]
    records = call("/api/h/research/records", session=admin)
    assert [s["id"] for s in records["queue"]] == [key] and not records["admitted"] and not records["trash"]
    assert not call("/api/h/research/records", session=observer)["queue"]
    checks = deterministic(paper, args.entry / "exchange/blobs")
    assert [c["status"] for c in checks] == ["confirmed","confirmed"]
    assert ranked_auc([(0.1,0),(0.4,0),(0.4,1),(0.7,1)]) == 0.875
    call("/api/h/research/decision?id="+key, session=observer, body={"decision":"admit","reason":"Invalid","knowledge":[]}, expected=403)
    call("/api/h/research/decision?id="+key, session=admin, body={"decision":"admit","reason":"Too early","knowledge":[]}, expected=409)
    call("/api/h/research/revoke", session=admin, body={"id":grant["id"]})
    call("/api/s/connect", agent=agent, expected=403)
    print("HTTP fixture passed: account isolation, grant, catalog, 13 pieces, public/private Kaggle, permission, quota, hash, idempotency, queue, independent AUC and revocation.")


if __name__ == "__main__":
    main()
