"""Run a redacted, fixed-query retrieval audit over the reviewed local corpus."""

import argparse
import json
from pathlib import Path

from me_memory import load_snapshot, retrieve


QUERIES = (
    ("recent", "近期分期付款是否比全部歷史更有用？", "local_review", {"HC18-U09", "HC18-U10", "HC18-U20", "HC18-U21"}),
    ("auxiliary", "如何從歷史貸款行為學到有價值的輔助特徵？", "local_review", {"HC18-U16", "HC18-U17", "HC18-U18", "HC18-U19", "HC18-U20", "HC18-U22"}),
    ("prune", "大幅刪除特徵後，模型表現是否能維持？", "local_review", {"HC18-U05", "HC18-U06", "HC18-U07", "HC18-U08"}),
    ("synonym", "Can out-of-fold scores support a nested model?", "local_review", {"HC18-U16", "HC18-U18"}),
    ("grain", "列級和客戶層的 groupkfold 如何區分？", "local_review", {"HC18-U03", "HC18-U18"}),
    ("failure", "輔助特徵是否有過擬合反例？", "local_review", {"HC18-U17", "HC18-U16", "HC18-U18"}),
    ("version", "分期付款的標籤窗口和版本設定如何比較？", "local_review", {"HC18-U20", "HC18-U21"}),
    ("absent", "Can image convolution classify radiology scans?", "local_review", set()),
    ("blocked-evolution", "分期付款與歷史貸款的輔助特徵", "evolution", set()),
    ("blocked-scholar", "分期付款與歷史貸款的輔助特徵", "scholar", set()),
)


def audit(bundle, limit):
    results = []
    for case, query, audience, expected in QUERIES:
        reply = retrieve(bundle, query, audience=audience, limit=limit)
        hits = {hit["id"] for hit in reply["hits"]}
        results.append({k: reply[k] for k in ("snapshot_id", "query", "audience", "limit", "total_hits")}
                       | {"case": case, "expected": sorted(expected),
                          "hits": [{"id": hit["id"], "reasons": hit["reasons"]} for hit in reply["hits"]],
                          "found": sorted(hits & expected), "missed": sorted(expected - hits),
                          "extra": sorted(hits - expected)})
    return {"review_status": "expectations_set_by_implementation_author",
            "tests": results, "totals": {name: sum(len(r[name]) for r in results)
                                         for name in ("found", "missed", "extra")}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--limit", type=int, default=6)
    args = parser.parse_args()
    result = audit(load_snapshot(args.snapshot), args.limit)
    with args.output.open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result["totals"]))
    if any(test["hits"] for test in result["tests"] if test["case"].startswith("blocked-")):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
