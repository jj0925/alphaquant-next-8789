"""Regression checks for the E repair, using fake Kaggle and model responses only."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from subprocess import TimeoutExpired
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace as Obj
from unittest.mock import patch

from audit_formal_research import ARM, REF
import evaluate_external_research as evaluation
from m_demonstrations import Demonstrations
from m_solution_catalog import SolutionCatalog
from research_evolution import research_evolution
from research_verification import digest_file
from research_verification_services import COMPETITION, Services, kaggle_score
from scholar_formal import FormalScholar


HEADER = "ref,fileName,date,description,status,publicScore,privateScore\n"


class OfficialFake:
    def __init__(self, state="SubmissionStatus.COMPLETE"):
        self.state = state
        self.allowance = 1
        self.submitted = {}
        self.calls = []
        self.upload = None
        self.rate_limited = False

    def __call__(self, executable, args):
        self.calls.append(args[0])
        reply = lambda output="", error="", code=0: Obj(stdout=output, stderr=error, returncode=code)
        if args[0] == "submission-limits":
            return reply(json.dumps({"numAllowedNow":self.allowance})) if not self.rate_limited else reply(error="429 Too Many Requests", code=1)
        if args[0] == "submissions":
            return reply(HEADER + "".join(f"{number},candidate.csv,2026-12-09,{key},{self.state}," +
                ("0.81,0.807\n" if self.state.endswith("COMPLETE") else ",\n")
                for key, number in self.submitted.items()))
        assert args[0] == "submit"
        assert args[-1] == "AlphaQuant-" + digest_file(Path(args[-3]))
        if self.upload:
            self.upload()
        self.submitted[args[-1]] = str(511 + len(self.submitted))
        return reply("Submission ref: " + self.submitted[args[-1]])


def policy(root):
    template = root / "template.csv"
    template.write_text("SK_ID_CURR,TARGET\n12,0.5\n34,0.5\n", encoding="ascii")
    return {"template":str(template),"template_sha256":digest_file(template),"executable":"fake",
            "allow_submit":True,"ledger":str(root/"ledger"),"limits":{"submissions":1}}


def kaggle_paths(root):
    config = policy(root)
    file = root / "candidate.csv"
    file.write_text("SK_ID_CURR,TARGET\n12,0.51\n34,0.62\n", encoding="ascii")
    second = root / "second.csv"
    second.write_text("SK_ID_CURR,TARGET\n12,0.45\n34,0.53\n", encoding="ascii")
    fake = OfficialFake("SubmissionStatus.PENDING")

    def score(path=file, *, refresh=False):
        return kaggle_score(config, {}, "test", {"id":"A1","sha256":digest_file(path)}, path, "C1",
                            fake, refresh_only=refresh)["outcome"]

    fake.allowance = 0
    assert score() == "kaggle_quota_exhausted" and "submit" not in fake.calls
    fake.rate_limited = True
    assert score() == "api_rate_limited" and "submit" not in fake.calls
    fake.rate_limited = False
    fake.allowance = 1

    started, release = Event(), Event()
    def upload():
        started.set()
        assert release.wait(5)
    fake.upload = upload
    with ThreadPoolExecutor() as pool:
        job = pool.submit(score)
        try:
            assert started.wait(5)
            assert score() == score(second) == "busy"
        finally:
            release.set()
        assert job.result() == "waiting_for_score"
    assert score() == "waiting_for_score"
    fake.state = "SubmissionStatus.COMPLETE"
    assert score(refresh=True) == "scored"
    assert score(second) == "platform_quota_exhausted"
    # SHA-matched historical candidates are discoverable even when the platform cap is full.
    fake.submitted["Previous batch " + digest_file(second)] = "512"
    assert score(second) == "scored"
    assert fake.calls.count("submit") == 1

    unknown = root / "unknown.csv"
    unknown.write_text("SK_ID_CURR,TARGET\n12,0.30\n34,0.55\n", encoding="ascii")
    config["limits"]["submissions"] = 3
    def disconnect():
        raise TimeoutExpired("fake", 1)
    fake.upload = disconnect
    assert score(unknown) == score(unknown) == "submission_unconfirmed"
    assert fake.calls.count("submit") == 2

    legacy = root / "legacy.csv"
    legacy.write_text("SK_ID_CURR,TARGET\n12,0.57\n34,0.61\n", encoding="ascii")
    def lookup_legacy(_, args):
        if args[0] == "submissions":
            return Obj(stdout=HEADER+"551,old.csv,2026-12-09,external upload,COMPLETE,.812,.808\n",
                       stderr="",returncode=0)
        assert args[0] == "submission-download"
        (Path(args[-2])/"candidate.csv").write_bytes(legacy.read_bytes())
        return Obj(stdout="",stderr="",returncode=0)
    result = kaggle_score(config, {}, "legacy", {"id":"A1","sha256":digest_file(legacy)},legacy,"C1",
                          lookup_legacy,refresh_only=True)
    assert result["outcome"] == "scored" and result["official"]["private"] == .808

    uncapped = root / "uncapped.csv"
    uncapped.write_text("SK_ID_CURR,TARGET\n12,0.41\n34,0.42\n", encoding="ascii")
    del config["limits"]
    fake.upload = None
    fake.allowance = 0
    assert score(uncapped) == "kaggle_quota_exhausted"
    fake.allowance = 1
    assert score(uncapped) == "scored"
    assert fake.calls.count("submit") == 3


def governance_paths(root):
    solutions = SolutionCatalog()
    store = FormalScholar(root, solutions, Demonstrations(solutions))
    admin = Obj(role="admin", username="reviewer")
    owner = Obj(role="reader", username="author")
    other = Obj(role="reader", username="reader")
    grant = store.authenticate("Bearer " + store.create(owner, {})["token"])
    config = policy(root)
    (root/"verification-inputs.json").write_text(json.dumps({"kaggle":config}),encoding="utf-8")
    data = b"SK_ID_CURR,TARGET\n12,0.51\n34,0.62\n"
    digest = sha256(data).hexdigest()
    artifact = {"id":"A1","name":"candidate.csv","bytes":len(data),"sha256":digest,"kind":"predictions","purpose":"隔離實驗"}
    store.upload(grant, digest, len(data), BytesIO(data))
    claims = [{"id":f"C{i}","statement":f"隔離主張 {i}","scope":"驗收","limits":"合成資料","evidence":[],
               "artifacts":["A1"]} for i in (1,2)]
    paper = {"format":"srp.external.v1","title":"隔離科研","area":"研究驗收","tags":["隔離核對"],
             "arm":{key:"固定條件下的合成研究。" for key in ARM},"solutions":[REF], "changes":[],
             "claims":claims,"artifacts":[artifact],"references":[],"evidence":[],"overview":{"contribution":"隔離驗收","findings":["資料為合成。"]},
             "verification":[{"id":"V1","kind":"kaggle","claim":"C1","artifact":"A1"}]}
    def submit(name, **values):
        return store.submit(grant, {"idempotency_key":name,"srp":{**paper, **values}})["id"]
    first = submit("one")
    official = OfficialFake()
    rubric = json.loads((evaluation.POLICY/"rubric.json").read_bytes())
    dimensions = [dim for layer in rubric["layers"] for dim in layer["dimensions"]]
    receipt = {"id":"recipe:V1","kind":"kaggle","claim":"C1","artifact":"A1","sha256":digest,
               "status":"not_assessed","rows":2,"reason":"平台限額"}
    def reviews(score):
        return {"summary":"隔離評估","recommendation":"request_material","knowledge":["C1","C2"],
                "dimensions":[{"id":dim["id"],"score":score,"status":"supported","reason":"合成驗收",
                               "limitation":"僅限隔離驗收","evidence":[f"C{index % 2 + 1}"]}
                              for index, dim in enumerate(dimensions)]}
    old = {"checks":[receipt],"rubric":rubric,"finished":"2026-12-08T08:00:00Z","summary":"原始正式判讀",
           "layers":evaluation.assessed_layers(reviews(3),rubric,{"C1","C2"},{"C1","C2"}),
           "recommendation":"request_material","knowledge":["C1","C2"]}
    def seed(revision):
        store.begin_evaluation(revision)
        store.finish_evaluation(revision, old)
    seed(first)

    def decide(revision, action, knowledge=()):
        return store.set_decision(admin,revision,{"decision":action,"reason":"管理者驗收理由","knowledge":list(knowledge)})
    decide(first, "request_material")
    assert store.agent_status(grant)[0]["state"] == "needs_material"
    decide(first, "withdraw_material")
    status = store.agent_status(grant)[0]
    assert status["state"] == "ready" and "material_withdrawn" in status and "material_requested" not in status
    assert store.read_record(admin, first)["material_withdrawals"][0]["withdrawn_request"]["decision"] == "request_material"
    decide(first, "admit", ["C1"])
    prior_decision = store.read_record(admin, first)["decision"]
    assert store.approved(grant)[0]["revision"] == first
    assert not any(point.get("revision") == first for point in
                   store.human_progress_v2(other)["official"].get(COMPETITION, []))

    with patch.object(Services,"kaggle",side_effect=lambda *args, **kwargs: kaggle_score(*args, command=official, **kwargs)):
        assert store.refresh_kaggle(admin,first,"recipe:V1",retry=True)["outcome"] == "scored"
        assert store.refresh_kaggle(admin,first,"recipe:V1",retry=True)["outcome"] == "scored"
        assert official.calls.count("submit") == 1
        try:
            store.refresh_kaggle(other,first,"recipe:V1",retry=True)
        except PermissionError:
            pass
        else:
            raise AssertionError("Reader could resubmit to Kaggle")
        assert any(point.get("revision") == first for point in
                   store.human_progress_v2(other)["official"][COMPETITION])
        assert research_evolution(store,other)["best"] == first
        assert store.read_record(admin, first)["evaluation"] == old

        class ModelFake:
            config = {"model_requested":"fixture"}
            fail = False
            def __init__(self, **options):
                pass
            def __call__(self, prompt, **options):
                payload = json.loads(prompt[prompt.rindex("\n\n") + 2:])
                assert payload["paper"]["title"] == paper["title"]
                assert payload["reconsideration"]["previous"]["layers"]
                assert any(item.get("official",{}).get("private") == .807 for item in payload["checks"])
                assert all(item["kind"] != "integrity" or item["status"] == "confirmed" for item in payload["checks"])
                return {"status":"timeout"} if self.fail else {"status":"completed","messages":[{"text":json.dumps(reviews(4))}],
                                                               "usage":{},"thread":"fixture"}
        targeted = {"reason":"核對官方結果","scope":"targeted","targets":["recipe:V1"],"guidance":"只檢查官方分數來源"}
        full = {**targeted,"scope":"full","targets":[]}
        with patch.object(evaluation,"CodexTransport",ModelFake):
            sealed, ctx = store.begin_reconsideration(admin,first,targeted)
            try:
                store.begin_reconsideration(admin,first,targeted)
            except RuntimeError:
                pass
            else:
                raise AssertionError("Concurrent re-review was accepted")
            assert store.read_record(other,first)["evaluation"]["finished"] == old["finished"]
            evaluation.evaluate(store,first,sealed,reconsideration=ctx)
            checked = store.read_record(admin, first)
            scores = [dim["score"] for layer in checked["evaluation"]["layers"] for dim in layer["dimensions"]]
            assert scores == [4,3,4,3,4,3,4,3,4]
            assert checked["review_history"][0]["previous"] == old
            sealed, ctx = store.begin_reconsideration(admin,first,full)
            evaluation.evaluate(store,first,sealed,reconsideration=ctx)
            current = store.read_record(admin,first)["evaluation"]
            assert all(layer["score"] == 4 for layer in current["layers"])
            ModelFake.fail = True
            sealed, ctx = store.begin_reconsideration(admin,first,full)
            try:
                evaluation.evaluate(store,first,sealed,reconsideration=ctx)
            except RuntimeError:
                pass
            else:
                raise AssertionError("Fake model did not fail")
            checked = store.read_record(admin,first)
            assert checked["evaluation"] == current and checked["decision"] == prior_decision
            assert [item["state"] for item in checked["review_history"]] == ["failed","completed","completed"]
            assert "review_history" not in store.read_record(other,first)
            assert store.approved(grant)[0]["claims"][0]["id"] == "C1"
        assert official.calls.count("submit") == 1

    pending = submit("pending", title="親自補件")
    seed(pending)
    decide(pending,"request_material")
    latest = submit("new", title="補件後的新版本", supersedes=pending)
    try:
        decide(pending,"withdraw_material")
    except RuntimeError as error:
        assert "已提交補件版本" in str(error)
    else:
        raise AssertionError("Superseded request could be rolled back")
    assert store.read_record(admin,pending)["state"] == "superseded"
    assert store.read_record(admin,latest)["state"] == "queued"


if __name__ == "__main__":
    with TemporaryDirectory(prefix="aq-kaggle-retry-") as temp:
        kaggle_paths(Path(temp))
    with TemporaryDirectory(prefix="aq-governance-retry-") as temp:
        governance_paths(Path(temp))
    print("Kaggle retry & review checks passed: quota, rate limit, concurrency, pending, duplicate, "
          "uncertain upload, withdrawal, supersession, targeted/full/failed review, visibility and retention.")
