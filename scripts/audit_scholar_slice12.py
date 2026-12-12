"""Offline Slice 1.2 regression using all historical drafts and delivered query 27."""
from copy import deepcopy
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest

from prepare_r2 import DB,PIN,sha
from r2_query import wire
from r3_researcher import evidence_before
from run_scholar_slice12 import BRIEF,PRIVATE,Profile12,execute
from run_scholar_slice11 import PRIVATE as OLD,PRINCIPAL as OLD_PRINCIPAL
from scholar_phase01 import Workspace
from srp_v021 import Submission11,chart_svg
from srp_v022 import Submission12,VERSION


def load(path):
    return json.loads(path.read_bytes())


def author12(historical):
    b=deepcopy(historical)
    b["overview"].pop("lifecycle")
    for claim in b["claims"]:
        claim.pop("refs")
        for cell in claim["cells"]:
            cell.pop("ref")
            cell.pop("value")
            cell["evidence"]="E1"
    b["artifact_manifest"]=[{"kind":"dataset","local_id":"A1","title":"查詢可重算資料",
        "purpose":"複核原始比例與組內筆數","source_event":27,"denominator_column":"count",
        "columns":["count","application_train.NAME_INCOME_TYPE","avg:application_train.TARGET"]}]
    return b


class Acceptance(unittest.TestCase):
    def setUp(self):
        self.journal=load(OLD/"model-replay.json")
        self.drafts=load(OLD/"draft-history.json")
        self.events=evidence_before(self.journal)
        self.tmp=tempfile.TemporaryDirectory(dir=PRIVATE)
        self.folder=Path(self.tmp.name)
        self.ws=Workspace(self.folder/"workspace.sqlite3")
        self.ws.__enter__()
        self.ws.provision("fixture","one")
        self.scholar=self.ws.for_principal("fixture","one")
        self.store=Submission12(self.scholar)

    def tearDown(self):
        self.ws.__exit__(None,None,None)
        self.tmp.cleanup()

    def test_four_archived_drafts_and_precise_root(self):
        expected=[["invalid_visual_anchor","unanchored_reference"],["invalid_visual_anchor"],[],[]]
        for d,issues in zip(self.drafts,expected):
            with self.subTest(attempt=d["attempt"]):
                work=author12(d["body"])
                # The historical payload is merely projected onto the new interface.
                if d["attempt"]==2:
                    work["artifact_manifest"]=[{"kind":"figure","local_id":"A1","title":"附圖","purpose":"複核比例","visual":"V1"}]
                result=self.store._validate(work,self.events)
                self.assertCountEqual([i["code"] for i in result[0]],issues)
                if issues:
                    anchor=next(i for i in result[0] if i["code"]=="invalid_visual_anchor")
                    self.assertEqual(anchor["expected"],"[V1]")
                    self.assertIn("[V1]",anchor["actual"][0])
        bad=author12(self.drafts[1]["body"])
        bad["artifact_manifest"][0]["columns"]=["fake_column"]
        self.assertEqual({i["code"] for i in self.store._validate(bad,self.events)[0]},
                         {"invalid_visual_anchor","artifact_columns"})

    def test_svg_percent_scale_matches_arm_and_citation_feedback(self):
        svg=chart_svg({"title":"兩組比較","unit":"%","scale":"percent","rows":[
            {"value":"50","category":"組 A","display":"50"},{"value":"25","category":"組 B","display":"25"}]})
        self.assertIn(b'width="195.00"',svg)
        self.assertIn(b'width="97.50"',svg)
        body=author12(self.drafts[3]["body"])
        body["references"][0]["source"]="r21-v1/schema/application_train；另一個來源"
        issues=self.store._validate(body,self.events)[0]
        references=[i for i in issues if i["code"]=="invalid_reference"]
        self.assertEqual(len(references),1)
        self.assertEqual(references[0]["path"],"/references/0/source")
        self.assertIn("r21-v1/schema/application_train",references[0]["expected"])
        self.assertNotIn("invalid_arm_block",[i["code"] for i in issues])

    def test_csv_independent_exact_header_order_denominator_and_empty(self):
        work=author12(self.drafts[3]["body"])
        work["visuals"]=[]
        work["arm"]["results"].remove("[V1]")
        errors,refs,cells,projections,materials=self.store._validate(work,self.events)
        self.assertEqual(errors,[])
        item,view,blob=materials[0]
        rows=list(csv.reader(io.StringIO(blob.decode("utf-8"))))
        meta=self.store._artifact_metadata(item,view,blob)
        self.assertEqual(rows[0],item["columns"])
        self.assertEqual(rows[0],meta["fields"])
        self.assertEqual(len(rows)-1,meta["row_count"])
        self.assertEqual(rows[-1][0:2],["126916","Working"])
        self.assertEqual(meta["denominator_scope"],"author_declared")
        self.assertEqual(meta["group_count_column"],"count")
        self.assertEqual(cells[0]["value"],0.09610293422421129)
        with self.subTest("source was not delivered"):
            unreceived=[e for e in self.events if not (e["kind"]=="delivery" and e["source"]==27)]
            self.assertIn("artifact_source",[i["code"] for i in self.store._validate(work,unreceived)[0]])
        with self.subTest("truncated result"):
            truncated=deepcopy(self.events)
            next(e for e in truncated if e["seq"]==27)["response"]["data"]["truncated"]=True
            self.assertIn("artifact_source",[i["code"] for i in self.store._validate(work,truncated)[0]])
        work["artifact_manifest"]=[]
        self.assertEqual(self.store._validate(work,self.events)[0],[])
        self.assertEqual(sha(DB),PIN["db"])

    def test_contract_boundary_history_and_no_experiment(self):
        rid=self.scholar.create_research("離線測試")["id"]
        sid=self.scholar.open_session(rid)["id"]
        access=self.scholar.discover(sid)
        self.assertEqual(set(access["tools"]),{"brief","map","gaps","table","field","query"})
        self.assertTrue(self.scholar.call(sid,"fit",{})["response"]["error"])
        result=self.scholar.call(sid,"query",{"table":"official_test","metrics":[["count"]]})
        self.assertTrue(result["response"]["error"])
        bundle={"snapshot":"r21-v1"}
        clean,meta=Profile12().assemble(access,bundle,[],"text")
        self.assertNotIn(BRIEF,clean)
        path=self.folder/"brief.json"
        path.write_text(wire({"kind":"slice12_research_brief","single_run":True,"instruction":BRIEF}),encoding="utf-8")
        profile=Profile12(path)
        with_brief,records=profile.assemble(access,bundle,[],"text")
        self.assertIn(BRIEF,with_brief)
        self.assertEqual(records["prompt_modules"][-1]["id"],"ACCEPTANCE_ONCE")
        self.assertNotIn(str(self.ws),with_brief)
        history=[{"model_visible_reply":"older raw text"},{"current_draft":{"attempt":1}},{"platform_submission_feedback":{}},
                 {"visible_decision":"decision"},{"current_draft":{"attempt":2}},{"platform_submission_feedback":{"attempt":2}}]
        reduced=profile.prompt_history(history)
        self.assertEqual([e["current_draft"]["attempt"] for e in reduced if "current_draft" in e],[2])
        self.assertNotIn("older raw text",wire(reduced))
        self.assertNotIn("experiment",self.store.schema12.schema["properties"]["artifact_manifest"]["items"]["properties"]["kind"]["enum"])
        self.scholar.close_session(sid)

    def test_scripted_repair_and_atomic_revision(self):
        original=self.drafts[3]["body"]

        class Actor:
            mode="simulation"
            config={"transport":"simulation"}
            turn=0

            def __call__(actor,prompt):
                actor.turn+=1
                if actor.turn==1:
                    args={"table":"application_train","group":["application_train.NAME_INCOME_TYPE"],
                          "metrics":[["avg","application_train.TARGET"],["count"]],"limit":200}
                    action={"type":"tool_request","decision":"模擬選擇已知回歸查詢",
                            "calls":[{"tool":"query","args_json":wire(args)}],"output":None}
                else:
                    history=json.loads(prompt.rsplit("## 互動紀錄與剩餘預算\n",1)[1])["history"]
                    exchange=next(x for x in history if "response_event" in x)
                    assert exchange["request_event"]<exchange["response_event"]
                    assert exchange["request"]["tool"]=="query"
                    assert exchange["request"]["args"]["group"]==["application_train.NAME_INCOME_TYPE"]
                    src=exchange["response_event"]
                    author=author12(original)
                    author["references"][0]["event"]=src
                    author["artifact_manifest"][0]["source_event"]=src
                    if actor.turn==2:
                        author["arm"]["results"][-1]="見 [V1]。"
                    if actor.turn==3:
                        assert any("current_draft" in h for h in history)
                        assert any(h.get("platform_submission_feedback",{}).get("issues",[{}])[0].get("code")
                                   =="invalid_visual_anchor" for h in history)
                    action={"type":"final","decision":"模擬作者提交","calls":[],"output":author}
                return {"status":"completed","thread":f"sim-{actor.turn}","usage":{},"messages":[{"id":"draft","text":wire(action)}]}

        self.ws.provision("fixture","other")
        rid=self.scholar.create_research("離線修復")["id"]
        run=execute(self.scholar,rid,Actor(),controlled_repair=False,folder=self.folder,profile=Profile12())
        self.assertIsNotNone(run["submission_id"])
        drafts=self.store.drafts(run["session_id"])
        self.assertEqual([bool(d["submission_id"]) for d in drafts],[False,True])
        srp=self.scholar.submission(run["submission_id"])
        self.assertEqual(srp["version"],VERSION)
        item=srp["artifact_manifest"][0]
        self.assertEqual(item["fields"],drafts[1]["body"]["artifact_manifest"][0]["columns"])
        self.assertIn("value",srp["content"]["claims"][0]["cells"][0])
        self.assertNotIn("value",drafts[1]["body"]["claims"][0]["cells"][0])
        with self.assertRaisesRegex(ValueError,"not_found"):
            Submission12(self.ws.for_principal("fixture","other")).read_artifact(run["submission_id"],item["id"])

    def test_old_private_revision_still_opens(self):
        expected=load(OLD/"revision-v0.2.1.json")
        with Workspace(OLD/"workspace.sqlite3") as old_ws:
            owner=old_ws.for_principal(*OLD_PRINCIPAL)
            package=owner.submission(expected["platform"]["submission_id"])
            self.assertEqual(package,expected)
            item=package["artifact_manifest"][0]
            metadata,blob=Submission11(owner).read_artifact(package["platform"]["submission_id"],item["id"])
            self.assertEqual(metadata["size"],len(blob))
            self.assertFalse("count" in blob.splitlines()[0].decode().split(","))
            self.assertEqual(len(package["evidence"]["visuals"]),1)


if __name__=="__main__":
    PRIVATE.mkdir(parents=True,exist_ok=True)
    unittest.main(verbosity=2)
