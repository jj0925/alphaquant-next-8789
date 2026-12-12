"""Exercise mode receipts and the existing evaluator with a fixture model response."""
import argparse
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from unittest.mock import patch

from audit_formal_research import ARM, REF
from evaluate_external_research import POLICY, evaluate
from m_demonstrations import Demonstrations
from m_solution_catalog import SolutionCatalog
from scholar_external import canonical, token_hash
from scholar_formal import FormalScholar
from scholar_modes import MODES, VERSION, prompt
from scholar_reader_labels import display_context
from types import SimpleNamespace


def audit(data):
    solutions = SolutionCatalog()
    store = FormalScholar(data, solutions, Demonstrations(solutions))
    account = SimpleNamespace(username="mode-audit", role="reader", private_read=False)
    paper = {"format":"srp.external.v1", "title":"合成模式驗收", "area":"評估驗證", "tags":["合成案例"],
             "arm":{k:"模式測試保留可追溯的實驗與限制。" for k in ARM},
             "solutions":[REF], "changes":[], "artifacts":[], "claims":[
                 {"id":"C1", "statement":"合成文件引用驗收", "scope":"測試資料", "limits":"非科研結果",
                  "artifacts":[], "evidence":["E1"]}],
             "overview":{"contribution":"測試", "findings":["合成結果"]},
             "references":[{"id":"R1","title":"測試文件","source":"測試資料"}],
             "evidence":[{"id":"E1","title":"測試證據","detail":"引用索引測試","references":["R1"],"artifacts":[]}]}
    for mode in MODES:
        grant = store.create(account, {"research_mode": mode})
        auth = store.authenticate("Bearer " + grant["token"])
        assert store.discover(auth)["research_mode"] == mode
        assert store.guidance(auth)["mode_guidance"] == prompt()["modes"][mode]
        assert store.guidance(mode=mode)["mode_guidance"] == store.guidance(auth)["mode_guidance"]
        wrong = deepcopy(paper)
        wrong["research_mode"] = next(m for m in MODES if m != mode)
        assert store.validate_draft(auth, {"idempotency_key":"wrong", "srp":wrong})["errors"][0]["field"] == "srp.research_mode"
        try:
            store.submit(auth, {"idempotency_key":"wrong", "srp":wrong})
        except ValueError:
            pass
        else:
            raise AssertionError("Mode spoofing was accepted")
        body = {"idempotency_key":"draft", "srp":paper}
        assert store.validate_draft(auth, body)["ready_to_submit"]
        receipt = store.submit(auth, body)
        assert receipt["research_mode"] == mode and receipt["mode_guidance_version"] == VERSION
        rotation = store.connection_action(account, "rotate", {"id":grant["id"]})
        assert rotation["research_mode"] == mode
        modified = store.connection_action(account, "update", {"id":grant["id"],"title":"下一階段",
                         "solutions":[REF],"hours":6,"local_resources":False,"research_mode":wrong["research_mode"]})
        with store.connect() as db:
            assert not db.execute("select 1 from grants where token=?", (token_hash(rotation["token"]),)).fetchone()
        new_auth = store.authenticate("Bearer " + modified["token"])
        assert store.discover(new_auth)["research_mode"] == wrong["research_mode"]
        assert store.submit(new_auth, body) == receipt
        revision = receipt["id"]
        sealed = store.begin_evaluation(revision)
        assert sealed["research_mode"] == mode
        policy = json.loads((POLICY / "rubric.json").read_bytes())
        result = {"summary":"合成驗收", "recommendation":"request_material", "knowledge":[],
                  "dimensions":[{"id":item["id"],"score":None,"status":"not_assessed",
                                 "reason":"合成驗收", "evidence":[], "limitation":"沒有模型呼叫"}
                                for layer in policy["layers"] for item in layer["dimensions"]]}
        def simulated(prompt_text, *, timeout):
            supplied = json.loads("{" + prompt_text.split("\n\n{", 1)[1])
            assert supplied["research_context"]["research_mode"] == mode
            assert supplied["research_context"]["mode_guidance_version"] == VERSION
            assert supplied["rubric"] == policy
            return {"status":"completed","messages":[{"text":canonical(result)}],
                    "usage":None,"thread":"fixture"}
        with patch("evaluate_external_research.CodexTransport") as factory:
            instance = factory.return_value
            instance.side_effect = simulated
            instance.config = {"transport":"fixture"}
            evaluate(store, revision, sealed)
        record = store.read_record(account, revision)
        assert record["evaluation"]["research_context"]["research_mode"] == mode
        assert record["srp"]["research_mode"] == mode
        cite = {**paper, "references":[{"id":"R1", "title":"相關主張", "source":"AlphaQuant 稿件 revision " + revision + " C1"}]}
        with store.connect() as db:
            assert display_context(store, db, account, cite)["references"]["R1"]["claims"][0]["id"] == "C1"
            stranger = SimpleNamespace(username="unrelated", role="reader")
            assert display_context(store, db, stranger, cite)["references"] == {}
        if mode == "optimization":
            text = b"fixture evidence"
            digest = sha256(text).hexdigest()
            optimization = store.create(account, {"research_mode":"optimization"})
            opt_auth = store.authenticate("Bearer " + optimization["token"])
            store.upload(opt_auth, digest, len(text), BytesIO(text))
            minimal = {k:v for k,v in paper.items() if k not in ("overview","references","evidence")}
            minimal["artifacts"] = [{"id":"A1","sha256":digest,"bytes":len(text),
                                     "name":"evidence.txt","kind":"document","purpose":"合成核驗"}]
            minimal["claims"] = [{**{k:v for k,v in paper["claims"][0].items() if k != "evidence"}, "artifacts":["A1"]}]
            assert store.submit(opt_auth, {"idempotency_key":"minimal","srp":minimal})["research_mode"] == mode
    print("Three modes, preview, anti-spoofing, rotation, idempotency, sealed SRP and actual E assembly verified with a fixture response.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    audit(args.out)
