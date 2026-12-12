"""Disposable H projection lifecycle and permission tests using the actual SRP store."""
import hashlib
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from audit_formal_research import ARM, REF
from h_progress import progress, reported_blend, claim_state
from m_demonstrations import Demonstrations
from m_solution_catalog import SolutionCatalog
from scholar_formal import FormalScholar


def test_progress(path):
    solutions = SolutionCatalog()
    store = FormalScholar(path, solutions, Demonstrations(solutions))
    owner = SimpleNamespace(username="audit-source", role="reader", private_read=False)
    reader = SimpleNamespace(username="audit-reader", role="reader", private_read=False)
    admin = SimpleNamespace(username="audit-admin", role="admin", private_read=True)
    grant = store.create(owner, {"research_mode": "optimization"})
    auth = store.authenticate("Bearer " + grant["token"])
    ledger = path / "fixture-ledger"
    ledger.mkdir()
    (path / "verification-inputs.json").write_text(json.dumps({"kaggle": {
        "allow_submit":False, "ledger": str(ledger)}}), encoding="utf-8")

    def submit(title, nonce, reference="公開測試設計", with_attachment=False):
        artifacts = []
        if with_attachment:
            content = b"SK_ID_CURR,TARGET\n11,0.4\n22,0.8\n"
            own_sha = hashlib.sha256(content).hexdigest()
            store.upload(auth, own_sha, len(content), BytesIO(content))
            artifacts.append({"id":"A1","name":"fixture.csv","bytes":len(content),"sha256":own_sha,
                              "kind":"predictions","purpose":"隔離流程測試"})
        paper = {"format":"srp.external.v1", "title":title, "area":"還款窗口", "tags":["科研測試"],
                 "arm":{k:"固定同一種比較條件，測試尚未確認的近期窗口假說。" for k in ARM},
                 "solutions":[REF],"changes":[],"artifacts":artifacts,
                 "claims":[{"id":"C1","statement":"本研究試驗一個尚未確認的窗口。","scope":"合成樣本",
                            "limits":"沒有真實科研推論","artifacts":[a["id"] for a in artifacts],"evidence":["E1"]}],
                 "overview":{"contribution":"流程核對","findings":["同一種窗口可以有不同結果。"]},
                 "references":[{"id":"R1","title":"有明示證據的科研來源","source":reference}],
                 "evidence":[{"id":"E1","title":"比較","detail":"可用來源定位結果。",
                              "references":["R1"],"artifacts":[a["id"] for a in artifacts]}]}
        receipt = store.submit(auth, {"idempotency_key":nonce,"srp":paper})
        return receipt["id"], artifacts[0]["sha256"] if artifacts else None

    def read(account):
        data = progress(store, account)
        return data, {x["id"]:x for x in data["research"]}

    def evaluate(ident, checks=(), score=3):
        store.begin_evaluation(ident)
        store.finish_evaluation(ident, {"checks":list(checks),"recommendation":"request_material",
            "layers":[{"title":"客觀可信度","score":score,"scored":2,"total":3}]})

    def decision(ident, action, knowledge=()):
        store.set_decision(admin, ident, {"decision":action,"reason":"隔離環境中的人類處置驗收",
                                         "knowledge":list(knowledge)})

    first, checksum = submit("從未列入 H 的新稿：近期還款窗口", "fresh", with_attachment=True)
    second, _ = submit("同名近期還款窗口的相似主題", "similar")
    for who in (admin,owner):
        result, cards = read(who)
        assert set(cards)=={first,second} and cards[first]["status"]["governance"]=="等待評估"
        assert cards[second]["edges"]==[] and result["comparisons"]==[]
    assert not read(reader)[1]

    pair = {"id":"recipe:q","kind":"paired_auc","status":"confirmed","claim":"C1",
            "trusted_sha256":"1"*64,"protocol":{"dataset":"test-version","split":"test-fold","seed":148},
            "aggregation":"mean_fold","baseline":.62,"candidate":.74}
    official = {"id":"recipe:official","kind":"kaggle","status":"partial","artifact":"A1","sha256":checksum,
                "official":{"id":"771","public":.73,"private":None,"candidate_sha256":checksum,
                            "competition":"home-credit-default-risk"}}
    evaluate(first,[pair,official])
    evaluate(second,[{**pair,"trusted_sha256":"2"*64,"protocol":{"dataset":"other","split":"test-fold","seed":148}}])
    result,cards=read(owner)
    assert cards[first]["status"]["scores"][0]["score"]==3
    assert cards[first]["claims"][0]["state"]=="可信逐筆 AUC"
    assert "可信逐筆" not in claim_state([{**pair,"status":"partial"}],"C1")
    assert claim_state([pair,{**pair,"status":"inconsistent"}],"C1")=="證據不一致"
    blend = {"members":["tree","nn"],"weights":[0.8,0.19]}
    document = {"kaggle_candidate":blend, "frozen_recipe":{"mix":blend}}
    display = reported_blend(document, {"artifact":"A2"})
    assert display["reported"] and abs(sum(m["weight"] for m in display["models"])-1)<1e-9
    assert not {"official","recipe","parent"} & display.keys()
    assert not reported_blend({**document,"frozen_recipe":{"mix":blend,"duplicate":blend}}, {})
    assert not reported_blend({**document,"kaggle_candidate":{**blend,"weights":[.8,.2]}}, {})
    assert len(result["comparisons"])==2
    assert not result["official"]
    decision(first,"admit",["C1"])
    decision(second,"admit",["C1"])
    result,cards=read(reader)
    assert cards[first]["claims"][0]["accepted"] and len(cards)==2
    assert result["official"]["home-credit-default-risk"][0]["private"] is None

    (ledger/(checksum+".json")).write_text(json.dumps({
        "id":"771","public":.73,"private":.72,"candidate_sha256":checksum,
        "state":"COMPLETE","competition":"home-credit-default-risk"}),encoding="utf-8")
    assert read(reader)[0]["official"]["home-credit-default-risk"][0]["private"]==.72

    extension, _ = submit("另一次試驗", "edge", "AlphaQuant 稿件 revision " + first + " C1")
    evaluate(extension)
    decision(extension,"admit")
    assert read(reader)[1][extension]["edges"][0]["id"]==first
    stored = list((path/"h-progress-cache").glob("*/*.json"))
    assert len(stored)==3
    decision(first,"reopen")
    result,cards=read(reader)
    assert first not in cards and cards[extension]["edges"]==[] and not result["official"]
    assert "從未列入 H 的新稿" not in json.dumps(result,ensure_ascii=False)
    assert len(list((path/"h-progress-cache").glob("*/*.json")))==3
    assert read(owner)[1][first]["claims"][0]["accepted"] is False
    decision(first,"reject")
    assert first not in read(admin)[1]

    # A damaged cache must be rebuilt from the immutable manuscript.
    for cache in stored:
        cache.write_bytes(b"bad")
    assert "idea" in read(reader)[1][extension]["text"]
    print("Progress integration passed: unseen submissions, safe missing data, evidence scope, official refresh, "
          "live governance and role filtering, no similarity edges, and cache recovery.")


if __name__=="__main__":
    with TemporaryDirectory(prefix="aq-h-new-srp-") as name:
        test_progress(Path(name))
