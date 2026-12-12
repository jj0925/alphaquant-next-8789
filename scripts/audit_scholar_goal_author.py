"""Verify compact author intake using delivered private replay events."""
import json
import tempfile
import unittest
from pathlib import Path

from r3_researcher import evidence_before
from run_scholar_slice12 import RETRY
from scholar_phase01 import Workspace
from srp_v023 import Submission23, revise_author, visual_issues


def author():
    return {"title":"付款日期候選特徵","subject":"探索組的分期紀錄","area":"data_representation",
            "question":"付款日期是否有可查證的時間語意？","summary":"核對字典與實際查詢。",
            "method":"讀欄位說明與分期聚合","result":"付款日期有共同基準。",
            "limits":"沒有訓練或評估。","next":"設計配對差值查詢。","tag":"資料與工具",
            "kind":"preliminary_investigation",
            "claims":[{"kind":"observation","text":"實付日期以申請日作為時間基準。",
                       "sources":[{"event":20,"role":"supports"}]},
                      {"kind":"observation","text":"有 231496 個不同申請識別碼。",
                       "sources":[{"event":31,"role":"supports","cells":[{"row":0,"column":"distinct:installments_payments.SK_ID_CURR"}]}]}]}


class CompactAuthor(unittest.TestCase):
    def setUp(self):
        # Temporary workspace contains no copies of the historical research DB.
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ws=Workspace(Path(self.temp.name)/"test.sqlite3")
        self.ws.__enter__()
        self.addCleanup(self.ws.__exit__,None,None,None)
        self.ws.provision("fixture","author")
        self.store=Submission23(self.ws.for_principal("fixture","author"))
        raw=json.loads((RETRY/"model-replay.json").read_bytes())
        self.events=evidence_before(raw[:77])

    def test_metadata_and_query_share_claims_without_manual_ids(self):
        errors,refs,cells,projected,_=self.store._validate(author(),self.events)
        self.assertEqual(errors,[])
        self.assertEqual([item["type"] for item in projected["evidence"].values()],["metadata","query"])
        self.assertEqual([item["tool"] for item in refs.values()],["field","query"])
        self.assertEqual(cells[0]["value"],231496)
        self.assertEqual(projected["formal_content"]["arm"]["results"][-1],"[C1] [C2]")

    def test_proposal_can_have_no_artifact_claim_or_actual_query(self):
        proposal=author()
        proposal.update(kind="proposal",method="未執行實驗",result="此為待驗證的提案。")
        proposal.pop("claims")
        errors,refs,cells,projected,artifacts=self.store._validate(proposal,[])
        self.assertEqual(errors,[])
        self.assertFalse(refs or cells or artifacts or projected["evidence"])

    def test_research_gap_and_unsupported_hypothesis_are_preserved(self):
        gap=author()
        hypothesis="候選特徵會提升探索組外的判別力。"
        gap.update(kind="research_gap",hypothesis=hypothesis,
                   result="現有證據無法支持假說，缺少受控模型評估。",
                   next="規劃候選特徵的外部驗證。")
        errors,_,_,projected,artifacts=self.store._validate(gap,self.events)
        self.assertEqual(errors,[])
        content=projected["formal_content"]
        self.assertEqual(content["overview"]["content"]["deliverable_type"],"research_gap")
        self.assertEqual(content["overview"]["content"]["direction"]["text"],hypothesis)
        self.assertEqual(content["arm"]["results"][0],gap["result"])
        self.assertEqual(artifacts,[])

    def test_preserve_two_independent_invalid_fields_and_reject_forged_source(self):
        draft=author()
        draft["claims"][0]["sources"][0]["event"]=999
        draft["claims"][1]["sources"][0]["cells"][0]["column"]="unknown"
        errors,*_=self.store._validate(draft,self.events)
        self.assertEqual([item["code"] for item in errors],["invalid_delivered_source","invalid_result_cell"])
        self.assertEqual([item["path"] for item in errors],["/claims/0/sources/0/event","/claims/1/sources/0/cells/0"])

    def test_visual_reports_exact_columns_and_rejects_repeated_categories(self):
        data={"columns":["example.category","count"],"rows":[["A", 10],["B", 11]],"truncated":False}
        request={"category":"category","metric":"筆數"}
        self.assertEqual([e["path"] for e in visual_issues(request,data)],["/visual/category","/visual/metric"])
        request={"category":"example.category","metric":"count"}
        self.assertFalse(visual_issues(request,data))
        data["rows"].append(["A",12])
        self.assertEqual([e["code"] for e in visual_issues(request,data)],["visual_category_not_unique"])

    def test_patch_preserves_every_other_field(self):
        draft=author()
        patched=revise_author(draft,{"limits":"修訂限制"})
        self.assertEqual(patched["limits"],"修訂限制")
        self.assertNotEqual(patched["limits"],draft["limits"])
        self.assertEqual({k:v for k,v in patched.items() if k!="limits"},{k:v for k,v in draft.items() if k!="limits"})
        with self.assertRaisesRegex(ValueError,"revision_unknown_author_field"):
            revise_author(draft,{"platform":{}})


if __name__=="__main__":
    unittest.main(verbosity=2)
