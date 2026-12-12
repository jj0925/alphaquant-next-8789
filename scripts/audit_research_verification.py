"""Offline and disposable acceptance of the verification pipeline."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json

from evaluate_external_research import deterministic
from research_verification import digest_file, preflight
from research_verification_services import BoundedProgram, Services, kaggle_score


def main(root):
    blobs = root / "blobs"
    blobs.mkdir()

    def attachment(name, content):
        if isinstance(content, (list, dict)):
            content = json.dumps(content)
        path = root / name
        path.write_text(content, encoding="utf-8", newline="")
        digest = digest_file(path)
        path.replace(blobs / digest)
        return {"id": name.split(".")[0], "sha256": digest, "bytes": len(content.encode()),
                "name": name, "kind": "data"}

    candidate = attachment("predictions.csv", "id,fold,seed,baseline,candidate,label\n"
                           "4,1,7,0.9,0.9,0\n2,0,7,0.9,0.9,0\n1,0,7,0.7,0.3,1\n3,1,7,0.7,0.3,1\n")
    wrong_fold = attachment("bad.csv", "id,fold,seed,score\n1,1,7,0.7\n2,0,7,0.9\n3,1,7,0.7\n4,1,7,0.9\n")
    labels = root / "trusted.csv"
    labels.write_text("ID,label,fold,A,B\n1,0,0,0.7,0.3\n2,1,0,0.9,0.9\n"
                      "3,0,1,0.7,0.3\n4,1,1,0.9,0.9\n", encoding="ascii")
    identity = {"solution_id":"arbitrary-solution", "solution_revision":8}
    protocol = {"dataset":"snapshot-2", "split":"dev-v8", "seed":7}
    resource = {"enabled":True, "path":str(labels), "sha256":digest_file(labels), "rows":4,
                "protocol":protocol, "aggregations":["pooled_oof","mean_fold"], "solutions":[identity],
                "score_columns":["A", "B"]}
    report = attachment("measures.json", {"before":.5,"after":.6})
    denominator = attachment("example.json", [
        {"age":age,"visible":value} for age,value in zip([15,12,15,10,7,4,4], [0,7,9,None,None,2,None])
    ])
    w90 = attachment("window.json", [{"days":140,"days_past_due":14}, {"days":160,"days_past_due":0}])
    paper = {"solutions":[identity], "claims":[{"id":"C1","artifacts":["predictions","bad"]},
             {"id":"C2","artifacts":["measures"]},{"id":"C3","artifacts":["example"]},
             {"id":"C4","artifacts":["window"]}],
             "artifacts":[candidate,wrong_fold,report,denominator,w90], "verification":[
                 {"id":"paired","claim":"C1","kind":"paired_auc","artifact":"predictions","resource":"test",
                  "protocol":protocol,"aggregation":"pooled_oof","expected":0},
                 {"id":"bad-fold","claim":"C1","kind":"auc","artifact":"bad","resource":"test",
                  "protocol":protocol,"aggregation":"mean_fold","expected":1},
                 {"id":"blend","claim":"C1","kind":"blend","resource":"test","protocol":protocol,
                  "aggregation":"mean_fold","weights":{"A":1,"B":1},"baseline_weights":{"A":1},"expected":0},
                 {"id":"delta","claim":"C2","kind":"aggregate","artifact":"measures","operation":"difference",
                  "pointer":"/before","candidate":"/after","expected":.1},
                 {"id":"denominator","claim":"C3","kind":"sandbox","artifact":"example","question":"分母"},
                 {"id":"w90","claim":"C4","kind":"sandbox","artifact":"window","question":"W90"}]}
    registry = {"resources":{"test":resource}, "sandbox":{}}
    receipts = {row["id"]:row for row in deterministic(paper, blobs, registry=registry, revision="fixture", attempt=root)}
    assert receipts["recipe:paired"]["status"] == "confirmed" and receipts["recipe:paired"]["candidate"] == 1
    assert receipts["recipe:paired"]["interval"]["lower"] == 0
    assert receipts["recipe:bad-fold"]["status"] == "insufficient"
    assert receipts["recipe:blend"]["interval"]["status"] == "not_assessed"
    assert receipts["recipe:delta"]["status"] == "partial"
    assert receipts["recipe:denominator"]["status"] == "not_assessed"
    forbidden = deepcopy(paper)
    forbidden["solutions"] = [{"solution_id":"other", "solution_revision":1}]
    unauthorized = deterministic(forbidden, blobs, registry=registry, revision="fixture", attempt=root)
    assert next(row for row in unauthorized if row["id"] == "recipe:paired")["status"] == "insufficient"
    one_draft = preflight(paper, [report["sha256"]], {}, blobs)
    assert one_draft["advisory"] and any("尚未上傳" in note for item in one_draft["checks"] for note in item["notes"])
    assert "snapshot-2" not in json.dumps(one_draft, ensure_ascii=False)

    def demo(asset, spec, outputs):
        entry = {"fixture":{"artifact":asset["id"],"sha256":asset["sha256"],"spec":spec}}
        recipe = next(item for item in paper["verification"] if item["id"] == spec)
        result = Services.sandbox(entry, paper, "fixture", recipe, blobs/asset["sha256"], root,
                                  planner=lambda *_: ({"reason":"只檢驗局部樣本","outputs":outputs},{"transport":"fixture"}))
        assert result["status"] == "partial", result
        assert (root / ("local-check-" + spec + ".json")).is_file()
        return result["actual"]

    mature = ["ge", ["field", "age"], 7]
    visible = ["not", ["eq", ["field", "visible"], None]]
    within = ["and", mature, visible]
    assert demo(denominator, "denominator", {
        "mature":["count",mature], "settled":["count",within],
        "late_mature":["count",["and",mature,["if",visible,["gt",["field","visible"],7],True]]],
        "late_settled":["count",["if",within,["gt",["field","visible"],7],False]]
    }) == {"mature":5,"settled":3,"late_mature":3,"late_settled":1}
    recent = ["le", ["field","days"], 90]
    assert demo(w90, "w90", {"recent":["count",recent], "filled":["sum",["field","days_past_due"],recent],
                           "missing":["if",["eq",["count",recent],0],None,1]}) == {
                               "recent":0,"filled":0,"missing":None}
    try:
        BoundedProgram([]).run({"bad":["open","credentials"]})
    except ValueError:
        pass
    else:
        raise AssertionError("Program accepted an unknown action.")

    official = attachment("candidate.csv", "SK_ID_CURR,TARGET\n12,0.4\n34,0.8\n")
    template = root / "template.csv"
    template.write_text("SK_ID_CURR,TARGET\n34,0.5\n12,0.5\n", encoding="ascii")
    config = {"template":str(template), "template_sha256":digest_file(template), "allow_submit":True,
              "executable":"fixture", "ledger":str(root/"ledger"), "limits":{"submissions":1}}
    calls = []
    header = "ref,fileName,date,description,status,publicScore,privateScore\n"
    def fake(_, arguments):
        if arguments[0] == "submission-limits":
            return SimpleNamespace(returncode=0, stdout='{"numAllowedNow":1}', stderr="")
        if arguments[0] == "submit":
            calls.append(arguments[-1])
            return SimpleNamespace(returncode=0, stdout="Submission ref: 12345", stderr="")
        row = ("12345,candidate.csv,2026-12-03," + calls[0] + ",SubmissionStatus.COMPLETE,0.61,0.60\n") if calls else ""
        return SimpleNamespace(returncode=0, stdout=header+row, stderr="")
    for _ in range(2):
        result = kaggle_score(config, paper, "fixture", official, blobs/official["sha256"], "C1", fake)
        assert result["official"]["id"] == "12345" and result["status"] == "confirmed"
    assert len(calls) == 1
    ledger_path = Path(config["ledger"]) / (official["sha256"] + ".json")
    pending = json.loads(ledger_path.read_bytes())
    pending.pop("private")
    pending["state"] = "pending"
    ledger_path.write_text(json.dumps(pending),encoding="utf-8")
    refreshed = kaggle_score({**config,"allow_submit":False}, paper, "fixture", official,
                             blobs/official["sha256"], "C1", fake, refresh_only=True)
    assert refreshed["official"]["private"] == .60 and len(calls) == 1
    invalid = attachment("invalid.csv", "SK_ID_CURR,TARGET\n12,0.4\n99,0.8\n")
    try:
        kaggle_score(config, paper, "fixture", invalid, blobs/invalid["sha256"], "C1", fake)
    except ValueError:
        pass
    else:
        raise AssertionError("Wrong competition IDs were accepted.")
    from research_verification_services import checked_submission, kaggle_history

    def historical(_, arguments):
        assert arguments[0] == "submissions"
        return SimpleNamespace(returncode=0, stdout=header + "12345,candidate.csv,2026-12-03,AlphaQuant-" +
                               official["sha256"] + ",SubmissionStatus.COMPLETE,0.61,0.60\n")

    outcome = kaggle_history(config, blobs/official["sha256"], official["sha256"], "12345", historical)
    assert outcome["status"] == "confirmed" and outcome["official"]["origin"] == "official_submission_history"
    assert kaggle_history(config, blobs/official["sha256"], official["sha256"], "54321", historical)["status"] == "insufficient"
    malformed = attachment("bad-values.csv", "SK_ID_CURR,TARGET\n12,0.4\n12,1.01\n")
    try:
        checked_submission(template, blobs/malformed["sha256"])
    except ValueError as error:
        assert "重複" in str(error) and "超出" in str(error)
    else:
        raise AssertionError("Duplicate ID and an out-of-range score were accepted.")
    print("Verification fixtures passed: trusted and shuffled IDs, author labels ignored, fold mismatch, "
          "paired DeLong, mean-fold boundary, aggregate, grant gate, advisory, denominator 1/3 versus 3/5, "
          "W90 absent 0 versus missing, Kaggle validation, official receipt and duplicate-safe adapter.")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="aq-verification-audit-") as path:
        main(Path(path))
