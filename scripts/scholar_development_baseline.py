"""Fit the declared Home Credit baseline on the fixed, internal development protocol."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import lightgbm as lgb
import numpy as np
from scipy.stats import rankdata

from build_home_credit import reader
from prepare_r2 import DB, PIN, ROOT, sha
from r2_query import wire
from scholar_dev_protocol import PRIVATE, PROTOCOL, digest

RUNS = ROOT / "runs/scholar-deep-research"
BASELINE_FEATURES = (
    "AMT_INCOME_TOTAL", "AMT_CREDIT", "AMT_ANNUITY", "AMT_GOODS_PRICE",
    "DAYS_BIRTH", "DAYS_EMPLOYED", "EXT_SOURCE_1", "EXT_SOURCE_2", "EXT_SOURCE_3",
)
TRAINING = {"objective": "binary", "boosting_type": "gbdt", "learning_rate": 0.05, "num_leaves": 31,
            "min_data_in_leaf": 50, "num_threads": 2, "seed": 20261117, "deterministic": True,
            "force_col_wise": True, "verbosity": -1}
ROUNDS = 100
MEMBERS_SHA256 = "0a0317103e85eeb50fe7150d2bfc73b78708f92e7f32c01354d038d13b7ff6c9"


def load_split():
    package = json.loads((PRIVATE / "development-protocol.json").read_bytes())
    receipt, members = package["receipt"], package["members"]
    if (receipt["protocol"] != PROTOCOL or digest(members) != MEMBERS_SHA256
            or receipt["members_sha256"] != MEMBERS_SHA256 or sha(DB) != PIN["db"]
            or receipt["source_sha256"] != PIN["db"]):
        raise ValueError("fixed development protocol integrity mismatch")
    return receipt, members


def auc(scores, labels):
    scores, labels = np.asarray(scores), np.asarray(labels)
    positive = labels == 1
    total_positive = int(positive.sum())
    negative = len(labels) - total_positive
    if scores.shape != labels.shape or not total_positive or not negative or not np.isfinite(scores).all():
        raise ValueError("ROC-AUC needs two classes and aligned finite scores")
    ranks = rankdata(scores, method="average")
    return float((ranks[positive].sum() - total_positive * (total_positive + 1) / 2) / (total_positive * negative))


def assigned_rows(ids, members):
    expected = np.asarray(sorted(members["train"] + members["dev"]), dtype=ids.dtype)
    if not np.array_equal(expected, ids) or len(np.unique(expected)) != len(expected):
        raise ValueError("source rows do not match disjoint applicant membership")
    dev = np.isin(ids, np.asarray(members["dev"], dtype=ids.dtype))
    return ~dev, dev


def baseline():
    receipt, members = load_split()
    output = RUNS / "baseline"
    if output.exists():
        raise FileExistsError("baseline receipt is already sealed")
    output.parent.mkdir(parents=True, exist_ok=True)
    start = perf_counter()
    expressions = ", ".join(f'TRY_CAST("{name}" AS FLOAT) AS "{name}"' for name in BASELINE_FEATURES)
    with reader(DB) as connection:
        connection.execute("SET threads = 2")
        data = connection.execute(
            f'SELECT "SK_ID_CURR", "TARGET", {expressions} FROM "application_train" ORDER BY "SK_ID_CURR"'
        ).fetchnumpy()
    ids = data["SK_ID_CURR"]
    labels = data["TARGET"]
    features = np.column_stack([np.ma.asarray(data[name]).filled(np.nan) for name in BASELINE_FEATURES])
    train, dev = assigned_rows(ids, members)
    if {name: int(mask.sum()) for name, mask in (("train", train), ("dev", dev))} != receipt["counts"]:
        raise ValueError("data counts do not match the precommitted protocol")
    for role, mask in (("train", train), ("dev", dev)):
        for label, total in receipt["label_counts"][role].items():
            if int(np.count_nonzero(labels[mask] == int(label))) != total:
                raise ValueError("label counts do not match the precommitted protocol")
    # Training gets train labels only. No development validation or early stopping is passed into fit.
    model = lgb.train(TRAINING, lgb.Dataset(features[train], label=labels[train], feature_name=list(BASELINE_FEATURES)),
                      num_boost_round=ROUNDS)
    predictions = model.predict(features[dev], num_threads=TRAINING["num_threads"])
    score = auc(predictions, labels[dev])
    with TemporaryDirectory(dir=output.parent) as tmp:
        package = Path(tmp) / "experiment"
        package.mkdir()
        model_path = package / "baseline.lightgbm.txt"
        model.save_model(str(model_path))
        source_path = package / "baseline-program.py"
        source_path.write_bytes(Path(__file__).read_bytes())
        np.save(package / "development-predictions.npy", predictions, allow_pickle=False)
        result = {"kind": "operator_baseline", "protocol": receipt, "params": TRAINING,
                  "rounds": ROUNDS, "features": BASELINE_FEATURES,
                  "versions": {"lightgbm": lgb.__version__, "numpy": np.__version__},
                  "auc": score, "kaggle": None, "seconds": round(perf_counter() - start, 3),
                  "artifacts": {f.name: {"size": f.stat().st_size, "sha256": sha(f)} for f in sorted(package.iterdir())}}
        (package / "experiment.json").write_text(wire(result) + "\n", encoding="utf-8")
        package.rename(output)
    return result


if __name__ == "__main__":
    print(wire(baseline()))
