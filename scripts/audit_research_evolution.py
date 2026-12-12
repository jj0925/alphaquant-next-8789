"""Exercise the evolution projection using an isolated exchange and the normal governance flow."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from audit_formal_research import ARM, REF
from m_demonstrations import Demonstrations
from m_solution_catalog import SolutionCatalog
from research_evolution import research_evolution
from scholar_formal import FormalScholar


def exercise(path):
    solutions = SolutionCatalog()
    store = FormalScholar(path, solutions, Demonstrations(solutions))
    person = lambda name, role: SimpleNamespace(username=name, role=role, private_read=False)
    owner = person("evolution-researcher", "reader")
    reader = person("observer", "reader")
    admin = person("reviewer", "admin")
    grant = store.create(owner, {"research_mode": "optimization"})
    auth = store.authenticate("Bearer " + grant["token"])
    ledger = path / "ledger"
    ledger.mkdir()
    (path / "verification-inputs.json").write_text(json.dumps({"kaggle":{"ledger":str(ledger)}}), encoding="utf-8")

    def submit(name, parents=(), with_artifact=True):
        artifacts = []
        if with_artifact:
            content = ("SK_ID_CURR,TARGET\n11," + str(int(sha256(name.encode()).hexdigest()[:6], 16) / 0x1000000) + "\n").encode()
            sha = sha256(content).hexdigest()
            store.upload(auth, sha, len(content), BytesIO(content))
            artifacts.append({"id":"A1","name":"candidate.csv","kind":"predictions",
                              "bytes":len(content),"sha256":sha,"purpose":"合成候選"})
        paper = {"format":"srp.external.v1","title":name,"area":"研究驗收","tags":["隔離核對"],
                 "arm":{key:"在固定的條件下比較研究方法。" for key in ARM},"solutions":[REF],
                 "changes":[],"artifacts":artifacts,"overview":{"contribution":"隔離驗收","findings":["核對。"]},
                 "references":[{"id":f"R{i}","title":"前序引用","source":revision}
                               for i,revision in enumerate(parents,1)],
                 "evidence":[],"claims":[{"id":"C1","statement":"合成測試","scope":"隔離環境","limits":"研究驗收",
                                          "evidence":[],"artifacts":[a["id"] for a in artifacts]}]}
        record = store.submit(auth, {"idempotency_key":name,"srp":paper})
        return record["id"], record["sha256"], artifacts

    def board(person):
        result = research_evolution(store, person)
        return result, {node["id"]:node for node in result["nodes"]}

    def evaluate(submission, tag, score=None):
        revision, _, artifacts = submission
        item = artifacts[0]
        receipt = {"id":"official","kind":"kaggle","artifact":item["id"],"sha256":item["sha256"],
                   "status":"confirmed" if score is not None else "partial",
                   "official":{"id":tag,"public":.81,"private":score,"competition":"home-credit-default-risk",
                               "candidate_sha256":item["sha256"]}}
        store.begin_evaluation(revision)
        store.finish_evaluation(revision, {"checks":[receipt],"recommendation":"admit"})

    def govern(revision, action):
        store.set_decision(admin, revision, {"decision":action,"reason":"隔離治理驗收","knowledge":[]})

    first, second = submit("較早的候選"), submit("另一項獨立候選")
    merged = submit("第三項融合候選",(first[0],second[0]))
    assert len(board(reader)[1]) == 0
    assert set(board(owner)[1]) == {first[0],second[0],merged[0]}
    assert all(not e["dependency"] for e in board(owner)[0]["edges"])
    evaluate(first,"201",.801)
    evaluate(second,"202",.79)
    evaluate(merged,"203")
    assert board(admin)[0]["best"] is None
    govern(first[0],"admit")
    govern(second[0],"admit")
    govern(merged[0],"admit")
    assert board(reader)[0]["best"] == first[0]

    sha = merged[2][0]["sha256"]
    (ledger/(sha+".json")).write_text(json.dumps({"id":"203","public":.82,"private":.805,
        "candidate_sha256":sha,"state":"COMPLETE","competition":"home-credit-default-risk"}),encoding="utf-8")
    assert board(reader)[0]["best"] == merged[0]

    def pin(record):
        return {"revision":record[0],"srp_sha256":record[1],"artifact":"A1","sha256":record[2][0]["sha256"]}
    sidecar = path / "evolution-reviewed.v1.json"
    entries = [{"id":"merge-"+parent[0], "state":"reviewed","kind":"reuse","summary":"有來源的合成融合",
                "parent":parent[0],"node":merged[0],"evidence":[pin(parent),pin(merged)]} for parent in (first,second)]
    def publish():
        sidecar.write_text(json.dumps({"version":1,"entries":entries}),encoding="utf-8")
    publish()
    edges = board(reader)[0]["edges"]
    assert len(edges) == 2 and all(e["confirmedUse"] and len(e["details"]) == 2 for e in edges)
    entries[0]["evidence"][0]["srp_sha256"] = "0" * 64
    publish()
    assert sum(edge["confirmedUse"] for edge in board(reader)[0]["edges"]) == 1
    govern(merged[0],"reopen")
    result, nodes = board(reader)
    assert result["best"] == first[0] and merged[0] not in nodes and not result["edges"]
    assert merged[0] in board(owner)[1]
    govern(merged[0],"request_material")
    assert board(owner)[1][merged[0]]["status"]=="needs_material"
    govern(first[0],"reopen")
    govern(first[0],"reject")
    assert first[0] not in board(admin)[1]
    print("Lifecycle passed: submission, visibility, verification, admit, refreshed best, merge, stale annotation, reopen, request material and rejection.")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="aq-evolution-audit-") as directory:
        exercise(Path(directory))
