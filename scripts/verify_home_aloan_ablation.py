"""Operator verification of one disclosed OOF ablation protocol, without author code."""
import csv
import json
from pathlib import Path


BRANCHES = ("term_behavior", "behavior", "goss", "xgboost")
PLANS = {"四支等權平均": BRANCHES, **{f"移除 {drop}":tuple(k for k in BRANCHES if k != drop) for drop in BRANCHES}}


def verify(paper, blobs, root, *, digest_file, ranked_auc):
    root = Path(root)
    source = root / "paired-development.csv"
    receipt = json.loads((root / "paired-development.json").read_bytes())
    if receipt["version"] != "home-aloan-paired-development-v1" or digest_file(source) != receipt["data_sha256"]:
        raise ValueError("Trusted development inputs changed.")
    reports = []
    supplied_input = False
    for artifact in paper["artifacts"]:
        if artifact["bytes"] > 64 * 1024 or not artifact["name"].endswith(".json"):
            continue
        try:
            document = json.loads((blobs / artifact["sha256"]).read_bytes())
        except (UnicodeError, ValueError):
            continue
        if not isinstance(document, dict):
            continue
        if artifact["kind"] == "data" and document == receipt:
            supplied_input = True
        if artifact["kind"] == "experiment" and document.get("development_sha256") == receipt["data_sha256"]:
            results = document.get("report")
            if isinstance(results, dict) and isinstance(results.get("tables"), dict):
                tables = results["tables"]
                if {"fold_auc", "overall_auc"} <= tables.keys():
                    reports.append((artifact["id"], tables))
    if not supplied_input or len(reports) != 1:
        return []
    artifact, tables = reports[0]
    detail = {"id":"replay:paired-oof-ablation","scope":"246,008 trusted development OOF rows, 5 overall and 25 fold AUC values",
              "data_sha256":receipt["data_sha256"],"artifact":artifact,
              "limitations":"No model retraining, Holdout use or official test scoring."}
    try:
        overall = {item["plan"]:item["auc"] for item in tables["overall_auc"]}
        by_fold = {(str(item["fold"]), item["plan"]):(item["rows"], item["auc"]) for item in tables["fold_auc"]}
        if overall.keys() != PLANS.keys() or len(by_fold) != 25:
            return []
        fold_inputs = {str(fold): [] for fold in range(5)}
        with source.open("r", encoding="ascii", newline="") as stream:
            for row in csv.DictReader(stream):
                fold_inputs[row["fold"]].append((int(row["label"]), [float(row[name]) for name in BRANCHES]))
        if sum(map(len, fold_inputs.values())) != receipt["rows"]:
            raise ValueError("Trusted development row count changed.")
        actual = {}
        deltas = []
        for name, keys in PLANS.items():
            positions = [BRANCHES.index(key) for key in keys]
            combined = []
            for fold, inputs in fold_inputs.items():
                prepared = [(sum(scores[pos] for pos in positions) / len(positions), label) for label, scores in inputs]
                combined.extend(prepared)
                rows, claimed = by_fold[(fold, name)]
                if rows != len(prepared):
                    raise ValueError("Reported fold size differs.")
                deltas.append(abs(ranked_auc(prepared) - claimed))
            auc = ranked_auc(combined)
            actual[name] = auc
            deltas.append(abs(auc - overall[name]))
        result = "confirmed" if max(deltas) <= 1e-9 else "inconsistent"
        return [{**detail,"status":result,"actual":actual,"max_absolute_auc_difference":max(deltas)}]
    except (KeyError, TypeError, ValueError) as exc:
        return [{**detail, "status":"insufficient", "reason":str(exc)}]
