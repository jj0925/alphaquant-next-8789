"""Offline session journal. Transport receipts are explicit; simulation has its own mode."""
import argparse
import json
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from prepare_r2 import DEFAULT, DB, ROOT, PIN, sha, verify_bundle, require
from research_resources import respond
from r2_query import query, wire

STORE = ROOT/"runs/r2-sessions.sqlite3"


def dispatch(env, catalog, tool, args):
    if tool == "query":
        return query(DB,catalog,args)
    shapes = {"brief":set(),"map":set(),"gaps":set(),"table":{"table"},"field":{"table","column"}}
    if tool not in shapes or not isinstance(args,dict) or args.keys()!=shapes[tool] or any(type(x)!=str for x in args.values()):
        return dict(version=1,snapshot=catalog["snapshot"],tool=tool,source_refs=[],error={"code":"invalid_tool_request"})
    out = respond(catalog,tool,**args,brief=env/"brief.md")
    if tool == "map":
        out["data"]["tools"] = [*out["data"]["tools"],"query"]
    return out


class Session:
    def __init__(self, env=DEFAULT, mode="simulation", store=STORE):
        require(mode in ("simulation","model"),"invalid session mode")
        self.env = env
        report = json.loads((env/"environment.json").read_bytes())
        verify_bundle(env, report)
        require(sha(DB)==PIN["db"], "snapshot changed")
        self.catalog=json.loads((env/"catalog.json").read_bytes())
        self.id=uuid.uuid4().hex
        self.mode=mode
        self.seq=0
        store.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(store)
        self.db.execute("CREATE TABLE IF NOT EXISTS events(session TEXT, seq INTEGER, body TEXT, PRIMARY KEY(session,seq))")
        self.add("open", mode=mode, resources=report)

    def add(self,kind,**body):
        event=dict(session=self.id,seq=self.seq+1,kind=kind,time=datetime.now(timezone.utc).isoformat(),**body)
        with self.db:
            self.db.execute("INSERT INTO events VALUES(?,?,?)",(self.id,event["seq"],wire(event)))
        self.seq+=1
        return self.seq

    def call(self,tool,args):
        request=self.add("call",tool=tool,args=args)
        response=dispatch(self.env,self.catalog,tool,args)
        seq=self.add("response",request=request,response=response)
        return seq,response

    def delivery(self,source,content,status,receipt=None):
        allowed = ("simulated_received","failed","provided") if self.mode=="simulation" else ("submitted","acknowledged","failed","provided")
        require(status in allowed and (status!="acknowledged" or receipt), "invalid delivery evidence")
        return self.add("delivery",source=source,content=content,status=status,receipt=receipt)

    def initial(self, response_ids):
        records={e["seq"]:e["response"] for e in self.events() if e["kind"]=="response"}
        payload=[{"role":"user","content":wire([records[i] for i in response_ids])}]
        seq=self.add("initial",responses=response_ids,content=payload)
        return seq,payload

    def events(self):
        return read_events(self.db,self.id)

    def observe(self,text,claims):
        issues=validate(self.events(),claims)
        return self.add("observation",text=text,claims=claims,issues=issues)


def read_events(db,sid):
    rows=db.execute("SELECT body FROM events WHERE session=? ORDER BY seq",(sid,)).fetchall()
    require(rows,"unknown session")
    return [json.loads(x[0]) for x in rows]


def validate(events,claims):
    responses={e["seq"]:e["response"] for e in events if e["kind"]=="response"}
    received={e["source"] for e in events if e["kind"]=="delivery" and type(e["source"]) is int
              and e["status"] in ("simulated_received","acknowledged") and e["content"]==responses.get(e["source"])}
    initial={e["seq"]:e for e in events if e["kind"]=="initial"}
    for e in events:
        if e["kind"]=="delivery" and e["status"] in ("simulated_received","acknowledged"):
            packet=initial.get(e["source"])
            if packet and packet["content"]==e["content"]:
                received.update(packet["responses"])
    issues=[]
    for c in claims:
        try:
            n=c["event"]
            require(n in responses,"unknown_event")
            response=responses[n]
            require(c["source"] in response["source_refs"],"unknown_source")
            require(n in received,"delivery_unconfirmed")
            if "value" in c:
                d=response["data"]
                i=c["row"]
                require(type(i) is int and i>=0,"invalid_row")
                actual=d["rows"][i][d["columns"].index(c["column"])]
                require(type(actual) in (int,float) and type(c["value"]) in (int,float) and actual==c["value"],"numeric_mismatch")
        except (IndexError,KeyError,ValueError,TypeError) as exc:
            issues.append(str(exc))
    return issues


if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="op",required=True)
    t=sub.add_parser("tool"); t.add_argument("name"); t.add_argument("params",nargs="?",default="{}")
    for name in ("replay","verify"):
        t=sub.add_parser(name); t.add_argument("session")
    a=p.parse_args()
    if a.op=="tool":
        s=Session()
        _,out=s.call(a.name,json.loads(a.params))
        print(wire(out))
        print("local simulation session "+s.id,file=sys.stderr)
        sys.exit(int("error" in out))
    with sqlite3.connect(f"{STORE.as_uri()}?mode=ro",uri=True) as db:
        events=read_events(db,a.session)
        if a.op=="replay":
            print(wire(events))
        else:
            checks=[{"seq":e["seq"],"issues":validate(events[:i],e["claims"])}
                    for i,e in enumerate(events) if e["kind"]=="observation"]
            print(wire(checks))
            sys.exit(int(any(c["issues"] for c in checks)))
