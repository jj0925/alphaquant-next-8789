"""Offline R3 acceptance. Scripted transport, real frozen R2 queries, separate journal."""
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
import uuid

import r3_researcher as r
from r2_query import wire
from r2_session import Session,dispatch,read_events
from r3_contract import check_schema,evaluate,parse_action
from r3_transport import interpret

RUN = r.RUNS/"acceptance"/uuid.uuid4().hex
STORE = RUN/"events.sqlite3"
LEGACY = r.ROOT/"runs/r2-first-live/replay.json"


def tool_request(*calls):
    return wire({"type":"tool_request","decision":"測試編排，無模型呼叫",
                 "calls":[{"tool":name,"args_json":wire(args)} for name,args in calls],"output":None})


def output(kind="preliminary_investigation", evidence=None):
    return {
        "positioning":{"primary_area":None,"secondary_areas":[],"classification_note":"測試暫未分類",
                       "subject":"申請標籤","question":"標籤分布如何？","motivation":"核對機器可讀交付"},
        "content":{"deliverable_type":kind,"direction":{"kind":"exploration","text":"描述標籤分布"},
                   "executed":["探索組標籤計數"],"next_approach":"檢查其他可用分層",
                   "value":"建立可複查分母","summary":"這是測試交付","limitations":["僅探索組"],"stop_reason":"測試條件已涵蓋"},
        "lifecycle":{"evidence":evidence or [],"relations":[]},
    }


def final(out):
    return wire({"type":"final","decision":"測試停止","calls":[],"output":out})


class ScriptedTransport:
    mode = "simulation"
    config = {"transport":"scripted_fixture","model_calls":0}

    def __init__(self, *steps):
        self.steps=iter(steps)

    def __call__(self,prompt):
        step=next(self.steps)
        if isinstance(step,BaseException):
            raise step
        text=step(prompt) if callable(step) else step
        return {"status":"completed","thread":"fixture","usage":{"mock":True},"exit_code":0,
                "messages":[{"id":"fixture-item","type":"agent_message","text":text}],
                "diagnostics":[],"stderr":"","unexpected":[]}


def events(outcome):
    with sqlite3.connect(STORE) as db:
        return read_events(db,outcome["session_id"])


LABELS = {"table":"application_train","group":["application_train.TARGET"],"metrics":[["count"]]}


def query_answer(prompt):
    transcript=json.loads(prompt.rsplit("## 有序互動紀錄與當前預算\n",1)[1])
    record=next(x for x in transcript["history"] if x.get("response",{}).get("tool")=="query")
    seq, response=record["response_event"],record["response"]
    assert response["data"]["rows"]==[[0,226148],[1,19860]]
    refs=[{"event":seq,"source":response["source_refs"][0],"row":i,"column":"count"} for i in (0,1)]
    claim={"kind":"observation","support":"supported","text":"TARGET=1 有 19,860 筆",
           "refs":refs[1:],"numeric":{"value":19860,"method":"direct","digits":0,"basis":"TARGET=1 計數"}}
    # Derived numerical difference intentionally uses two real cited cells.
    delta={"kind":"observation","support":"supported","text":"兩標籤組人數差",
           "refs":refs,"numeric":{"value":206288,"method":"difference","digits":0,"basis":"TARGET=0 − TARGET=1"}}
    return final(output(evidence=[claim,delta]))


class Acceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets=r.config()
        cls.schema=json.loads(cls.assets["exchange.schema.json"])
        cls.tools=json.loads(cls.assets["tools.json"])
        s=Session(store=STORE)
        cls.catalog=s.catalog
        cls.bundle=s.events()[0]["resources"]
        cls.resources,_=r.r2_resources(s)
        s.db.close()

    def run_fixture(self,*steps, budget=None):
        return r.run(ScriptedTransport(*steps),store=STORE,runs=RUN,budget=budget)

    def test_01_historical_exchange_and_diagnostics(self):
        previous=json.loads(LEGACY.read_bytes())
        payload={x["seq"]:x for x in previous}
        self.assertIn("沒有可呼叫",payload[10]["messages"][-1]["text"])
        warning=payload[21]["runtime_errors"]
        self.assertEqual(len(warning),2)
        simulated=[{"type":"thread.started","thread_id":"fixture"}]
        simulated += [{"type":"item.completed","item":item} for item in warning]
        simulated += [{"type":"item.completed","item":{"type":"agent_message","id":"fixture","text":"{}"}},
                      {"type":"turn.completed","usage":{"output_tokens":1}}]
        self.assertEqual(interpret("\n".join(map(wire,simulated)),"warning stderr",0)["status"],"completed")
        self.assertEqual(len(interpret("\n".join(map(wire,simulated)),"warning stderr",0)["diagnostics"]),2)
        simulated.append({"type":"item.started","item":{"type":"command_execution","id":"blocked"}})
        self.assertEqual(interpret("\n".join(map(wire,simulated)),"",0)["status"],"unexpected_native_item")
        self.assertEqual(interpret('{"type":"error","message":"usage limit"}',"",1)["status"],"quota")
        self.assertEqual(interpret('{"type":"error","message":"closed"}',"",1)["status"],"transport_failed")
        self.assertEqual(interpret('{"type"', "partial timeout", None,True)["status"],"timeout")

    def test_02_format_validation_and_repair(self):
        previous=json.loads(LEGACY.read_bytes())
        damaged=next(e for e in previous if e["seq"]==39)["messages"][-1]["text"]
        valid=tool_request(("map",{}))
        for raw in (damaged,valid[:-1],valid+"x",'[{}]',valid.replace('"tool_request"','"unknown"'),
                    '{"type":"tool_request","type":"final"}',valid.replace('null','1e999')):
            with self.subTest(raw=raw[:20]),self.assertRaises(ValueError):
                parse_action(raw,self.schema,self.tools,self.catalog,12,3)
        out=self.run_fixture(damaged,valid,final(output("research_gap")))
        journal=events(out)
        self.assertEqual(out["status"],"completed")
        self.assertTrue(any(e.get("status")=="rejected" for e in journal if e["kind"]=="r3_parse"))
        self.assertEqual(next(e for e in journal if e["kind"]=="r3_transport")["result"]["messages"][-1]["text"],damaged)

    def test_03_batch_atomic_validation(self):
        mixed=tool_request(("query",LABELS),("table",{"table":"application_test"}))
        out=self.run_fixture(mixed,mixed)
        self.assertEqual(out["evidence"]["verification"],"not_completed")
        self.assertEqual(out["stop_reason"],"format_failed")
        self.assertEqual([e["tool"] for e in events(out) if e["kind"]=="call"],["brief","map"])

    def test_04_r2_isolation(self):
        s=Session(store=STORE)
        for args in ({"table":"application_test","metrics":[["count"]]},
                     {"table":"holdout","metrics":[["count"]]},
                     {"table":"read_csv","metrics":[["count"]]},
                     {"table":"operator/split.csv","metrics":[["count"]]}, {"sql":"ATTACH"}):
            self.assertIn("error",dispatch(s.env,s.catalog,"query",args))
            with self.assertRaises(ValueError):
                parse_action(tool_request(("query",args)),self.schema,self.tools,self.catalog,12,3)
        s.db.close()

    def test_05_three_deliverables_and_negative_result(self):
        schema=json.loads(self.assets["r1-output.schema.json"])
        self.assertEqual(schema,self.schema["properties"]["output"]["anyOf"][0])
        for kind in ("proposal","preliminary_investigation","research_gap"):
            out=output(kind)
            check_schema(schema,out)
            self.assertEqual(parse_action(final(out),self.schema,self.tools,self.catalog,12,3)[0]["output"],out)
        def negative(prompt):
            parsed=json.loads(query_answer(prompt))
            parsed["output"]["lifecycle"]["evidence"][0].update(support="not_supported",text="原先猜想的 TARGET=1 數量未獲支持")
            return wire(parsed)
        handoff=self.run_fixture(tool_request(("query",LABELS)),negative)
        self.assertEqual(handoff["status"],"completed")
        self.assertEqual(handoff["output"]["lifecycle"]["evidence"][0]["support"],"not_supported")
        self.assertEqual(handoff["evidence"]["verification"],"pass")

    def test_06_interruption_and_verify_cli(self):
        out=self.run_fixture(KeyboardInterrupt())
        self.assertEqual(out["status"],"incomplete")
        self.assertEqual(out["stop_reason"],"operator_interrupted")
        p=subprocess.run([sys.executable,str(r.ROOT/"scripts/r3_researcher.py"),"verify",out["session_id"],
                          "--store",str(STORE)],capture_output=True)
        self.assertEqual(p.returncode,2)
        self.assertEqual(json.loads(p.stdout)["verification"],"not_completed")

    def test_07_evidence_and_failure_modes(self):
        out=self.run_fixture(tool_request(("query",LABELS)),query_answer)
        journal=events(out)
        self.assertEqual(r.verify(journal)["verification"],"pass")
        authored=out["output"]
        valid=r.evidence_before(journal)
        for mutation,expected in (("event","unknown_event"),("source","unknown_source"),("value","numeric_mismatch")):
            altered=deepcopy(authored)
            item=altered["lifecycle"]["evidence"][0]
            if mutation=="event":
                item["refs"][0]["event"]=999999
            elif mutation=="source":
                item["refs"][0]["source"]="missing"
            else:
                item["numeric"]["value"]+=1
            self.assertIn(expected,evaluate(altered,valid)["checks"][0]["issues"])
        not_delivered=[x for x in valid if x["kind"]!="delivery"]
        self.assertIn("delivery_unconfirmed",evaluate(authored,not_delivered)["checks"][0]["issues"])
        altered=deepcopy(authored)
        altered["lifecycle"]["evidence"][1]["numeric"]["method"]="other"
        self.assertEqual(evaluate(altered,valid)["verification"],"insufficient")
        (RUN/"example-session.txt").write_text(out["session_id"],encoding="ascii")

    def test_08_dynamic_context(self):
        assets,versions=r.config(),r.current_versions()
        original=r.assemble(assets,versions,self.resources,self.bundle,r.BUDGET)
        alt=deepcopy(self.resources)
        alt[0]["response"]["data"]["markdown"]="替代背景：合成文字，只用於組裝測試。"
        changed=r.assemble(assets,versions,alt,self.bundle,r.BUDGET)
        self.assertIn("替代背景",changed)
        self.assertNotIn("替代背景",original)
        self.assertEqual(original.split("## R1 語意")[0],changed.split("## R1 語意")[0])
        self.assertIn("Adapter 會在本機驗證並執行 calls",original)

    def test_09_independent_reader(self):
        out=self.run_fixture(tool_request(("query",LABELS)),query_answer)
        folder=RUN/out["session_id"]
        proc=subprocess.run([sys.executable,str(r.ROOT/"scripts/read_research_handoff.py"),
                             str(folder/"handoff.json")],capture_output=True)
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["evidence"]["verification"],"pass")
        self.assertEqual(json.loads(proc.stdout)["mode"],"simulation")
        first=next(e for e in events(out) if e["kind"]=="r3_request")
        self.assertEqual((folder/"prompt-preview.md").read_bytes(),first["stdin"].encode())
        raw=out["raw_model_ref"]
        receipt=next(e for e in events(out) if e["seq"]==raw["event"])
        self.assertEqual((folder/raw["path"]).read_bytes(),receipt["result"]["messages"][-1]["text"].encode())
        (RUN/"example-session.txt").write_text(out["session_id"],encoding="ascii")


if __name__=="__main__":
    RUN.mkdir(parents=True)
    with (RUN/"tests.txt").open("w",encoding="utf-8") as log:
        result=unittest.TextTestRunner(stream=log,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Acceptance))
    print(RUN)
    print((RUN/"tests.txt").read_text(encoding="utf-8"))
    sys.exit(not result.wasSuccessful())
