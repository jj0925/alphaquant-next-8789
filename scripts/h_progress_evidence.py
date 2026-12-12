"""Read-only adapters for H. Scores retain their protocol and source."""
import json
from math import isfinite
from pathlib import Path
import re

from research_verification import digest_file, read_json

SHA = re.compile(r"[a-f0-9]{64}")
LOCAL = ("development", "holdout")
NAMES = {
    "base": "七表基準", "base_seed": "換種子", "term": "期數與利率", "both": "可觀測應繳",
    "goss": "GOSS", "goss256": "選欄 GOSS", "trajectory": "貸款軌跡",
    "cat256": "CatBoost", "tabm": "TabM", "peer_cf": "交叉擬合近鄰", "xgb": "XGBoost histogram",
}


def number(value):
    return type(value) in (int, float) and isfinite(value)


def auc(value):
    return number(value) and 0 <= value <= 1


def valid_sha(value):
    return isinstance(value, str) and SHA.fullmatch(value) is not None


def doc_rows(paper, blobs):
    for asset in paper.get("artifacts", []):
        if asset["kind"] not in {"experiment", "analysis", "data", "predictions"}:
            continue
        if not asset["name"].lower().endswith(".json") or not 0 < asset["bytes"] <= 512 * 1024:
            continue
        path = blobs / asset["sha256"]
        try:
            if path.stat().st_size != asset["bytes"] or digest_file(path) != asset["sha256"]:
                continue
            data = read_json(path)
        except (OSError, ValueError, OverflowError, RecursionError):
            continue
        if isinstance(data, dict):
            yield asset, data


def model_rows(names, weights):
    if not isinstance(names, list) or not isinstance(weights, list) or not 0 < len(names) == len(weights) <= 40:
        return []
    if any(not isinstance(name, str) or not 0 < len(name) <= 80 for name in names):
        return []
    if len(set(names)) != len(names) or any(not number(w) or w < 0 for w in weights):
        return []
    total = sum(weights)
    if not total or not isfinite(total):
        return []
    return [{"id": name, "label": NAMES.get(name, name), "weight": weight / total} for name, weight in zip(names, weights)]


def comparison(kind, base, candidate, pointer, source, *, interval=None, reused=False):
    if not (auc(base) and auc(candidate)):
        return None
    return {"kind": kind, "baseline": base, "candidate": candidate, "delta": candidate - base,
            "source": {**source, "pointer": pointer}, "reused": reused,
            "ci": interval if isinstance(interval, list) and len(interval) == 2 and
            all(number(v) for v in interval) and interval[0] <= interval[1] else None}


def artifact_metrics(data, source):
    """Recognize legacy exchange formats by fields, without manuscript IDs."""
    artifact = {"comparisons": [], "models": [], "candidates": [], "official": None, "source": source}
    kaggle = data.get("kaggle")
    if isinstance(kaggle, dict) and valid_sha(kaggle.get("candidate_sha256")):
        artifact["official"] = {"sha": kaggle["candidate_sha256"], "id": str(kaggle.get("submission_ref", "")),
                                "source": {**source, "pointer": "/kaggle"}}
    stops = ("official_receipt" in data and "local_candidate" in data and
             data["official_receipt"] is None and data["local_candidate"] is None)
    if stops:
        artifact["stopped"] = True
    frozen = data.get("frozen_recipe")
    selected = data.get("selected")
    development = data.get("fixed_development")
    holdout = data.get("holdout", {})
    if isinstance(frozen, dict):
        selection = frozen["selection"]
        candidate = frozen["candidate"]
        artifact.update({"name": "九分支等權融合" if len(candidate["models"]) == 9 and len(set(candidate["weights"])) == 1 else selection,
                         "models": model_rows(candidate["models"], candidate["weights"]),
                         "recipe": holdout.get("recipe_sha256"), "split": frozen.get("split_sha256"),
                         "criterion": frozen.get("criterion"), "recipe_pointer": "/frozen_recipe/candidate"})
        for label, entry in data.get("development_diagnostics", {}).get("leave_one_branch_out", {}).items():
            if label == "tabm" and isinstance(entry, dict):
                artifact["diagnostic"] = {"label": "移除 TabM 的開發集對照", "values": {
                    k: v for k, v in entry.items() if number(v) and ("auc" in k or "delta" in k)},
                    "pointer": "/development_diagnostics/leave_one_branch_out/tabm"}
        trial = data.get("trials", {}).get("tabm", {})
        base = frozen["development"]["base"]
        method = data["split"]
        artifact["assessment_scope"] = {"dataset": method.get("development_sha256"),
                                        "holdout": method.get("holdout_ids_sha256"), "seed":method.get("seed")}
        artifact["comparisons"] = [
            comparison("development", base["mean_fold_auc"], candidate["mean_fold_auc"], "/frozen_recipe", source),
            comparison("holdout", holdout["baseline_auc"], holdout["candidate_auc"], "/holdout", source,
                       interval=holdout.get("stratified_paired_bootstrap_ci95"))]
        if auc(trial.get("mean_auc")):
            artifact["tabm_auc"] = trial["mean_auc"]
    elif isinstance(selected, dict) and isinstance(selected.get("result"), dict):
        result = selected["result"]
        weights = [row["global"] for row in result.get("models", [])]
        names = selected["old"] + selected["new"]
        models = model_rows(names, weights[0]) if weights and all(w == weights[0] for w in weights) else []
        parent = selected.get("parent_recipe_sha256")
        selected_recipe = selected.get("recipes", {})
        baseline = selected_recipe.get("old-equal-prob", {}).get("mean_auc")
        if not auc(baseline):
            # Compatibility with named old-recipe entries only. Never match by score alone.
            old = [v for k,v in selected_recipe.items() if isinstance(v, dict) and
                   k in {"old-equal", "old-equal-prob", "old", "prior-fixed", "strong-baseline"}]
            if len(old) == 1:
                baseline = old[0].get("mean_auc")
        artifact.update({"models": models, "recipe": holdout.get("selection_sha256"), "name":
                         "九分支加入 XGBoost" if len(selected["old"]) == 9 and
                         any(m["id"] == "xgb" and m["weight"] > 0 for m in models) else selected.get("selection"),
                         "parent": parent, "parent_split": data.get("inputs", {}).get("parent", {}).get("runs/main/split.json"),
                         "criterion": selected.get("criterion"), "recipe_pointer": "/selected/result/models",
                         "old_count": len(selected["old"]), "development_score": result.get("mean_auc")})
        artifact["comparisons"] = [
            comparison("development", baseline, result.get("mean_auc"), "/selected/result", source),
            comparison("holdout", holdout["old_auc"], holdout["selected_auc"], "/holdout", source,
                       interval=holdout.get("paired_ci95"), reused=holdout.get("prior_cohort_reused") is True)]
    elif isinstance(development, dict) and isinstance(data.get("frozen_holdout"), dict):
        holdout = data["frozen_holdout"]
        current = holdout["comparisons"]["best_vs_strong"]
        estimates = holdout["point_estimates"]
        candidate = development["selected_on_development"]
        table = development["development"]
        artifact.update({"name": "逾期殘差配對", "recipe": holdout.get("selection_sha256"),
                         "parent": data.get("locked_inputs", {}).get("prior", {}).get("runs/selection.json"),
                         "parent_split": data.get("locked_inputs", {}).get("parent", {}).get("runs/main/split.json"),
                         "recipe_pointer": "/fixed_development/recipes", "stopped": stops,
                         "criterion": "開發五折選擇候選",
                         "comparisons": [comparison("development", table["strong_baseline"]["mean_auc"],
                                                    table[candidate]["mean_auc"], "/fixed_development/development", source),
                         comparison("holdout", estimates[current["baseline"]], estimates[current["candidate"]],
                                    "/frozen_holdout/comparisons/best_vs_strong", source,
                                    interval=current.get("paired_ci95"), reused=holdout.get("previously_used") is True)]})
    artifact["comparisons"] = [item for item in artifact["comparisons"] if item]
    return artifact


def time_window_contrasts(data, source):
    """Resolve the tagged two-baseline ablation aggregate when both cells are present."""
    rows = data.get("rows")
    contrasts = data.get("absorption")
    if not isinstance(rows, list) or not isinstance(contrasts, list):
        return []
    groups = {}
    for index, row in enumerate(rows[:80]):
        if not isinstance(row, dict):
            continue
        variant, arm = row.get("add"), row.get("base")
        if not (isinstance(variant,str) and re.fullmatch(r"[WD][0-9]{1,3}",variant)
                and arm in ("B", "Bminus") and number(row.get("mean_delta"))):
            continue
        slot = groups.setdefault(variant, {})
        if arm in slot:
            return []
        slot[arm] = (index, row["mean_delta"])
    return [{"variant":variant, "values":[arms["B"][1], arms["Bminus"][1]],
             "source":{**source, "pointer": "/rows/" + str(arms["B"][0]) + ", /rows/" + str(arms["Bminus"][0])}}
            for variant,arms in groups.items() if len(arms)==2]


def typed_comparisons(checks, href):
    """A trusted evaluation can establish a new comparable lane without a legacy adapter."""
    for receipt in checks:
        if receipt.get("kind") not in ("auc", "paired_auc", "blend") or receipt.get("status") != "confirmed":
            continue
        protocol = receipt.get("protocol")
        aggregation = receipt.get("aggregation")
        fingerprint = receipt.get("trusted_sha256")
        if not isinstance(protocol, dict) or set(protocol) != {"dataset", "split", "seed"} or not valid_sha(fingerprint):
            continue
        if aggregation not in {"mean_fold", "pooled_oof", "holdout"}:
            continue
        scope = json.dumps([protocol, aggregation, fingerprint], sort_keys=True)
        source = {"href": href, "label": receipt.get("title", "核驗收據"), "receipt": receipt["id"], "origin": "platform"}
        ci = receipt.get("interval") or {}
        row = comparison("verified", receipt.get("baseline"), receipt.get("candidate"), None, source,
                         interval=[ci.get("lower"), ci.get("upper")])
        if row:
            yield scope, aggregation, row
        elif receipt.get("kind") == "auc" and auc(receipt.get("actual")):
            yield scope, aggregation, {"kind":"verified", "baseline":None, "candidate":receipt["actual"],
                                      "source":source, "ci":None, "delta":None, "reused":False}
