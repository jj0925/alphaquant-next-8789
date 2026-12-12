"""Local acceptance for Scholar Phase 01. Real R2 tools, synthetic research content."""
from copy import deepcopy
import json
import unittest
import uuid

from prepare_r2 import DB, PIN, SNAP, sha
from scholar_phase01 import Workspace, ROOT, check_schema, digest_bytes, wire

RUN = ROOT/"runs/scholar-phase01"/uuid.uuid4().hex


def body(sid, response):
    packet = {"kind":"r2_response","session_id":sid,"event":response["event"],
              "source":response["response"]["source_refs"][0]}
    return {
        "overview":{"positioning":{"primary_area":"data_representation","secondary_areas":[],
                    "classification_note":None,"subject":"探索組","question":"探索組有多少筆？",
                    "motivation":"確認測試研究可引用資料"},
                    "content":{"deliverable_type":"preliminary_investigation","direction":{"kind":"exploration","text":"確認列數"},
                    "executed":["計數"],"next_approach":None,"value":"可回放查詢","summary":"驗收用前置調查",
                    "limitations":["僅測試"],"stop_reason":"已得到回覆"},
                    "lifecycle":{"evidence":[],"relations":[]}},
        "overview_session_id":sid,
        "manuscript":{"mode":"inline","background":"本機合成驗收","methods":"使用受限 query","evidence":"定位於 R2 回應",
                      "discussion":"資料集版本固定","limitations":"只驗證交接","conclusion":"探索組查詢完成"},
        "artifacts":[],"evidence":[{"claim":"探索組總列數","relation":"supports","location":packet}],
        "execution":{"status":"not_run","note":"未執行外部程式或訓練"},
    }


def artifact(name, kind):
    return {"artifact_id":name,"kind":kind,"purpose":"合成 Manifest 項目","locator":"artifact:"+name,
            "sha256":digest_bytes(b"fixture:"+name.encode()),"research_relation":"測試附件引用"}


class Acceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.file = RUN/"workspace.sqlite3"
        cls.ws = Workspace(cls.file)
        cls.aid = cls.ws.provision("local-fixture","external-scholar-a")
        cls.bid = cls.ws.provision("local-fixture","external-scholar-b",("map",))
        cls.a = cls.ws.for_principal("local-fixture","external-scholar-a")
        cls.b = cls.ws.for_principal("local-fixture","external-scholar-b")
        cls.r = cls.a.create_research("前置調查")["id"]
        cls.other = cls.a.create_research("另一項研究")["id"]
        cls.foreign = cls.b.create_research("私有研究 B")["id"]
        cls.s = cls.a.open_session(cls.r)["id"]
        cls.answer = cls.a.call(cls.s,"query",{"table":"application_train","metrics":[["count"]]})
        cls.a.close_session(cls.s)
        cls.s2 = cls.a.open_session(cls.r,previous=cls.s,continuation_note="沿用前次只讀計數")["id"]
        cls.a.close_session(cls.s2,interrupted=True)
        cls.report = body(cls.s,cls.answer)
        cls.v1 = cls.a.submit(cls.r,[cls.s],cls.report)
        revision = deepcopy(cls.report)
        revision["artifacts"] = [artifact("code-v2","code"),artifact("model-v2","model"),artifact("arm-v2","document")]
        revision["manuscript"] = {"mode":"artifact_ref","artifact_id":"arm-v2","format":"text/markdown"}
        revision["execution"] = {"status":"author_reported_success","note":"合成外部聲明"}
        revision["evidence"].append({"claim":"外部聲明附件","relation":"context","location":{
            "kind":"artifact","artifact_id":"model-v2","selector":None}})
        cls.v2 = cls.a.submit(cls.r,[cls.s,cls.s2],revision,supersedes=cls.v1["platform"]["submission_id"])

    @classmethod
    def tearDownClass(cls):
        cls.ws.__exit__()

    def test_01_identities_and_multiple_researches(self):
        self.assertNotEqual(self.aid,self.bid)
        self.assertNotEqual(self.r,self.other)
        self.assertEqual(self.a.research(self.r)["owner"],self.aid)
        self.assertEqual(self.a.research(self.other)["owner"],self.aid)
        self.assertEqual(self.ws.for_principal("local-fixture","external-scholar-a").scholar_id,self.aid)

    def test_02_session_chain_and_persisted_context(self):
        s2 = self.a.session(self.s2)
        self.assertEqual((s2["research_id"],s2["previous"],s2["status"]),(self.r,self.s,"interrupted"))
        self.assertEqual(self.a.session_events(self.s2)[1]["continuation_note"],"沿用前次只讀計數")
        with self.assertRaisesRegex(ValueError,"invalid_predecessor"):
            self.a.open_session(self.other,previous=self.s)
        with Workspace(self.file) as reopened:
            self.assertEqual(reopened.for_principal("local-fixture","external-scholar-a").session(self.s2),s2)

    def test_03_immutable_revisions_and_draft(self):
        p1,p2 = (v["platform"] for v in (self.v1,self.v2))
        self.assertEqual((p1["revision"],p2["revision"],p2["supersedes"]),(1,2,p1["submission_id"]))
        self.assertNotEqual(p1["submission_id"],p2["submission_id"])
        draft = self.a.draft(self.r,self.report)
        self.assertEqual(draft["state"],"draft")
        self.assertNotIn("platform",draft)
        with self.assertRaisesRegex(ValueError,"revision_conflict"):
            self.a.submit(self.r,[self.s],self.report,supersedes=p1["submission_id"])
        self.assertEqual(self.a.submission(p1["submission_id"]),self.v1)

    def test_04_private_ownership_boundary(self):
        for operation in (
            lambda: self.b.research(self.r),
            lambda: self.b.session_events(self.s),
            lambda: self.b.open_session(self.r),
            lambda: self.b.open_session(self.foreign,previous=self.s),
            lambda: self.b.discover(self.s),
            lambda: self.b.call(self.s,"map",{}),
            lambda: self.b.close_session(self.s2),
            lambda: self.b.submission(self.v1["platform"]["submission_id"]),
            lambda: self.b.submit(self.foreign,[self.s],self.report),
        ):
            with self.subTest(operation=operation),self.assertRaisesRegex(ValueError,"not_found"):
                operation()
        with self.assertRaisesRegex(ValueError,"not_found"):
            self.a.research(self.foreign)

    def test_05_package_with_and_without_executable_artifact_descriptors(self):
        self.assertEqual(self.v1["content"]["artifacts"],[])
        self.assertEqual({a["kind"] for a in self.v2["content"]["artifacts"]},{"model","code","document"})
        self.assertEqual(self.v2["platform"]["provenance"]["author_artifact_digests"],"unverified")
        self.assertEqual(self.v2["platform"]["provenance"]["execution"],"not_independently_verified")
        self.assertEqual(self.v2["content"]["execution"]["status"],"author_reported_success")
        for value in (self.v1,self.v2):
            check_schema(self.ws.schema,value)
            material = {k:v for k,v in value.items() if k!="payload_sha256"}
            self.assertEqual(value["payload_sha256"],digest_bytes(wire(material).encode()))
        malformed = deepcopy(self.report)
        malformed["artifacts"] = [{**artifact("bad","code"),"locator":"../outside.py"}]
        with self.assertRaises(ValueError):
            self.a.draft(self.r,malformed)

    def test_06_pending_review_is_platform_assigned(self):
        self.assertEqual(self.v2["platform"]["review"],{
            "review_status":"pending_review","review_ref":None,"publication_status":"private"})
        bad = {**self.report,"platform":{"review_status":"passed"}}
        with self.assertRaises(ValueError):
            self.a.submit(self.r,[self.s],bad,supersedes=self.v2["platform"]["submission_id"])
        self.assertEqual(self.a.submission(self.v2["platform"]["submission_id"]),self.v2)

    def test_07_sharing_and_execution_are_not_granted(self):
        s = self.a.open_session(self.r)["id"]
        for name in ("memory.publish","execution.run","knowledge.read"):
            self.assertEqual(self.a.call(s,name,{})["response"]["error"]["code"],"permission_denied")
        self.a.close_session(s)
        self.assertEqual(self.a.submission(self.v2["platform"]["submission_id"])["platform"]["review"]["publication_status"],"private")

    def test_08_real_r2_isolation_and_per_principal_grants(self):
        self.assertEqual(self.answer["response"]["data"]["rows"],[(246008,)])
        s = self.a.open_session(self.other)["id"]
        for table in ("holdout","application_test","read_csv","operator/split.csv"):
            reply = self.a.call(s,"query",{"table":table,"metrics":[["count"]]})
            self.assertEqual(reply["response"]["error"]["code"],"invalid_request")
        self.assertEqual(self.a.call(s,"query",{"sql":"ATTACH"})["response"]["error"]["code"],"invalid_request")
        self.assertFalse(any(e["kind"]=="call" for e in self.a.session_events(s)))
        self.a.close_session(s)
        restricted = self.b.open_session(self.foreign)["id"]
        self.assertEqual(set(self.b.discover(restricted)["tools"]),{"map"})
        self.assertEqual(self.b.call(restricted,"query",{"table":"application_train","metrics":[["count"]]})["response"]["error"]["code"],"permission_denied")
        self.assertIn("data",self.b.call(restricted,"map",{})["response"])
        self.b.close_session(restricted)
        self.assertEqual(sha(DB),PIN["db"])
        self.assertEqual(sha(SNAP/"operator/manifest.json"),PIN["manifest"])

    def test_09_evidence_matches_only_own_closed_linked_sessions(self):
        self.assertEqual(self.v1["platform"]["provenance"]["r2_refs"][0]["status"],"journal_record_matched")
        bad = deepcopy(self.report)
        bad["evidence"][0]["location"]["event"]+=1000
        with self.assertRaisesRegex(ValueError,"unknown_evidence"):
            self.a.submit(self.r,[self.s],bad,supersedes=self.v2["platform"]["submission_id"])
        bad["evidence"][0]["location"]["session_id"]=self.s2
        with self.assertRaisesRegex(ValueError,"evidence_session_not_in_submission"):
            self.a.submit(self.r,[self.s],bad,supersedes=self.v2["platform"]["submission_id"])
        for label,value in (("srp-no-artifacts",self.v1),("srp-with-artifacts",self.v2)):
            (RUN/(label+".json")).write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    RUN.mkdir(parents=True)
    with (RUN/"tests.txt").open("w",encoding="utf-8") as log:
        result=unittest.TextTestRunner(stream=log,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Acceptance))
    print(RUN)
    print((RUN/"tests.txt").read_text(encoding="utf-8"))
    raise SystemExit(not result.wasSuccessful())
