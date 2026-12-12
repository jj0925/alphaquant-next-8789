"""Produce a source-by-source Memory inventory and re-check pinned references."""

import argparse
from collections import Counter
import json
from pathlib import Path

from me_memory import load_snapshot, locate, resolve_evidence, sha_file


COVERAGE = {
    "N001": ("狀態分組、整體交叉驗證", "分期 DPD 與付款差額尚未拆成獨立單元"),
    "N002": ("兩層聚合、比較結果的位置", "三組結果的具體數值與權重差異可補成獨立結果"),
    "N003": ("虛無重要度、全局特徵篩選風險", "已留證據位置，置換輸出與門檻敏感度待細化"),
    "N005": ("縮減流程、激進刪除的負面結果", "公開排行榜與交叉驗證差異留為可核對限制"),
    "N007": ("以近期貸款選全史、作者整體分數", "近期信用卡、最新一筆與趨勢特徵可另拆"),
    "N010": ("Hyperopt 預算與驗證配置", "本地保存版本未找到可確認的最佳分數"),
    "N011": ("比率特徵與模型相依結果", "外部評分、年齡及就業天數的觀察未拆分"),
    "W002": ("相似度抽樣的正負結果、期限假說", "成員方法與附件來源應再拆開，附錄部分圖缺失"),
    "W003": ("歷史輔助模型、附表反例", "月序列與利率重建尚未單獨收錄，切分細節待查"),
    "W004": ("兩層預測、不同驗證粒度、作者 CV", "作者報告增量的可比性、歷史序列及附表風險待細化"),
    "W005": ("逾期輔助標籤、正文與程式版本差異", "不能由附表名稱確認其切分，保留此缺口"),
    "W006": ("推估期限與利率、分類索引限制", "缺值及數值警告尚未拆成獨立結果"),
}


def review(snapshot, root):
    results = []
    for source in snapshot["sources"]:
        key = source["id"].removeprefix("M1-HC18-")
        if key not in COVERAGE:
            continue
        scope, missing = COVERAGE[key]
        units = [unit for unit in snapshot["units"] if unit["source"] == source["id"]]
        pinned = sha_file(locate(root, source["file"])) == source["sha256"]
        if not pinned:
            raise ValueError("Source bytes changed since the snapshot")
        references = sum(bool(resolve_evidence(root, ref).strip()) for unit in units for ref in unit["evidence"])
        expected = sum(len(unit["evidence"]) for unit in units)
        if references != expected:
            raise ValueError("At least one source citation did not resolve to content")
        results.append({"id": source["id"], "source_sha256": source["sha256"],
                        "unit_ids": [unit["id"] for unit in units],
                        "classification": dict(Counter(unit["kind"] for unit in units)),
                        "selected": source["selected"], "source_rights": source["rights"],
                        "review": source["review"], "verification": source["verification"],
                        "references_rechecked": references, "retained_topics": scope,
                        "known_gaps_or_conflicts": missing})
    if len(results) != len(COVERAGE):
        raise ValueError("The source inventory must include all twelve reviewed materials")
    return {"format": "me.ingestion_audit.v1", "snapshot_id": snapshot["snapshot_id"],
            "source_count": len(results), "sources": results,
            "references_rechecked": sum(row["references_rechecked"] for row in results),
            "scope": "private_human_review; no source rights inferred"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("source_root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = review(load_snapshot(args.snapshot), args.source_root)
    with args.output.open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({key: result[key] for key in ("snapshot_id", "source_count", "references_rechecked")}))


if __name__ == "__main__":
    main()
