"""Local Slice 01 acceptance. Real R2 query; scripted author, no model calls."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from prepare_r2 import SNAP, DB, PIN, sha
from r2_query import wire
from run_scholar_slice01 import execute, PRIVATE
from scholar_phase01 import Workspace
from srp_v02 import CHAPTERS, REPAIR_PREFIX, Submission02, VERSION


class Scripted:
    mode="simulation"
    config={"transport":"scripted"}
    turn=0

    def __call__(self, prompt):
        self.turn+=1
        if self.turn==1:
            content={"type":"tool_request","decision":"查詢模擬驗收所需列數", "output":None,
                     "calls":[{"tool":"query","args_json":wire({"table":"application_train","metrics":[["count"]]})}]}
        else:
            history = json.loads(prompt.rsplit("## 互動紀錄與剩餘預算\n",1)[1])["history"]
            q = next(item for item in history if item.get("response",{}).get("tool")=="query")
            result=q["response"]
            count=result["data"]["rows"][0][0]
            body = {
                "title":"本機合成作者測試",
                "overview":{"positioning":{"primary_area":"data_representation","secondary_areas":[],"classification_note":None,
                            "subject":"探索組","question":"探索組有幾筆申請？","motivation":"測試數字定位"},
                            "content":{"deliverable_type":"preliminary_investigation","direction":{"kind":"exploration","text":"計數"},
                                       "executed":["查詢"],"next_approach":None,"value":"可重算","summary":"本機模擬","limitations":["測試"],
                                       "stop_reason":"已取得計數"}, "lifecycle":{"evidence":[],"relations":[]}},
                "arm":{chapter:["本機測試章節 "+chapter] for chapter in CHAPTERS},
                "contribution":{"primary":"探索與發現","secondary":[],"summary":"以真實查詢測試封存。"},
                "references":[{"id":"R1","label":"探索組計數","event":q["response_event"],"source":result["source_refs"][0]}],
                "claims":[{"id":"C1","kind":"observation","statement":str(count),"refs":["R1"],
                           "cells":[{"ref":"R1","row":0,"column":"count","value":count}]}],"artifact_manifest":[],
            }
            body["arm"]["results"]=[str(count)+" [C1]"]
            body["arm"]["references"]=["[R1]"]
            if self.turn==4:
                body["arm"]["discussion_limits"].append(REPAIR_PREFIX+"僅探索組的申請粒度，計數不支持外推與因果。")
            if self.turn==2:
                body["claims"][0]["cells"][0]["value"]=count+1
            content={"type":"final","decision":"交付或修復驗收草稿","output":body,"calls":[]}
        return {"status":"completed","thread":f"simulation-{self.turn}","usage":{"synthetic":True},
                "messages":[{"id":"synthetic","text":wire(content)}]}


class TestSlice(unittest.TestCase):
    def test_submission_lifecycle(self):
        PRIVATE.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=PRIVATE) as tmp:
            folder=Path(tmp)
            with Workspace(folder/"w.sqlite3") as ws:
                a=ws.provision("fixture","Scholar A")
                ws.provision("fixture","Scholar B")
                scholar=ws.for_principal("fixture","Scholar A")
                other=ws.for_principal("fixture","Scholar B")
                rid=scholar.create_research("本機驗收")["id"]
                run=execute(scholar,rid,Scripted(),controlled_repair=True,folder=folder)
                sid=run["session_id"]
                self.assertEqual(scholar.session(sid)["research_id"],rid)
                self.assertEqual(scholar.session(sid)["status"],"closed")
                drafts=Submission02(scholar).drafts(sid)
                self.assertEqual(len(drafts),3)
                self.assertEqual(drafts[0]["issues"][0]["code"],"invalid_result_cell")
                self.assertEqual(drafts[1]["issues"][0]["code"],"explicit_evidence_boundary")
                self.assertIsNone(drafts[0]["submission_id"])
                self.assertIsNone(drafts[1]["submission_id"])
                self.assertEqual(ws.db.execute("SELECT count(*) FROM submission").fetchone()[0],1)
                revision=scholar.submission(run["submission_id"])
                self.assertEqual(revision["version"],VERSION)
                self.assertEqual(revision["platform"]["scholar_id"],a)
                self.assertEqual(revision["content"],drafts[2]["body"])
                self.assertEqual(revision["platform"]["revision"],1)
                self.assertEqual(revision["platform"]["review_status"],"pending_review")
                self.assertEqual(revision["platform"]["publication_status"],"private")
                self.assertEqual(revision["content"]["artifact_manifest"],[])
                self.assertEqual(set(revision["content"]["arm"]),set(CHAPTERS))
                self.assertEqual(revision["evidence"]["verified_cells"][0]["value"],246008)
                with self.assertRaisesRegex(ValueError,"not_found"):
                    other.submission(run["submission_id"])
                self.assertEqual(sha(DB),PIN["db"])
                self.assertEqual(sha(SNAP/"operator/manifest.json"),PIN["manifest"])


if __name__=="__main__":
    unittest.main(verbosity=2)
