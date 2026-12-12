"""Publish an authorized, ID-free development research view of the frozen OOF."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path

import duckdb
import numpy as np


MODELS = {"term_behavior":"cv-combined-without-obligations", "behavior":"cv-behavior",
          "goss":"cv-goss", "xgboost":"cv-xgb-native"}
DB_SHA = "f93320b288dce0456ed13836e86ce1f22b88b1073686a05540114ee19c193cb2"


def digest_file(path):
    digest = sha256()
    with path.open("rb") as stream:
        for part in iter(lambda: stream.read(2 ** 20), b""):
            digest.update(part)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mother", type=Path, required=True)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    assets = args.mother / "runs/mother-v1-assets"
    manifest = json.loads((assets / "manifest.json").read_bytes())
    if manifest["version"] != "home-aloan-mother-v1" or digest_file(args.database) != DB_SHA:
        raise ValueError("Expected the pinned, development-only snapshot and the frozen model portfolio.")
    with duckdb.connect(str(args.database), read_only=True, config={"enable_external_access":"false"}) as db:
        inputs = db.execute("""SELECT SK_ID_CURR AS id, TARGET AS y,
                CASE WHEN TRY_CAST(AMT_ANNUITY AS DOUBLE)<=0 OR TRY_CAST(AMT_ANNUITY AS DOUBLE) IS NULL THEN 'missing'
                     WHEN TRY_CAST(AMT_CREDIT AS DOUBLE)/TRY_CAST(AMT_ANNUITY AS DOUBLE)<15 THEN 'under_15'
                     WHEN TRY_CAST(AMT_CREDIT AS DOUBLE)/TRY_CAST(AMT_ANNUITY AS DOUBLE)<25 THEN '15_to_25'
                     ELSE '25_or_more' END AS credit_annuity,
                CASE WHEN TRY_CAST(EXT_SOURCE_2 AS DOUBLE) IS NULL OR TRY_CAST(EXT_SOURCE_3 AS DOUBLE) IS NULL
                     THEN 'partial' ELSE 'complete' END AS external_scores
            FROM application_train ORDER BY SK_ID_CURR""").fetchall()
    if len(inputs) != 246008:
        raise ValueError("Expected the accepted development cohort.")
    ids = np.asarray([row[0] for row in inputs], dtype=np.int64)
    if not (np.diff(ids) > 0).all():
        raise ValueError("Expected unique application IDs in the input.")
    folds = None
    predictions = []
    hashes = {}
    for alias, directory in MODELS.items():
        path = assets / directory / "oof.npz"
        pin = manifest["files"][directory + "/oof.npz"]
        actual = digest_file(path)
        if actual != (pin["sha256"] if isinstance(pin, dict) else pin):
            raise ValueError("Expected the frozen branch predictions.")
        hashes[alias] = actual
        with np.load(path, allow_pickle=False) as data:
            if not np.array_equal(ids, data["ids"]) or (folds is not None and not np.array_equal(folds, data["folds"])):
                raise ValueError("OOF population or folds do not align.")
            folds = data["folds"]
            values = data["predictions"]
            if not np.isfinite(values).all():
                raise ValueError("OOF has non-finite values.")
            predictions.append(values)
    args.out.mkdir(parents=True, exist_ok=False)
    target = args.out / "paired-development.csv"
    with target.open("x", encoding="ascii", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("fold", "label", "credit_annuity", "external_scores", *MODELS))
        for i, row in enumerate(inputs):
            writer.writerow((folds[i], *row[1:], *(column[i] for column in predictions)))
    receipt = {"version":"home-aloan-paired-development-v1", "source":DB_SHA, "branch_sha256":hashes,
               "data_sha256":digest_file(target), "rows":len(ids), "scope":"development OOF only",
               "notes":"Each row belongs to the fixed development split. No applicant IDs or original financial values are included. Repeated exploration on this cohort does not establish new external validation."}
    (args.out / "paired-development.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(receipt["data_sha256"])


if __name__ == "__main__":
    main()
