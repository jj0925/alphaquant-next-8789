"""Replay the lost query predicates and check the model-facing projection offline."""
from copy import deepcopy
import json
import unittest

from scholar_exchange import paired_tool_response
from run_scholar_slice12 import RETRY, Profile12


class ContextReplay(unittest.TestCase):
    def test_all_three_original_predicates_reach_each_delivery_turn(self):
        events = json.loads((RETRY / "model-replay.json").read_bytes())
        journal = {event["seq"]: event for event in events}
        profile = Profile12()
        for prompt_event in (65, 74, 78):
            packet = journal[prompt_event]
            history = json.loads(packet["stdin"].rsplit("## 互動紀錄與剩餘預算\n", 1)[1])["history"]
            self.assertNotIn("-365", packet["stdin"])
            self.assertNotIn("-730", packet["stdin"])
            updated = [
                paired_tool_response(events[:prompt_event - 1], item["response_event"], item["response"])
                if "response_event" in item else item
                for item in history
            ]
            sent = profile.prompt_history(updated + [{"model_visible_reply": "old draft"}])
            paired = {item["response_event"]: item for item in sent if "response_event" in item}
            for seq in (60, 62, 64):
                result = paired[seq]
                self.assertEqual(result["request_event"], seq - 1)
                self.assertEqual(result["request"]["args"]["where"], journal[seq - 1]["args"]["where"])
                self.assertEqual(result["response"], journal[seq]["response"])
            self.assertNotIn("old draft", json.dumps(sent))

    def test_rejects_changed_result(self):
        events = json.loads((RETRY / "model-replay.json").read_bytes())
        altered = deepcopy(events[59]["response"])
        altered["data"]["rows"][0][-1] += 1
        with self.assertRaisesRegex(ValueError, "journal_response_mismatch"):
            paired_tool_response(events, 60, altered)


if __name__ == "__main__":
    unittest.main(verbosity=2)
