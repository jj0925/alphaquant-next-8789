"""One bounded R2 live session; Codex CLI is a text transport only."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import argparse
import sqlite3
from r2_session import Session, dispatch, read_events, STORE
from prepare_r2 import DEFAULT, DB, PIN, SNAP, sha, verify_bundle
from r2_query import wire

DISABLE = """shell_tool unified_exec view_image apps plugins browser_use browser_use_external
computer_use image_generation multi_agent multi_agent_v2 hooks memories code_mode code_mode_host
workspace_dependencies skill_search plugin_discovery_prefetch sleep_tool""".split()
TASK = """使用 Home Credit 探索組，自選一個值得調查的問題。請實際查閱並查詢，再依回傳決定如何驗證或深化。以繁體中文區分觀察、可能解釋與未驗證假說；交代分子、分母、範圍、粒度。無需訓練或提升 AUC。
以單一 JSON 回覆。探索步驟格式 {"reason":"本步目的","calls":[{"tool":"...","args":{...}}]}；同一步最多三個請求。完成時格式 {"report":"原文","claims":[{"event":整數,"source":"該回應的一個 source_refs","row":從零開始的列號,"column":"結果欄名","value":數值}]}。直接數字請提供逐格引用，衍生值在報告交代公式及其引用。可交付限制或缺口。
工具 brief/map/gaps 無參數；table 需 table，field 需 table,column。query 的 table 是基礎表，parent:true 可依目錄 join 直接父表。select 或 group 用 table.column 字串陣列；metrics 是陣列，每項為 ["count"]、["distinct",限定欄名]、["sum",限定欄名] 或 ["avg",限定欄名]；where 是 [限定欄名,比較符,值] 的陣列，AND 組合。limit 1～200。select 不可與 group/metrics 合用。每輪會收到歷史訊息及原始工具結果。"""

def run(resume=None):
    cli=shutil.which("codex")
    if resume:
        db=sqlite3.connect(STORE)
        events=read_events(db,resume)
        last=events[-1]
        result=next(e for e in reversed(events) if e["kind"]=="transport_result")
        assert last["kind"]=="close" and last["status"]=="failed"
        assert not result["receipt"]["usage"] and "usage limit" in str(result["errors"])
        assert not any(e["kind"]=="observation" for e in events)
        first_turn=result["turn"]+1
        assert first_turn<=8
        s=Session.__new__(Session)
        s.db,s.id,s.seq,s.mode,s.env=db,resume,last["seq"],"model",DEFAULT
        bundle=json.loads((DEFAULT/"environment.json").read_bytes())
        verify_bundle(DEFAULT,bundle)
        assert bundle==events[0]["resources"] and sha(DB)==PIN["db"]
        s.catalog=json.loads((DEFAULT/"catalog.json").read_bytes())
        sent=next(e for e in reversed(events) if e["kind"]=="model_request")
        assert sent["seq"]==result["receipt"]["packet"]
        history=json.loads(sent["stdin"])["history"]
        note="上輪交付原文已保存，JSON 結尾有多餘字元。請用嚴格 JSON 回覆，物件結束後不要附加文字。若要核對或深化，可自行請求查詢。"
        s.add("human_intervention",actor="engineering adapter",detail=note)
        history.append({"protocol":note})
        count=sum(e["kind"]=="call" and e["tool"] not in {"brief","map"} for e in events)
        pending=[]
    else:
        s=Session(mode="model")
        first_turn,count=1,0
        history=[{"role":"task","content":TASK}]
        pending=[]
    print("session",s.id,flush=True)
    assert sha(SNAP/"operator/manifest.json")==PIN["manifest"]
    for tool,args in [("table",{"table":"application_test"}),("table",{"table":"operator/split.csv"}),
                      ("query",{"table":"holdout","metrics":[["count"]]}),
                      ("query",{"sql":"ATTACH"}),("query",{"table":"read_csv","metrics":[["count"]]}),
                      ("query",{"table":"application_train","select":["application_train.unknown"]})]:
        error=dispatch(s.env,s.catalog,tool,args).get("error")
        assert error
        s.add("preflight",tool=tool,args=args,error=error)
    assert dispatch(s.env,s.catalog,"query",{"table":"application_train","metrics":[["count"]]})["data"]["rows"]==[(246008,)]
    if not resume:
        for t in ("brief","map"):
            n,r=s.call(t,{})
            pending.append((n,r))
            history.append(dict(event=n,tool=t,response=r))
    cmd=[cli,"-a","never","exec","--ignore-user-config","--ignore-rules","--ephemeral","--skip-git-repo-check",
         "-s","read-only","-m","gpt-6-luna","-c",'model_reasoning_effort="medium"',"-c","project_doc_max_bytes=0",
         "-c",'web_search="disabled"', "--json"]
    for feature in DISABLE:
        cmd.extend(["--disable",feature])
    cmd.extend(["--enable","skip_host_skill_discovery","-"])
    s.add("configuration",command=cmd,cli=subprocess.check_output([cli,"--version"],text=True).strip(),max_turns=8,max_calls=15)
    try:
        with tempfile.TemporaryDirectory() as cwd:
            for turn in range(first_turn,9):
                prompt=wire({"remaining_turns_including_this":9-turn,"history":history})
                packet=s.add("model_request",turn=turn,stdin=prompt,sha256=hashlib.sha256(prompt.encode()).hexdigest())
                for n,r in pending:
                    s.delivery(n,r,"submitted")
                env={k:v for k,v in os.environ.items() if not k.startswith("CODEX_") or k=="CODEX_HOME"}
                p=subprocess.run(cmd,input=prompt.encode(),capture_output=True,timeout=180,cwd=cwd,env=env)
                events=[]
                for line in p.stdout.decode("utf-8").splitlines():
                    if line.strip():
                        events.append(json.loads(line))
                items=[e["item"] for e in events if e["type"]=="item.completed"]
                messages=[i for i in items if i["type"]=="agent_message"]
                receipt=dict(thread=next((e["thread_id"] for e in events if e["type"]=="thread.started"),None),
                             items=[i["id"] for i in messages],usage=[e["usage"] for e in events if e["type"]=="turn.completed"],
                             packet=packet)
                errors=[e.get("message",e.get("error")) for e in events if e["type"] in ("error","turn.failed")]
                s.add("transport_result",turn=turn,receipt=receipt,exit_code=p.returncode,errors=errors,
                      runtime_errors=[i for i in items if i["type"]=="error"],messages=messages,item_types=[i["type"] for i in items])
                if p.returncode or not messages or not receipt["usage"]:
                    print("transport error",errors,p.stderr.decode(errors="replace")[-1600:],flush=True)
                    raise RuntimeError("CLI did not return completed turn")
                if any(i["type"] not in ("agent_message","reasoning","error") for i in items):
                    raise RuntimeError("unexpected native tool")
                for n,r in pending:
                    s.delivery(n,r,"acknowledged",receipt)
                pending=[]
                answer=messages[-1]["text"]
                print("completed",turn,receipt["thread"],flush=True)
                history.append({"role":"model","content":answer})
                clean=answer.strip()
                if clean.startswith("```"):
                    clean=clean.split("\n",1)[1].rsplit("```",1)[0]
                try:
                    action=json.loads(clean)
                except ValueError:
                    history.append({"protocol":"Please respond with the requested JSON."})
                    continue
                if "report" in action:
                    s.add("model_deliverable",transport=receipt,raw=answer)
                    s.observe(action["report"],action.get("claims",[]))
                    s.add("close",status="model_delivered",completed_turns=turn)
                    return
                calls=action.get("calls",[])
                if not isinstance(calls,list) or not 1<=len(calls)<=3 or count+len(calls)>15:
                    history.append({"protocol":"Tool budget or format invalid. Return a bounded request or the final report."})
                    continue
                for req in calls:
                    n,r=s.call(req["tool"],req["args"])
                    pending.append((n,r))
                    history.append(dict(event=n,tool=req["tool"],response=r))
                    count+=1
            s.add("close",status="budget_exhausted",attempts=8)
    except Exception as exc:
        s.add("close",status="failed",reason=str(exc))
        raise

if __name__=="__main__":
    p=argparse.ArgumentParser(); p.add_argument("--resume")
    run(p.parse_args().resume)
