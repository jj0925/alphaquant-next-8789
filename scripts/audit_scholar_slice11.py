import csv
import io
import json
from pathlib import Path
import tempfile
import unittest

from prepare_r2 import DB, PIN, sha
from r2_query import wire
from run_scholar_slice01 import execute
from run_scholar_slice11 import ACCEPTANCE_TEXT, CORE, PRIVATE, Profile11
from scholar_phase01 import Workspace, digest_bytes
from serve_scholar_review import prompt_view
from srp_v02 import CHAPTERS
from srp_v021 import Submission11, VERSION, materialize


class Scripted:
    mode = "simulation"
    config = {"transport": "scripted"}

    def __init__(self, acceptance):
        self.acceptance = acceptance
        self.turn = 0

    def __call__(self, prompt):
        self.turn += 1
        if self.turn == 1:
            args = {"table":"application_train","group":["application_train.NAME_CONTRACT_TYPE"],"metrics":[["count"]]}
            action = {"type":"tool_request","decision":"本機測試真實分組計數",
                      "output":None,"calls":[{"tool":"query","args_json":wire(args)}]}
        else:
            history = json.loads(prompt.rsplit("## 互動紀錄與剩餘預算\n",1)[1])["history"]
            exchange = next(x for x in history if x.get("response",{}).get("tool")=="query")
            response = exchange["response"]
            count = response["data"]["rows"][0][1]
            body = {
                "title":"本機契約的貸款類別計數",
                "overview":{"positioning":{"primary_area":"data_representation","secondary_areas":[],
                            "classification_note":None,"subject":"探索組","question":"各貸款類型有多少申請？","motivation":"核對計數"},
                            "content":{"deliverable_type":"preliminary_investigation","direction":{"kind":"exploration","text":"分組計數"},
                            "executed":["唯讀聚合"],"next_approach":None,"value":"可複核","summary":"本機測試",
                            "limitations":["探索組"],"stop_reason":"取得分組計數"},"lifecycle":{"evidence":[],"relations":[]}},
                "arm":{part:["本機測試章節 "+part] for part in CHAPTERS},
                "contribution":{"primary":"探索與發現","secondary":[],"summary":"計數","short_label":"申請計數","topics":[]},
                "references":[{"id":"R1","label":"依貸款類型計數","event":exchange["response_event"],"source":response["source_refs"][0]}],
                "claims":[{"id":"C1","kind":"observation","statement":str(count),"refs":["R1"],
                           "cells":[{"ref":"R1","row":0,"column":"count","value":count}],"links":[{"evidence":"E1","relation":"supports"}]}],
                "evidence":[{"id":"E1","ref":"R1","type":"query","name":"依貸款類型的申請筆數",
                             "question":"各類多少筆？","observation":"分組計數","limitation":"限探索組"}],
                "visuals":[{"id":"V1","evidence":"E1","title":"各類別的申請筆數","caption":"以申請為單位",
                            "category":"application_train.NAME_CONTRACT_TYPE","metric":"count","category_label":"貸款類型","metric_label":"申請筆數",
                            "unit":"筆","digits":0,"scale":"identity","chart":True}],"artifact_manifest":[],
            }
            body["arm"]["results"]=[str(count)+" [C1]","[V1]"]
            body["arm"]["references"]=["[R1]"]
            if self.acceptance and self.turn>=3:
                body["artifact_manifest"]=[{"local_id":"A1","kind":"dataset","title":"貸款類型計數表",
                                            "purpose":"供研究者複核不同貸款類型的申請量","visual":"V1"}]
            action={"type":"final","decision":"交付測試稿","output":body,"calls":[]}
        return {"status":"completed","thread":f"synthetic-{self.turn}","usage":{"synthetic":True},"messages":[{"id":"synthetic","text":wire(action)}]}


class TestSlice11(unittest.TestCase):
    def test_csv_retains_query_group_counts_and_escapes_text(self):
        view={"rows":[{"category":"=1","raw":0.5,"value":"50","display":"50.00",
                      "source_row":0,"source_count":4}],"unit":"%"}
        content=materialize({"kind":"dataset"},view)
        self.assertEqual(list(csv.DictReader(io.StringIO(content.decode()))),
            [{"category":"'=1","source_value":"0.5","computed_value":"50",
              "display_value":"50.00","unit":"%","source_row":"0","source_count":"4"}])

    def test_private_artifacts_and_one_time_gate(self):
        for acceptance in (True,False):
            with self.subTest(acceptance=acceptance), tempfile.TemporaryDirectory(dir=PRIVATE) as directory:
                folder=Path(directory)
                path=None
                if acceptance:
                    path=folder/"brief.json"
                    path.write_text(wire({"kind":"slice11c_artifact_acceptance","single_run":True,
                                          "instruction":ACCEPTANCE_TEXT}),encoding="utf-8")
                profile=Profile11(path)
                with Workspace(folder/"w.sqlite3") as ws:
                    ws.provision("fixture","Author")
                    ws.provision("fixture","Other")
                    author=ws.for_principal("fixture","Author")
                    rid=author.create_research("本機驗收")["id"]
                    run=execute(author,rid,Scripted(acceptance),controlled_repair=False,folder=folder,profile=profile)
                    store=Submission11(author)
                    drafts=store.drafts(run["session_id"])
                    self.assertIsNotNone(run["submission_id"],[d["issues"] for d in drafts])
                    self.assertEqual([d["submission_id"] is not None for d in drafts],[False,True] if acceptance else [True])
                    srp=author.submission(run["submission_id"])
                    self.assertEqual(srp["version"],VERSION)
                    self.assertEqual(srp["platform"]["publication_status"],"private")
                    self.assertEqual(len(srp["evidence"]["visuals"]["V1"]["rows"]),2)
                    self.assertEqual(len(srp["artifact_manifest"]),int(acceptance))
                    inspector=prompt_view(author.session_events(run["session_id"]))
                    self.assertEqual(ACCEPTANCE_TEXT in inspector["rounds"][0]["stdin"],acceptance)
                    self.assertEqual(digest_bytes(inspector["rounds"][0]["stdin"].encode()),inspector["rounds"][0]["sha256"])
                    self.assertNotIn(ACCEPTANCE_TEXT, CORE.read_text(encoding="utf-8"))
                    if acceptance:
                        self.assertEqual([i["code"] for i in drafts[0]["issues"]],["acceptance_only"])
                        material=srp["artifact_manifest"][0]
                        _, blob=store.read_artifact(run["submission_id"],material["id"])
                        self.assertEqual(digest_bytes(blob),material["sha256"])
                        self.assertIn(b"Cash loans",blob)
                        self.assertEqual(material["provenance"],srp["evidence"]["evidence"]["E1"]["source"])
                        with self.assertRaisesRegex(ValueError,"not_found"):
                            Submission11(ws.for_principal("fixture","Other")).read_artifact(run["submission_id"],material["id"])
                        with ws.db:
                            ws.db.execute("UPDATE srp11_artifact SET payload=? WHERE id=?",(blob+b"x",material["id"]))
                        with self.assertRaisesRegex(ValueError,"artifact_integrity_error"):
                            store.read_artifact(run["submission_id"],material["id"])
        self.assertEqual(sha(DB),PIN["db"])


if __name__=="__main__":
    PRIVATE.mkdir(parents=True,exist_ok=True)
    unittest.main(verbosity=2)
