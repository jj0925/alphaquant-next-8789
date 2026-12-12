"""End-to-end offline recovery using one real query under the public adapter."""
from pathlib import Path
import json
import tempfile
import unittest

from audit_scholar_goal_author import author
from r2_query import wire
from scholar_goal_runtime import execute, exchange_action
from scholar_phase01 import Workspace
from srp_v023 import Submission23


class Actor:
    mode="simulation"
    config={"transport":"simulation","model_requested":"synthetic fixture","effort_requested":"none"}

    def __init__(self):
        self.turn=0

    def __call__(self, prompt):
        self.turn+=1
        frame=json.JSONDecoder().raw_decode(prompt.rsplit("## 當前輪次\n",1)[1])[0]
        if self.turn==1:
            action={"action":"tool","tool":"query","args":{"table":"application_train","group":["application_train.TARGET"],"metrics":[["count"]]},
                    "why":"核對探索資料筆數。"}
        elif self.turn==2:
            action={"action":"ready","why":"資料足以交付。"}
        elif frame["stage"]=="delivery":
            record=next(e for e in frame["history"] if e.get("request",{}).get("tool")=="query")
            assert record["request"]["args"]["metrics"]==[["count"]]
            self.event=record["response_event"]
            body=author()
            body["claims"]=[{"kind":"observation","text":"探索組 TARGET=0 和 TARGET=1 分別有 226148 和 19860 筆。",
                             "sources":[{"event":99999,"role":"supports","cells":[{"row":0,"column":"count"}]}]}]
            body["visual"]={"event":self.event,"title":"標籤計數","caption":"探索組的兩個標籤。",
                            "category":"application_train.TARGET","metric":"count","unit":"申請筆數","chart":True}
            action={"action":"submit","paper":body}
        else:
            assert frame["stage"]=="repair"
            assert frame["feedback"]["issues"][0]["path"]=="/claims/0/sources/0/event"
            claim=frame["draft"]["paper"]["claims"][0]
            claim["sources"][0]["event"]=self.event
            action={"action":"revise","draft":frame["draft"]["attempt"],"changes":{"claims":[claim]}}
        return {"status":"completed","thread":str(self.turn),"usage":{"input_tokens":1},
                "messages":[{"id":"m","text":wire(action)}]}


class Recovery(unittest.TestCase):
    def test_revision_preserves_invalid_raw_and_seals_only_verified_draft(self):
        with tempfile.TemporaryDirectory() as tmp, Workspace(Path(tmp)/"workspace.sqlite3") as ws:
            ws.provision("fixture","one")
            scholar=ws.for_principal("fixture","one")
            rid=scholar.create_research("模擬外部修復")["id"]
            result=execute(scholar,rid,Path(tmp)/"result",{"instruction":"離線測試。"},Actor())
            self.assertEqual(result["reason"],"submitted")
            store=Submission23(scholar)
            drafts=store.drafts(result["session_id"])
            self.assertEqual(len(drafts),2)
            self.assertFalse(drafts[0]["submission_id"])
            self.assertTrue(drafts[1]["submission_id"])
            for key in drafts[0]["body"].keys()-{"claims"}:
                self.assertEqual(drafts[0]["body"][key],drafts[1]["body"][key])
            package=scholar.submission(result["submission_id"])
            self.assertEqual(package["version"],"srp.v0.2.3")
            self.assertEqual(package["evidence"]["verified_cells"][0]["value"],226148)
            visual=package["evidence"]["visuals"]["V1"]
            self.assertTrue(visual["chart"])
            self.assertEqual([row["raw"] for row in visual["rows"]],[226148,19860])
            events=scholar.session_events(result["session_id"])
            repair=next(e for e in events if e["kind"]=="scholar23_revision_patch")
            self.assertEqual(list(repair["changes"]),["claims"])
            self.assertEqual(repair["base_attempt"],1)
            self.assertEqual(len([e for e in events if e["kind"]=="r3_transport"]),4)

    def test_category_location_does_not_cascade_to_packaged_schema_errors(self):
        with tempfile.TemporaryDirectory() as tmp, Workspace(Path(tmp)/"workspace.sqlite3") as ws:
            ws.provision("fixture","categories")
            scholar=ws.for_principal("fixture","categories")
            store=Submission23(scholar)
            result={"tool":"query","data":{"columns":["table.category","count"],"rows":[["A",10],["B",3]],
                     "truncated":False,"grain":"categories"},"source_refs":["example"],"snapshot":"r21-v1"}
            journal=[{"kind":"response","seq":20,"response":result},
                     {"kind":"delivery","seq":21,"source":20,"status":"simulated_received","content":result}]
            paper=author()
            paper["claims"]=[{"kind":"observation","text":"A 類有 10 筆。",
                              "sources":[{"event":20,"role":"supports","cells":[{"row":0,"column":"table.category"},
                                                                               {"row":0,"column":"count"}]}]}]
            errors,_,_,_,_=store._validate(paper,journal)
            self.assertEqual([e["code"] for e in errors],["non_numeric_result_cell"])
            self.assertEqual(errors[0]["expected"],{"numeric_columns":["count"]})

    def test_stale_revision_rejected_and_cannot_patch_platform(self):
        draft={"attempt":4,"paper":author()}
        with self.assertRaisesRegex(ValueError,"current rejected draft"):
            exchange_action('{"action":"revise","draft":3,"changes":{"limits":"x"}}',"repair",{},{},draft)
        with self.assertRaisesRegex(ValueError,"unknown_author_field"):
            exchange_action('{"action":"revise","draft":4,"changes":{"platform":{}}}',"repair",{},{},draft)

    def test_unqualified_query_names_have_actionable_feedback(self):
        request={"action":"tool","tool":"query","why":"compare outcomes",
                 "args":{"table":"application_train","group":["TARGET"],"metrics":[["count"]]}}
        with self.assertRaisesRegex(ValueError,"qualify these fields: .*TARGET"):
            exchange_action(wire(request),"research",{},{"query":{"args_schema":{"type":"object"}}})

    def test_ungranted_tool_and_wrong_stage_denied(self):
        with self.assertRaisesRegex(ValueError,"published grant"):
            exchange_action('{"action":"tool","tool":"training","args":{},"why":"x"}',"research",{},{})
        with self.assertRaisesRegex(ValueError,"delivery accepts submit"):
            exchange_action('{"action":"tool","tool":"query","args":{},"why":"x"}',"repair",{},{},None)


if __name__=="__main__":
    unittest.main(verbosity=2)
