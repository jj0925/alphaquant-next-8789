"""Independently audit and export this locally sealed Slice 1.1 run. No model calls."""
import csv
import io
import json
import math

from build_home_credit import reader
from prepare_r2 import DB, PIN, SNAP, sha
from r2_query import wire
from run_scholar_slice11 import CORE, PRIVATE, PRINCIPAL
from scholar_phase01 import Workspace, digest_bytes, require
from serve_scholar_review import read_view
from srp_v021 import Submission11, VERSION


def save(filename, value):
    (PRIVATE/filename).write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


def main():
    run=json.loads((PRIVATE/"run.json").read_bytes())
    artifacts={}
    view=read_view(PRIVATE,PRINCIPAL,VERSION,artifacts=artifacts)
    sid=run["session_id"]
    with Workspace(PRIVATE/"workspace.sqlite3") as ws:
        scholar=ws.for_principal(*PRINCIPAL)
        journal=scholar.session_events(sid)
        drafts=Submission11(scholar).drafts(sid)
        package=scholar.submission(run["submission_id"])
    saved_hash=package.pop("payload_sha256")
    require(digest_bytes(wire(package).encode())==saved_hash,"revision_integrity")
    package["payload_sha256"]=saved_hash
    require(sha(DB)==PIN["db"] and sha(SNAP/"operator/manifest.json")==PIN["manifest"],"frozen_snapshot")
    ref=next(iter(view["evidence"]["references"].values()))
    query=next(e for e in journal if e["seq"]==ref["event"])
    require(any(e["kind"]=="delivery" and e.get("source")==query["seq"]
                and e.get("status")=="acknowledged" for e in journal),"query_delivery_receipt")
    # Exact counts via DuckDB SQL bypass the R2 query compiler and the SRP projections.
    with reader(DB) as connection:
        counts=connection.execute("""
            SELECT NAME_INCOME_TYPE, COUNT(*), COUNT(TARGET), SUM(CAST(TARGET AS BIGINT))
            FROM application_train GROUP BY NAME_INCOME_TYPE ORDER BY NAME_INCOME_TYPE
        """).fetchall()
    checked=[]
    projection=view["evidence"]["visuals"]["V1"]
    for index,(category,n,labelled,positive) in enumerate(counts):
        source=ref["data"]["rows"][index]
        require((source[0],source[2])==(category,n) and labelled==n and
                math.isclose(source[1],positive/labelled,rel_tol=1e-14),"query_recount")
        visual=projection["rows"][index]
        require(visual["category"]==category and visual["raw"]==source[1] and
                math.isclose(float(visual["display"]),100*positive/labelled,abs_tol=.005),"native_visual_recount")
        checked.append({"category":category,"n":n,"labelled":labelled,"target_1":positive,"percent":visual["display"]})
    artifact=view["artifacts"][0]
    data=artifacts[artifact["id"]][0]
    require(artifact["generation"]["implementation_sha256"]==sha(PRIVATE/"artifact-producer.py"),"producer_digest")
    require(artifact["provenance"]["result_sha256"]==digest_bytes(wire(ref["data"]).encode()),"artifact_source")
    export=list(csv.DictReader(io.StringIO(data.decode())))
    require(len(export)==len(checked) and all(e["category"]==c["category"] and e["display_value"]==c["percent"]
            for e,c in zip(export,checked)),"artifact_data")
    outcome={"snapshot":"r21-v1","root_session":sid,"submission_id":run["submission_id"],
             "revision_sha256":saved_hash,"core_sha256":sha(CORE),"query_response_event":query["seq"],
             "query_request_event":query["request"],"groups":checked,
             "sum_applications":sum(r["n"] for r in checked),"claim_cells_verified":len(view["evidence"]["verified_cells"]),
             "model_calls":len(view["inspector"]["rounds"]),
             "artifact":{**artifact,"sealed_csv_has_group_count":"source_count" in export[0]},
             "numbered_source":"Exact independent COUNT/SUM on the frozen explore DuckDB"}
    save("live-verification.json",outcome)
    save("revision-v0.2.1.json",package)
    save("model-replay.json",journal)
    save("draft-history.json",drafts)
    save("prompt-review.json",view["inspector"])
    print(wire(outcome))


if __name__=="__main__":
    main()
