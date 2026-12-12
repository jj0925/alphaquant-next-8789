"""Compile bounded experiment specifications; callers never supply SQL or Python source."""
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import lightgbm as lgb
import numpy as np

from build_home_credit import reader
from prepare_r2 import DB, sha
from r2_query import wire
from scholar_development_baseline import BASELINE_FEATURES, TRAINING, assigned_rows, auc, load_split

APPLICATION = BASELINE_FEATURES + (
    "DAYS_REGISTRATION", "REGION_POPULATION_RELATIVE", "AMT_REQ_CREDIT_BUREAU_YEAR",
    "CNT_CHILDREN", "OWN_CAR_AGE", "DAYS_ID_PUBLISH", "CNT_FAM_MEMBERS",
)
HISTORICAL = {
    "bureau_count": ("bureau_history", "COUNT(*)"),
    "bureau_mean_age": ("bureau_history", 'AVG(-TRY_CAST("DAYS_CREDIT" AS DOUBLE))'),
    "bureau_overdue_count": ("bureau_history", 'SUM(CASE WHEN TRY_CAST("CREDIT_DAY_OVERDUE" AS DOUBLE)>0 THEN 1 ELSE 0 END)'),
    "bureau_debt_mean": ("bureau_history", 'AVG(TRY_CAST("AMT_CREDIT_SUM_DEBT" AS DOUBLE))'),
    "previous_count": ("previous_history", "COUNT(*)"),
    "previous_credit_mean": ("previous_history", 'AVG(TRY_CAST("AMT_CREDIT" AS DOUBLE))'),
    "previous_accept_rate": ("previous_history", 'AVG(CASE WHEN "NAME_CONTRACT_STATUS"=\'Approved\' THEN 1.0 ELSE 0.0 END)'),
}
HISTORY_BOUNDARY = {
    "bureau_history": ('"bureau"', '"DAYS_CREDIT"'),
    "previous_history": ('"previous_application"', '"DAYS_DECISION"'),
}
EXECUTION_SECONDS = 90
ENGINE = Path(__file__).resolve()


def feature_catalog():
    return {"application": list(APPLICATION), "historical": list(HISTORICAL),
            "history_cutoff": "nonpositive day-offset DAYS_CREDIT/DAYS_DECISION, null excluded",
            "ratio": {"op": "ratio", "numerator": "application field", "denominator": "application field"},
            "absent_history": "null; use count only where a recorded history aggregate exists",
            "algorithms": ["gradient_boosting", "random_forest"],
            "features_maximum": 24, "limits": {"rounds": [20, 180], "leaves": [8, 63]}}


def numeric(field):
    if not isinstance(field, str) or field not in APPLICATION:
        raise ValueError("choose an application field from the published catalog")
    return f'TRY_CAST(a."{field}" AS DOUBLE)'


def compile_experiment(spec):
    if not isinstance(spec, dict) or set(spec) != {"algorithm", "features", "rounds", "leaves"}:
        raise ValueError("supply algorithm, features, rounds and leaves only")
    algorithm, features, rounds, leaves = (spec[k] for k in ("algorithm", "features", "rounds", "leaves"))
    if algorithm not in ("gradient_boosting", "random_forest"):
        raise ValueError("unknown algorithm")
    if type(rounds) is not int or not 20 <= rounds <= 180 or type(leaves) is not int or not 8 <= leaves <= 63:
        raise ValueError("rounds must be 20–180 and leaves 8–63")
    if not isinstance(features, list) or not 1 <= len(features) <= 24:
        raise ValueError("choose 1–24 features")
    expressions, names, history = [], [], {}
    for feature in features:
        if isinstance(feature, dict) and feature.keys() == {"op", "numerator", "denominator"} and feature["op"] == "ratio":
            top, bottom = feature["numerator"], feature["denominator"]
            expression = f"{numeric(top)}/NULLIF({numeric(bottom)},0)"
            name = f"{top}_over_{bottom}"
        elif isinstance(feature, str) and feature in HISTORICAL:
            name = feature
            alias, aggregate = HISTORICAL[feature]
            history.setdefault(alias, []).append(f'{aggregate} AS "{name}"')
            expression = f'{alias}."{name}"'
        else:
            name, expression = feature, numeric(feature)
        if name in names:
            raise ValueError("duplicate feature")
        names.append(name)
        expressions.append(f'{expression} AS "{name}"')
    joins = []
    pieces = []
    for alias, fields in history.items():
        table, cutoff = HISTORY_BOUNDARY[alias]
        pieces.append(f'{alias} AS (SELECT "SK_ID_CURR", {", ".join(fields)} FROM {table} '
                      f'WHERE TRY_CAST({cutoff} AS DOUBLE) <= 0 GROUP BY "SK_ID_CURR")')
        joins.append(f'LEFT JOIN {alias} USING ("SK_ID_CURR")')
    prefix = "WITH " + ", ".join(pieces) + " " if pieces else ""
    sql = prefix + ('SELECT a."SK_ID_CURR", a."TARGET", ' + ", ".join(expressions) +
                    ' FROM "application_train" a ' + " ".join(joins) + ' ORDER BY a."SK_ID_CURR"')
    params = TRAINING | {"num_leaves": leaves}
    if algorithm == "random_forest":
        params |= {"boosting_type":"rf", "bagging_fraction":0.8, "bagging_freq":1, "feature_fraction":0.8}
    return sql, names, params


def execute_worker(folder):
    spec = json.loads((folder / "spec.json").read_bytes())
    sql, names, params = compile_experiment(spec)
    protocol, members = load_split()
    started = perf_counter()
    with reader(DB) as conn:
        conn.execute("SET threads = 2")
        conn.execute("SET memory_limit = '1024MB'")
        data = conn.execute(sql).fetchnumpy()
    train, dev = assigned_rows(data["SK_ID_CURR"], members)
    labels = data["TARGET"]
    features = np.column_stack([np.ma.asarray(data[name], dtype=float).filled(np.nan) for name in names])
    if not np.isfinite(features[train]).any(axis=0).all():
        raise ValueError("an entire training feature is missing")
    model = lgb.train(params, lgb.Dataset(features[train], label=labels[train], feature_name=names),
                      num_boost_round=spec["rounds"])
    predictions = model.predict(features[dev], num_threads=2)
    score = auc(predictions, labels[dev])
    private_path = folder / "development-predictions.npy"
    np.save(private_path, predictions, allow_pickle=False)
    (folder / "program.sql").write_text(sql + "\n", encoding="utf-8")
    model.save_model(str(folder / "model.lightgbm.txt"))
    (folder / "platform-executor.py").write_bytes(ENGINE.read_bytes())
    outputs = ("spec.json", "program.sql", "model.lightgbm.txt", "platform-executor.py")
    return {"status": "completed", "protocol": protocol, "spec": spec, "feature_names": names,
            "params": params, "lightgbm_version": lgb.__version__, "auc": score,
            "seconds": round(perf_counter() - started, 3),
            "private_verification": {"sha256": sha(private_path), "rows": len(predictions)},
            "artifacts": {name: {"sha256": sha(folder/name), "size": (folder/name).stat().st_size} for name in outputs}}


def run_experiment(folder, spec):
    compile_experiment(spec)
    folder = folder.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "spec.json").write_text(wire(spec) + "\n", encoding="utf-8")
    try:
        child = subprocess.run([sys.executable, "-B", str(ENGINE), str(folder)], cwd=folder,
                               timeout=EXECUTION_SECONDS, capture_output=True)
    except subprocess.TimeoutExpired:
        result = {"status": "failed", "reason": "timeout", "spec": spec, "seconds": EXECUTION_SECONDS}
    else:
        if child.returncode:
            (folder / "worker.stderr.log").write_bytes(child.stderr)
            result = {"status": "failed", "reason": "execution_error", "spec": spec}
        else:
            try:
                result = json.loads(child.stdout)
                if not isinstance(result, dict) or result.get("status") != "completed":
                    raise ValueError("unexpected worker receipt")
            except ValueError:
                result = {"status": "failed", "reason": "invalid_worker_receipt", "spec": spec}
    (folder / "experiment.json").write_text(wire(result) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    print(wire(execute_worker(Path(sys.argv[1]))))
