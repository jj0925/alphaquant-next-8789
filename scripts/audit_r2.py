"""Executable acceptance on real sources. Only the transport peer is simulated."""
import csv
import json
import tempfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from prepare_r2 import CSV, DEFAULT, ROOT, ZIP, prepare, require, sha
from r2_session import Session, validate
import r2_query


def oracle():
    with (ROOT/"data/r21-v1/operator/split.csv").open(newline="") as f:
        ids={int(r["id"]) for r in csv.DictReader(f) if r["part"]=="explore"}
    labels={}
    with (CSV/"application_train.csv").open(newline="") as f:
        for r in csv.DictReader(f):
            k=int(r["SK_ID_CURR"])
            if k in ids:
                labels[k]=int(r["TARGET"])
    counts=Counter()
    owners=set()
    with (CSV/"bureau.csv").open(newline="") as f:
        for r in csv.DictReader(f):
            k=int(r["SK_ID_CURR"])
            if k in labels:
                counts[labels[k]]+=1
                owners.add(k)
    return Counter(labels.values()),counts,Counter(labels[k] for k in owners)


def main():
    report=json.loads((DEFAULT/"environment.json").read_bytes())
    require(prepare(DEFAULT,CSV,ZIP)=="revalidated_same_version","reuse")
    # Previously ready test directory must lose readiness on failure or interruption.
    with tempfile.TemporaryDirectory(dir=DEFAULT.parent) as tmp:
        env=Path(tmp)
        for problem in ("missing","mismatch","interrupt"):
            (env/"environment.json").write_text(json.dumps(report))
            try:
                if problem=="missing":
                    prepare(env,env,ZIP)
                elif problem=="mismatch":
                    (env/"application_train.csv").write_bytes(b"changed")
                    prepare(env,env,ZIP)
                else:
                    with patch("prepare_r2.sources",side_effect=KeyboardInterrupt):
                        prepare(env,CSV,ZIP)
            except (FileNotFoundError,ValueError,KeyboardInterrupt):
                require(not (env/"environment.json").exists() and (env/"last_failure.txt").is_file(),problem)
            else:
                raise AssertionError(problem)
    s=Session()
    def received(tool,args):
        n,r=s.call(tool,args)
        s.delivery(n,r,"simulated_received","local acceptance harness")
        return n,r
    packets=[]
    for name in ("brief","map"):
        n,r=s.call(name,{})
        packets.append(n)
        s.delivery(n,r,"provided")
    initial_id,initial=s.initial(packets)
    s.delivery(initial_id,initial,"simulated_received","test receiver; no model call")
    brief_claim={"event":packets[0],"source":s.events()[1+1]["response"]["source_refs"][0]}
    assert not validate(s.events(),[brief_claim])
    assert validate(s.events()[:-1],[brief_claim])==["delivery_unconfirmed"]
    received("field",{"table":"bureau_balance","column":"STATUS"})
    single={"table":"application_train","group":["application_train.TARGET"],"metrics":[["count"]]}
    joined={"table":"bureau","parent":True,"group":["application_train.TARGET"],
            "metrics":[["count"],["distinct","application_train.SK_ID_CURR"]]}
    _,one=received("query",single)
    event,two=received("query",joined)
    a,b,c=oracle()
    assert one["data"]["rows"]==[(i,a[i]) for i in (0,1)]
    assert two["data"]["rows"]==[(i,b[i],c[i]) for i in (0,1)]
    # Check selected projections, filters, count, row/byte limits and denied operations.
    field="application_train.TARGET"
    _,filtered=received("query",{"table":"application_train","where":[[field,"=",1]],"metrics":[["count"]]})
    assert filtered["data"]["rows"]==[(a[1],)]
    _,sample=received("query",{"table":"application_train","select":[field],"limit":1})
    assert len(sample["data"]["rows"])==1 and sample["data"]["truncated"]
    cols=["application_train."+x for x in ("ORGANIZATION_TYPE","OCCUPATION_TYPE","NAME_INCOME_TYPE","NAME_HOUSING_TYPE","NAME_EDUCATION_TYPE","NAME_FAMILY_STATUS","NAME_CONTRACT_TYPE","NAME_TYPE_SUITE")]
    _,wide=received("query",{"table":"application_train","select":cols,"limit":200})
    assert len(r2_query.wire(wide).encode())<=r2_query.MAX_BYTES
    with patch.object(r2_query,"MAX_BYTES",1024):
        _,small=received("query",{"table":"application_train","select":cols,"limit":200})
        assert small["data"]["truncated"] and len(small["data"]["rows"])<200 and len(r2_query.wire(small).encode())<=1024
    for req in ({"sql":"UPDATE"},{"sql":"ATTACH"},{"table":"application_test","metrics":[["count"]]},
                {"table":"bureau","select":["bureau.unknown"]},{"table":"read_csv","metrics":[["count"]]},
                dict(single,limit=201)):
        assert "error" in received("query",req)[1]
    with patch.object(r2_query,"SECONDS",0.01):
        _,timed=received("query",{"table":"bureau_balance","metrics":[["distinct","bureau_balance.SK_ID_BUREAU"]]})
        assert timed["error"]["code"]=="query_timeout"
    s.add("human_intervention",actor="test harness",detail="Recorded acceptance-only timeout and byte-cap overrides")
    claim={"source":two["source_refs"][-1],"event":event,"row":0,"column":"count","value":b[0]}
    s.observe("探索組 TARGET=0 且有聯徵歷史的信用紀錄數", [claim])
    assert not s.events()[-1]["issues"]
    negatives=[dict(claim,value=-1),dict(claim,source="unknown"),dict(claim,event=9999)]
    assert all(validate(s.events(),[x]) for x in negatives)
    s.add("close",status="test_complete",model_calls=0)
    evidence=dict(session=s.id,mode=s.mode,events=len(s.events()),environment_sha256=sha(DEFAULT/"environment.json"),
                  single=one["data"],joined=two["data"],oracle="Python CSV + Counter + set",
                  negatives=[validate(s.events(),[x]) for x in negatives],
                  controls=["timeout","row limit","byte cap","table/column/operation rejection","source failure","altered source","injected interruption","same-version reuse"])
    print(json.dumps(evidence,indent=2,ensure_ascii=False))
    (ROOT/"runs/r2-acceptance.json").write_text(json.dumps(evidence,indent=2,ensure_ascii=False),encoding="utf-8")


if __name__=="__main__":
    main()
