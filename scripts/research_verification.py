"""Bounded, evidence-scoped checks shared by Scholar and Evolution."""
import csv
import hashlib
import json
import math
import re
from collections import defaultdict
from itertools import groupby, zip_longest
from pathlib import Path
from statistics import mean, variance


VERSION = "research-verification.v2"
MAX_CSV = 32 * 2**20
MAX_JSON = 512 * 1024
MAX_ROWS = 400_000
KINDS = {
    "aggregate": {"artifact", "pointer", "operation", "candidate", "expected"},
    "auc": {"artifact", "resource", "protocol", "aggregation", "expected"},
    "paired_auc": {"artifact", "resource", "protocol", "aggregation", "expected"},
    "blend": {"resource", "protocol", "aggregation", "weights", "baseline_weights", "expected"},
    "kaggle": {"artifact"},
    "kaggle_history": {"artifact", "submission_id"},
    "sandbox": {"artifact", "question"},
}
COMMON = {"id", "claim", "kind"}
RESULT_LABELS = {"auc": "ROC-AUC", "paired_auc": "配對 ROC-AUC 增量",
                 "aggregate": "附件彙總算術", "blend": "平台預測融合",
                 "kaggle": "新 Kaggle 官方評分", "kaggle_history": "既有 Kaggle 官方成績核驗", "sandbox": "局部自主運算"}


def digest_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(2**20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ranked_auc(rows):
    positives = sum(label for _, label in rows)
    negatives = len(rows) - positives
    if not positives or not negatives:
        raise ValueError("ROC-AUC 需要正、負樣本。")
    lower = wins = 0
    for _, tied in groupby(sorted(rows), key=lambda row: row[0]):
        labels = list(label for _, label in tied)
        positive = sum(labels)
        negative = len(labels) - positive
        wins += positive * (lower + negative / 2)
        lower += negative
    return wins / (positives * negatives)


def numeric(value):
    if type(value) not in {int, float} or abs(value) > 1e12 or not math.isfinite(value):
        raise ValueError("數值必須有限且在允許範圍內。")
    return float(value)


def scalar(row, key):
    return numeric(float(row[key]))


def probability(row, key):
    score = scalar(row, key)
    if not 0 <= score <= 1:
        raise ValueError("預測值必須介於 0 與 1。")
    return score


def checked_specs(paper):
    specs = paper.get("verification", [])
    if not isinstance(specs, list) or len(specs) > 24:
        raise ValueError("verification 最多 24 項。")
    claims = {row["id"] for row in paper["claims"]}
    artifacts = {row["id"] for row in paper["artifacts"]}
    ids = set()
    for spec in specs:
        if not isinstance(spec, dict) or not isinstance(spec.get("kind"), str):
            raise ValueError("每項核驗須指明種類、識別碼及主張。")
        kind = spec["kind"]
        missing = KINDS.get(kind, set()) - set(spec)
        optional = ({"candidate"} if kind == "aggregate" else
                    {"prediction_seed"} if kind in {"auc", "paired_auc"} else set())
        if kind not in KINDS or not COMMON <= spec.keys() or set(spec) - (COMMON | KINDS[kind] | optional) or missing - optional:
            raise ValueError("核驗種類或欄位與契約不符。")
        identity = spec["id"]
        if not isinstance(identity, str) or not re.fullmatch("[A-Za-z0-9_-]{1,40}", identity) or identity in ids:
            raise ValueError("核驗識別碼須唯一，限 40 個英數、底線或連字號。")
        ids.add(identity)
        if not isinstance(spec["claim"], str) or spec["claim"] not in claims:
            raise ValueError("核驗須連結稿件中的主張。")
        if "artifact" in spec and (not isinstance(spec["artifact"], str) or spec["artifact"] not in artifacts):
            raise ValueError("核驗使用的附件須在稿件內宣告。")
        for key in ("resource", "pointer", "candidate", "question"):
            if key in spec and (not isinstance(spec[key], str) or len(spec[key]) > 400):
                raise ValueError("核驗參照或問題的格式不符。")
        if "prediction_seed" in spec and type(spec["prediction_seed"]) is not int:
            raise ValueError("prediction_seed 須為整數，代表逐筆預測檔的模型 Seed。")
        if kind == "kaggle_history" and (not isinstance(spec["submission_id"], str) or
                not re.fullmatch("[0-9]{1,20}", spec["submission_id"])):
            raise ValueError("既有官方結果需要 Kaggle submission_id（數字字串）。")
        if "expected" in spec:
            numeric(spec["expected"])
        if kind == "aggregate" and spec["operation"] not in ("value", "mean", "sum", "difference"):
            raise ValueError("不支援的彙總方式。")
        if kind == "aggregate" and spec["operation"] == "difference" and "candidate" not in spec:
            raise ValueError("差值需要候選數值位置。")
        if "aggregation" in spec:
            if spec["aggregation"] not in ("pooled_oof", "mean_fold", "holdout"):
                raise ValueError("請指定 pooled_oof、mean_fold 或 holdout。")
            protocol = spec["protocol"]
            if (not isinstance(protocol, dict) or set(protocol) != {"dataset", "split", "seed"}
                or any(not isinstance(protocol[key], str) or not protocol[key] or len(protocol[key]) > 128
                       for key in ("dataset", "split"))
                or type(protocol["seed"]) is not int):
                raise ValueError("核驗須固定資料版本、切分與 Seed。")
        for key in ("weights", "baseline_weights"):
            if key in spec:
                weights = spec[key]
                if (not isinstance(weights, dict) or not 1 <= len(weights) <= 32
                    or any(not re.fullmatch("[A-Za-z0-9_-]{1,60}", col) for col in weights)
                    or any(numeric(weight) < 0 for weight in weights.values()) or sum(weights.values()) <= 0):
                    raise ValueError("融合權重須非負，且總和大於零。")
    return specs


def linked_artifacts(paper, claim):
    evidence = {row["id"]: row.get("artifacts", []) for row in paper.get("evidence", [])}
    return set(claim.get("artifacts", [])) | {
        artifact for ident in claim.get("evidence", []) for artifact in evidence.get(ident, [])
    }


def resource_registry(directory):
    path = directory / "verification-inputs.json"
    if not path.is_file():
        return {}
    return read_json(path)


def authorized(row, paper, revision):
    if not isinstance(row, dict) or row.get("enabled") is not True:
        return False
    if revision and revision in row.get("revisions", []):
        return True
    parents = [{key: item[key] for key in ("solution_id", "solution_revision")} for item in paper["solutions"]]
    return any(parent in row.get("solutions", []) for parent in parents)


def preflight(paper, missing, available, blobs=None, *, registry=None):
    from research_verification_services import checked_submission, checked_template

    specs = checked_specs(paper)
    registry = registry or {}
    artifacts = {row["id"]: row for row in paper["artifacts"]}
    claims = {row["id"]: row for row in paper["claims"]}
    planned = []
    csv_kinds = {"auc", "paired_auc", "kaggle", "kaggle_history"}
    limits = {**{kind: (".csv", MAX_CSV) for kind in csv_kinds},
              "aggregate": (".json", MAX_JSON), "sandbox": (".json", 64 * 1024)}
    for spec in specs:
        kind = spec["kind"]
        artifact = artifacts.get(spec.get("artifact"))
        pending = []
        if artifact:
            if artifact["id"] not in linked_artifacts(paper, claims[spec["claim"]]):
                pending.append("請在主張或其證據中引用這件附件。")
            if artifact["sha256"] in missing:
                pending.append("附件尚未上傳，請上傳此 SHA-256 的檔案。")
            suffix, limit = limits[kind]
            if not artifact["name"].lower().endswith(suffix) or artifact["bytes"] > limit:
                pending.append(f"此核驗需使用 {suffix} 且不超過 {limit // 1024} KiB。")
        resource = registry.get("resources", {}).get(spec.get("resource")) if spec.get("resource") in available else None
        if not pending and blobs is not None:
            try:
                path = blobs / artifact["sha256"] if artifact else None
                if kind == "aggregate":
                    aggregate(spec, path)
                elif kind == "sandbox":
                    sample = read_json(path, 64 * 1024)
                    if not isinstance(sample, list) or len(sample) > 512:
                        raise ValueError("局部核驗需要最多 512 筆 JSON 資料列。")
                elif kind in {"kaggle", "kaggle_history"}:
                    template = checked_template(registry.get("kaggle"))
                    checked_submission(template, path)
                    if template is None:
                        pending.append("CSV 結構已檢查。此環境缺官方樣板，E 尚不能確認 ID 覆蓋。")
                elif kind in {"auc", "paired_auc"} and resource is None:
                    checked_predictions(path, spec)
                elif resource is not None:
                    trusted_scores(spec, resource, path, {}, validate_only=True)
            except (ValueError, OverflowError) as exc:
                pending.append(str(exc) if not isinstance(exc, (json.JSONDecodeError, UnicodeError))
                               else "附件不是可讀的 UTF-8 資料，請重新匯出。")
            except (OSError, KeyError, IndexError, TypeError, csv.Error, RecursionError):
                pending.append("無法讀取附件、指定的 JSON 欄位或平台對照；請核對輸入格式。")
        if "resource" in spec and resource is None:
            pending.append("此授權無對應的可信切分。請改用驗證資源清單所列的協定，或交代目前證據限制。")
        notes = list(pending)
        if kind == "kaggle":
            notes.append("CSV 預檢不會送件。正式候選仍需由 E 確認資格及額度。")
        elif kind == "kaggle_history":
            notes.append("E 只讀取官方提交紀錄，須同時核對編號與此候選 SHA-256。")
        elif kind == "sandbox":
            notes.append("局部運算仍需 E 授權。")
        planned.append({"id": spec["id"], "claim": spec["claim"], "artifact": spec.get("artifact"),
                        "kind": kind, "status": "check_needed" if pending else "declared",
                        "ready_for_independent_check": not pending and kind in {*csv_kinds, "blend"},
                        "notes": notes})
    declared = {spec["claim"] for spec in specs if spec["kind"] in {"auc", "paired_auc", "blend"}}
    for claim in paper["claims"]:
        text = claim.get("statement", "")
        if (claim["id"] not in declared and (claim.get("metric") == "ROC-AUC" or
                re.search(r"(?i)\b(?:ROC[- ]?)?AUC\b", text))):
            planned.append({"claim": claim["id"], "status": "check_needed", "ready_for_independent_check": False,
                            "notes": ["如需獨立重算本機 AUC，請保存逐筆預測並使用 auc 或 paired_auc，"
                                      "綁定可信資料版本、切分與聚合方式。附件彙總可照常交付。"]})
    return {"version": VERSION, "advisory": True, "checks": planned,
            "ready_check_ids": [check["id"] for check in planned if check["ready_for_independent_check"]],
            "resources": sorted(available)}


def read_json(path, limit=MAX_JSON):
    if path.stat().st_size > limit:
        raise OverflowError("JSON 超過核驗容量。")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def csv_rows(path, required):
    if path.stat().st_size > MAX_CSV:
        raise OverflowError("CSV 超過 32 MiB 的核驗容量。")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        header = reader.fieldnames or []
        if len(set(header)) != len(header) or not set(required) <= set(header):
            raise ValueError("CSV 欄名缺少必要欄位或重複。必要欄位：" + "、".join(sorted(required)) + "。")
        for count, row in enumerate(reader, 1):
            if count > MAX_ROWS:
                raise OverflowError("CSV 超過 400,000 筆。")
            if None in row or None in row.values():
                raise ValueError(f"CSV 第 {reader.line_num} 行的欄位數不符，請檢查分隔符號與引號。")
            yield row


def checked_predictions(path, spec):
    score_columns = ("score",) if spec["kind"] == "auc" else ("candidate", "baseline")
    seed = str(spec.get("prediction_seed", spec["protocol"]["seed"]))
    incoming = {}
    invalid = defaultdict(int)
    for row in csv_rows(path, {"id", "fold", "seed", *score_columns}):
        ident, fold = row["id"], row["fold"]
        if not ident or ident != ident.strip() or ident in incoming:
            invalid["空白、有前後空格或重複的 id"] += 1
        if not fold or fold != fold.strip():
            invalid["空白或有前後空格的 fold"] += 1
        if row["seed"] != seed:
            invalid[f"seed 與配方指定的 {seed} 不符"] += 1
        try:
            scores = tuple(probability(row, column) for column in score_columns)
        except (TypeError, ValueError):
            invalid["預測欄不是 0 到 1 的有限數值"] += 1
            scores = ()
        incoming[ident] = (fold, scores)
    if invalid:
        raise ValueError("預測 CSV：" + "；".join(f"{name}（{count} 筆）" for name, count in invalid.items()) + "。")
    if not incoming:
        raise ValueError("預測 CSV 沒有資料列。")
    return incoming


def pointed(document, pointer):
    if not pointer:
        return document
    if not pointer.startswith("/") or len(pointer.split("/")) > 12:
        raise ValueError("請使用 JSON Pointer 指定欄位。")
    for token in pointer[1:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        if isinstance(document, list):
            if not re.fullmatch("0|[1-9][0-9]*", token):
                raise ValueError("陣列位置不合法。")
            document = document[int(token)]
        else:
            document = document[token]
    return document


def aggregate(spec, path, receipt=None):
    document = read_json(path)
    value = pointed(document, spec["pointer"])
    operation = spec["operation"]
    if operation == "difference":
        baseline, candidate = numeric(value), numeric(pointed(document, spec["candidate"]))
        if receipt is not None:
            receipt.update({"baseline": baseline, "candidate": candidate})
        return candidate - baseline
    if operation == "value":
        return numeric(value)
    if not isinstance(value, list) or not value or len(value) > 20_000:
        raise ValueError("彙總需要 1～20,000 筆數值。")
    values = list(map(numeric, value))
    return mean(values) if operation == "mean" else sum(values)


def auc_placements(values, labels):
    positives = sum(labels)
    negatives = len(labels) - positives
    if not positives or not negatives:
        raise ValueError("ROC-AUC 需要正、負樣本。")
    placements = [0.0] * len(values)
    lower_negatives = lower_positives = 0
    indexes = sorted(range(len(values)), key=values.__getitem__)
    for _, group in groupby(indexes, key=values.__getitem__):
        tied = list(group)
        present_pos = sum(labels[index] for index in tied)
        present_neg = len(tied) - present_pos
        for index in tied:
            placements[index] = ((lower_negatives + present_neg / 2) / negatives if labels[index] else
                                 (positives - lower_positives - present_pos / 2) / positives)
        lower_negatives += present_neg
        lower_positives += present_pos
    return placements


def paired_interval(base, candidate, labels, difference):
    if min(sum(labels), len(labels) - sum(labels)) < 2:
        return {"method": "DeLong", "status": "insufficient", "reason": "每類至少需兩筆。"}
    before, after = auc_placements(base, labels), auc_placements(candidate, labels)
    groups = [[b-a for b, a, label in zip(after, before, labels) if label == group] for group in (0, 1)]
    se = math.sqrt(sum(variance(group) / len(group) for group in groups))
    return {"method": "paired DeLong", "level": 0.95,
            "lower": difference - 1.95996398454 * se, "upper": difference + 1.95996398454 * se,
            "p_value": math.erfc(abs(difference) / (se * math.sqrt(2))) if se > 0 else None,
            "scope": "固定預測樣本上的常態近似。OOF 不含重訓或另次取樣的不確定性。"
                     if se > 0 else "固定預測樣本的估計變異為零，不提供檢定 p 值。"}


def trusted_scores(spec, resource, path, receipt, *, validate_only=False):
    trusted = Path(resource["path"])
    protocol = spec["protocol"]
    aggregation = spec["aggregation"]
    if protocol != resource["protocol"] or aggregation not in resource["aggregations"]:
        raise ValueError("平台資料版本、切分、Seed 或聚合方式與指定值不符。")
    if trusted.stat().st_size > MAX_CSV:
        raise OverflowError("平台資料超過核驗容量。")
    if digest_file(trusted) != resource["sha256"]:
        raise ValueError("平台對照雜湊不符。")
    kind = spec["kind"]
    identity = resource.get("identity", "ID")
    columns = {"label", "fold", identity}
    if kind == "blend":
        parameters = spec["weights"], spec["baseline_weights"]
        allowed = set(resource.get("score_columns", []))
        if any(not set(weights) <= allowed for weights in parameters):
            raise ValueError("融合只能使用平台明確授權的預測欄。")
        columns.update(col for weights in parameters for col in weights)
        incoming = None
    else:
        incoming = checked_predictions(path, spec)
    folds = defaultdict(list)
    seen = set()
    for row in csv_rows(trusted, columns):
        ident, fold, label = row[identity], row["fold"], int(row["label"])
        if not ident or ident in seen or not fold or label not in (0, 1):
            raise ValueError("平台對照樣本、Fold 或標籤不合法。")
        seen.add(ident)
        if kind == "blend":
            scores = tuple(sum(probability(row, col) * weight for col, weight in weights.items()) /
                           sum(weights.values()) for weights in parameters)
        else:
            prediction = incoming.pop(ident, None)
            if not prediction or prediction[0] != fold:
                raise ValueError("預測的 ID 覆蓋或 Fold 與可信切分不符，請匯出同一批樣本及原 Fold。")
            scores = prediction[1]
        folds[fold].append((*scores, label))
    if incoming or not seen or ("rows" in resource and len(seen) != resource["rows"]):
        raise ValueError("預測未與平台樣本一對一對齊。")
    if aggregation == "holdout" and len(folds) != 1:
        raise ValueError("Holdout 需要單一獨立切分。")
    groups = list(folds.values()) if aggregation == "mean_fold" else [
        [row for group in folds.values() for row in group]
    ]
    if validate_only:
        if any(len({row[-1] for row in group}) != 2 for group in groups):
            raise ValueError("指定的 AUC 聚合需在每個評估群組同時包含正負樣本。")
        return len(seen)
    actual = mean(ranked_auc([(row[0], row[-1]) for row in group]) for group in groups)
    receipt.update({"protocol": protocol, "aggregation": aggregation, "rows": len(seen), "folds": len(folds),
                    "trusted_sha256": resource["sha256"], "resource": spec["resource"],
                    "prediction_seed": spec.get("prediction_seed", protocol["seed"])})
    if kind != "auc":
        baseline = mean(ranked_auc([(row[1], row[-1]) for row in group]) for group in groups)
        receipt.update({"baseline": baseline, "candidate": actual})
        if aggregation == "mean_fold":
            receipt["interval"] = {"status": "not_assessed", "reason": "逐折平均保留分數。未將 pooled DeLong 混用到逐折平均。"}
        else:
            candidate, base, labels = zip(*groups[0])
            receipt["interval"] = paired_interval(base, candidate, labels, actual - baseline)
        return actual - baseline
    return actual


def legacy_aggregates(paper, artifacts, verified, blocked, blobs):
    """Discover arithmetic identities in existing structured reports, scoped to the cited attachment."""
    templates = (
        ("baseline_auc", "candidate_auc", "delta_auc"), ("old_auc", "selected_auc", "delta"),
        ("baseline", "candidate", "delta"), ("baseline_auc", "candidate_auc", "delta")
    )

    def walk(document, pointer="", depth=0):
        if depth >= 7:
            return
        if isinstance(document, list):
            for index, entry in enumerate(document[:100]):
                yield from walk(entry, f"{pointer}/{index}", depth+1)
        elif isinstance(document, dict):
            for first, second, change in templates:
                if all(type(document.get(field)) in {int, float} for field in (first, second, change)):
                    yield (pointer or "/", document[first], document[second], document[change])
                    break
            if isinstance(document.get("point_estimates"), dict) and isinstance(document.get("comparisons"), dict):
                estimates = document["point_estimates"]
                for name, comparison in list(document["comparisons"].items())[:20]:
                    if isinstance(comparison, dict):
                        base = estimates.get(str(comparison.get("baseline")))
                        candidate = estimates.get(str(comparison.get("candidate")))
                        change = comparison.get("delta")
                        if all(type(value) in {int, float} for value in (base, candidate, change)):
                            yield f"{pointer}/comparisons/{name}", base, candidate, change
            for key, entry in list(document.items())[:100]:
                yield from walk(entry, f"{pointer}/{key}", depth+1)

    claims_by_artifact = defaultdict(list)
    for claim in paper["claims"]:
        if claim["id"] not in blocked:
            for ident in linked_artifacts(paper, claim):
                claims_by_artifact[ident].append(claim["id"])
    for ident, claims in claims_by_artifact.items():
        artifact = artifacts.get(ident)
        if ident not in verified or not artifact["name"].lower().endswith(".json"):
            continue
        try:
            document = read_json(blobs / artifact["sha256"])
            if isinstance(document, dict) and ("official_receipt" in document or "local_candidate" in document):
                if document.get("official_receipt") is None and document.get("local_candidate") is None:
                    yield {"id": "official:" + ident, "kind": "kaggle", "title": "Kaggle 官方評分",
                           "claims": claims, "artifact": ident, "status": "not_applicable",
                           "reason": "作者未指定正式提交候選。", "scope": "作者交付的候選紀錄"}
            if isinstance(document, dict):
                trials = document.get("fixed_development", {}).get("development", {}) if isinstance(document.get("fixed_development"), dict) else {}
                for name, trial in list(trials.items())[:12] if isinstance(trials, dict) else ():
                    if not isinstance(trial, dict) or not isinstance(trial.get("fold_auc"), list):
                        continue
                    values = trial["fold_auc"]
                    if not 2 <= len(values) <= 50 or type(trial.get("mean_auc")) not in (int, float):
                        continue
                    actual = mean(map(numeric, values))
                    yield {"id": f"fold-mean:{ident}:{name}"[:110], "kind": "aggregate", "claims": claims,
                           "title": "逐折平均重算", "artifact": ident, "sha256": artifact["sha256"],
                           "scope": "作者交付的各 Fold 分數", "aggregation": "mean_fold",
                           "limitations": "未取得逐筆預測以重算各 Fold 分數。", "actual": actual,
                           "claimed": trial["mean_auc"], "folds": len(values),
                           "pointer": f"/fixed_development/development/{name}"[:240],
                           "status": "partial" if abs(actual - trial["mean_auc"]) <= 1e-6 else "inconsistent"}
            for index, (pointer, base, candidate, delta) in enumerate(walk(document)):
                if index >= 18:
                    break
                actual = numeric(candidate) - numeric(base)
                yield {"id": f"aggregate:{ident}:{index + 1}", "kind": "aggregate", "claims": claims,
                       "title": "附件內的差值重算", "artifact": ident, "sha256": artifact["sha256"],
                       "pointer": pointer[:240], "scope": "作者交付的彙總數字",
                       "limitations": "核對附件內部的差值，未驗證各主張或原始 AUC。",
                       "baseline": base, "candidate": candidate, "actual": actual, "claimed": delta,
                       "status": "partial" if abs(actual - delta) <= 1e-6 else "inconsistent"}
        except (OSError, ValueError, TypeError, OverflowError, RecursionError):
            continue


def run(paper, blobs, verified, registry, revision, attempt, ext, *, prior=None, selected=None):
    specs = checked_specs(paper)
    artifacts = {item["id"]: item for item in paper["artifacts"]}
    claims = {row["id"]: row for row in paper["claims"]}
    checks = []
    for spec in sorted(specs, key=lambda item: item["kind"] == "sandbox"):
        kind, claim = spec["kind"], spec["claim"]
        receipt = {"id": "recipe:" + spec["id"], "kind": kind, "title": RESULT_LABELS[kind],
                   "claim": claim, "status": "insufficient", "version": VERSION}
        previous = (prior or {}).get(receipt["id"])
        if selected is not None and receipt["id"] not in selected:
            if previous:
                checks.append(previous)
            continue
        checks.append(receipt)
        artifact = artifacts.get(spec.get("artifact"))
        path = None
        try:
            if artifact:
                ident = artifact["id"]
                receipt.update({"artifact": ident, "sha256": artifact["sha256"]})
                if ident not in verified or ident not in linked_artifacts(paper, claims[claim]):
                    raise ValueError("需要完整且由主張引用的附件。")
                suffix = ".json" if kind in {"aggregate", "sandbox"} else ".csv"
                if not artifact["name"].lower().endswith(suffix):
                    raise ValueError("附件副檔名與核驗種類不符。")
                path = blobs / artifact["sha256"]
            if kind == "kaggle_history":
                if prior is not None and previous and previous["status"] == "confirmed":
                    receipt.update(previous)
                    continue
                receipt.update(ext.kaggle_history(registry.get("kaggle"), path, artifact["sha256"], spec["submission_id"]))
                continue
            if kind == "kaggle":
                if prior is None:
                    receipt.update(ext.kaggle(registry.get("kaggle"), paper, revision, artifact, path, claim))
                else:
                    from research_verification_services import kaggle_updates
                    latest = kaggle_updates(registry.get("kaggle"), [receipt]).get(receipt["id"])
                    if latest and latest["outcome"] == "scored":
                        receipt.update({"official":latest, "status":"confirmed",
                                        "reason":"沿用同一候選 SHA-256 的最新官方回執。"})
                    elif previous:
                        receipt.update(previous)
                    else:
                        receipt.update(status="not_assessed", reason="新官方評分需由人類啟動官方評分操作。")
                continue
            if kind == "sandbox":
                if prior is not None and selected is None and previous and previous["status"] in {"confirmed", "partial", "inconsistent"}:
                    receipt.update(previous)
                    continue
                if any(row.get("claim") == claim and row["status"] in {"confirmed", "inconsistent"}
                       for row in checks if row["kind"] in {"auc", "paired_auc", "blend"}):
                    receipt.update({"status": "not_applicable", "reason": "固定程式已處理同一主張的數值核驗。"})
                else:
                    receipt.update(ext.sandbox(registry.get("sandbox"), paper, revision, spec, path, attempt))
                continue
            expected = spec["expected"]
            receipt["claimed"] = expected
            if kind == "aggregate":
                receipt.update({"scope": "作者附件內部算術", "pointer": spec["pointer"],
                                "limitations": "彙總算術一致只能核對所列數值。"})
                actual = aggregate(spec, path, receipt)
            else:
                resource = registry.get("resources", {}).get(spec["resource"])
                if not authorized(resource, paper, revision):
                    raise ValueError("沒有可供此研究使用的平台對照。")
                receipt["scope"] = "平台可信標籤、作者或平台預測"
                receipt["limitations"] = "驗證既存預測及指定評估協定。未重訓模型或證明方法有效。"
                actual = trusted_scores(spec, resource, path, receipt)
            receipt.update({"actual": actual, "status": (
                ("partial" if kind == "aggregate" else "confirmed") if abs(actual - expected) <= 1e-6 else "inconsistent"
            )})
        except OverflowError as exc:
            receipt.update({"status": "resource_limited", "reason": str(exc)})
        except ValueError as exc:
            receipt["reason"] = str(exc)
        except (OSError, KeyError, IndexError, UnicodeError, csv.Error, TypeError, RecursionError):
            receipt["reason"] = "需要可讀、可對齊且符合指定格式的獲准證據。"
    checks.extend(legacy_aggregates(paper, artifacts, verified, {s["claim"] for s in specs}, blobs))
    return checks
