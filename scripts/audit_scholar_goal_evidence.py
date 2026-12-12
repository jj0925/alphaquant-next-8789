"""Replay real rejected Scholar authors without writing to private sessions."""
import json
import unittest

from jsonschema import Draft202012Validator
from r3_researcher import evidence_before
from run_scholar_slice12 import PRIVATE,RETRY
from srp_v02 import AUTHOR as AUTHOR02,R1
from srp_v021 import AUTHOR as AUTHOR11
from srp_v022 import AUTHOR,Submission12


class EvidenceReplay(unittest.TestCase):
    def test_anchor_and_six_source_roots_are_reported_together(self):
        events=json.loads((RETRY/"model-replay.json").read_bytes())
        draft=json.loads((RETRY/"draft-history.json").read_bytes())[0]["body"]
        store=object.__new__(Submission12)
        store.author_schema=json.loads(AUTHOR02.read_bytes())
        store.r1_schema=json.loads(R1.read_bytes())
        store.schema11=json.loads(AUTHOR11.read_bytes())
        store.schema12=Draft202012Validator(json.loads(AUTHOR.read_bytes()))
        store.acceptance=None
        errors,*_=store._validate(draft,evidence_before(events[:76]))
        self.assertEqual({error["code"] for error in errors},{"unanchored_reference","invalid_evidence"})
        roots=[error for error in errors if error["code"]=="invalid_evidence"]
        self.assertEqual(len(roots),6)
        self.assertEqual([error["actual"]["tool"] for error in roots],["table","field","field","field","field","table"])
        self.assertEqual(sum(len(error["blocked"]) for error in roots),10)

    def test_bad_reference_does_not_report_its_arm_mark_again(self):
        events=json.loads((PRIVATE/"model-replay.json").read_bytes())
        draft=json.loads((PRIVATE/"draft-history.json").read_bytes())[0]["body"]
        store=object.__new__(Submission12)
        store.author_schema=json.loads(AUTHOR02.read_bytes())
        store.r1_schema=json.loads(R1.read_bytes())
        store.schema11=json.loads(AUTHOR11.read_bytes())
        store.schema12=Draft202012Validator(json.loads(AUTHOR.read_bytes()))
        store.acceptance=None
        errors,*_=store._validate(draft,evidence_before(events[:51]))
        self.assertEqual([error["code"] for error in errors],["invalid_reference"])
        self.assertEqual(errors[0]["path"],"/references/0/source")


if __name__=="__main__":
    unittest.main(verbosity=2)
