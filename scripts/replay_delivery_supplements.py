"""Replay the two frozen December delivery cases without training or submitting to Kaggle."""
import argparse
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from evaluation_supplements import save
from research_verification import VERSION, digest_file, linked_artifacts, read_json, trusted_scores
from research_verification_services import kaggle_history
from scholar_external import canonical

NESTED = "0b6f70afc2234e4497d0ea6d83c0eaae"
AUX = "1ce3350952494822800f4b5d70dd0a35"
TRAIN_SHA = "52e96b895b1112e1c853f670e58372719c8441c5ed1c57ac2f7fad559d784f5f"
WANTED_OFFICIAL = "59425344"
ID = "SK_ID_CURR"


def checked_artifact(root, paper, claim, ident):
    bound = next(item for item in paper["claims"] if item["id"] == claim)
    if ident not in linked_artifacts(paper, bound):
        raise ValueError(f"{ident} is not linked to {claim}.")
    item = next(row for row in paper["artifacts"] if row["id"] == ident)
    path = root / "blobs" / item["sha256"]
    if path.stat().st_size != item["bytes"] or digest_file(path) != item["sha256"]:
        raise ValueError(f"Sealed artifact {ident} changed.")
    return path, item


def member(archive, name, max_bytes):
    with ZipFile(archive) as bundle:
        matches = [entry for entry in bundle.infolist() if entry.filename == name and not entry.is_dir()]
        if len(matches) != 1 or matches[0].file_size > max_bytes:
            raise ValueError(f"Unexpected archived member: {name}.")
        with bundle.open(matches[0]) as stream:
            data = stream.read(max_bytes + 1)
        if len(data) != matches[0].file_size:
            raise ValueError(f"Incomplete archived member: {name}.")
        return data


def receipt(spec, path, artifact, cohort, expected, *, scope):
    resource = {"path": str(cohort), "identity": "id", "protocol": spec["protocol"],
                "sha256": digest_file(cohort), "aggregations": ["mean_fold"]}
    check = {"kind": "paired_auc", "claim": spec["claim"], "title": spec["title"],
             "artifact": artifact["id"], "sha256": artifact["sha256"], "version": VERSION,
             "source_labels_sha256": TRAIN_SHA, "scope": scope, "claimed": expected,
             "limitations": "只重算已交付開發預測。未重訓、重用 Holdout 或驗證整段研究主張。"}
    actual = trusted_scores(spec, resource, path, check)
    check.update(actual=actual, status="confirmed" if abs(actual - expected) <= 1e-6 else "inconsistent")
    return check


def write_cohort(frame, path):
    frame.rename(columns={ID: "id", "TARGET": "label"})[["id", "label", "fold"]].to_csv(path, index=False)


def nested_checks(root, paper, labels, scratch):
    from sklearn.model_selection import StratifiedKFold, train_test_split

    development, _ = train_test_split(labels, test_size=.2, stratify=labels.TARGET, random_state=20261204)
    development = development.copy()
    development["fold"] = -1
    splitter = StratifiedKFold(5, shuffle=True, random_state=20261204)
    for fold, (_, indexes) in enumerate(splitter.split(development, development.TARGET)):
        development.iloc[indexes, development.columns.get_loc("fold")] = fold
    cohort = scratch / "nested-cohort.csv"
    write_cohort(development, cohort)
    report, _ = checked_artifact(root, paper, "C1", "A2")
    headline = read_json(report)["headline"]
    expected = {"A3": headline["R0_nested_bag"] - headline["lgb_s0_bag"],
                "A4": headline["R5_nested_bag"] - headline["R0_nested_bag"]}
    checks = []
    for claim, aid, title in (("C1", "A3", "五折配對 AUC · LightGBM 至 R0"),
                              ("C4", "A4", "五折配對 AUC · R0 至 R5")):
        path, artifact = checked_artifact(root, paper, claim, aid)
        spec = {"claim": claim, "kind":"paired_auc", "title": title, "aggregation": "mean_fold",
                "resource": "home-credit-nested-development-20261204",
                "protocol": {"dataset": "home-credit-official-train", "split": "development-80pct-five-fold-20261204",
                             "seed": 20261204}, "prediction_seed": 0}
        checks.append(receipt(spec, path, artifact, cohort, expected[aid],
                              scope="可信訓練標籤，獨立重建開發集與五折，逐樣本確認 ID 和 Fold。"))
    return checks


def auxiliary_checks(root, paper, labels, scratch, policy, *, command=None):
    import pandas as pd
    from sklearn.model_selection import StratifiedKFold

    archive, artifact = checked_artifact(root, paper, "C2", "A5")
    sealed_split = member(archive, "stage-kaggle/split_without_target.parquet", 3 * 2**20)
    split = pd.read_parquet(BytesIO(sealed_split), columns=[ID, "fold"])
    if split.fold.value_counts().to_dict() != {0: 40296, 1: 161183}:
        raise ValueError("Unexpected frozen development population.")
    joined = split.merge(labels, on=ID, validate="one_to_one")
    if len(joined) != 201479:
        raise ValueError("Frozen population and official training IDs differ.")
    eligible = joined.loc[joined.fold.eq(1), [ID, "TARGET"]].sort_values(ID).reset_index(drop=True)
    assessment, predictions, inputs = [], [], {}
    for fold, (_, indexes) in enumerate(StratifiedKFold(3, shuffle=True, random_state=90381)
                                        .split(eligible, eligible.TARGET)):
        name = f"stage-kaggle/development_freeze_rotate{fold}.parquet"
        raw = member(archive, name, 8 * 2**20)
        inputs[name] = sha256(raw).hexdigest()
        pred = pd.read_parquet(BytesIO(raw), columns=[ID, "average_fusion", "external_auxiliary"])
        expected_ids = eligible.iloc[indexes][ID]
        if not pred[ID].is_unique or set(pred[ID]) != set(expected_ids):
            raise ValueError(f"Rotated fold {fold} differs from the frozen cohort.")
        assessment.append(eligible.iloc[indexes].assign(fold=fold))
        predictions.append(pred.rename(columns={ID: "id", "average_fusion": "baseline",
                                                 "external_auxiliary": "candidate"}).assign(fold=fold, seed=90381))
    cohort, prediction = scratch / "aux-cohort.csv", scratch / "aux-predictions.csv"
    write_cohort(pd.concat(assessment), cohort)
    pd.concat(predictions)[["id", "fold", "seed", "baseline", "candidate"]].to_csv(prediction,index=False)
    summary, _ = checked_artifact(root, paper, "C2", "A2")
    expected = read_json(summary)["controlled_development"]["mean_delta_vs_averaged"]
    spec = {"claim": "C2", "kind": "paired_auc", "title": "三折配對 AUC · 普通 TabM 至輔助 TabM",
            "aggregation": "mean_fold", "resource": "home-credit-auxiliary-development-90381",
            "protocol": {"dataset": "home-credit-official-train", "split": "frozen-development-rotate-90381", "seed": 90381}}
    # The adapter supplies the derived rotation marker; those parquet rows do not declare a model seed.
    auc = receipt(spec, prediction, artifact, cohort, expected,
                  scope="在作者封存的開發母群上獨立重建三個評估折，以官方可信標籤重算逐筆配對分數。")
    auc.pop("prediction_seed")
    auc.update(split_sha256=sha256(sealed_split).hexdigest(), prediction_member_sha256=inputs,
               normalized_prediction_sha256=digest_file(prediction),
               limitations="母群來自作者封存附件。三折均核對，未重訓或驗證訓練歷程。保留的獨立樣本未用於本次核驗。")

    archive, artifact = checked_artifact(root, paper, "C1", "A5")
    metadata_archive, metadata_artifact = checked_artifact(root, paper, "C1", "A6")
    receipt_member = f"stage-kaggle/official_receipt_{WANTED_OFFICIAL}.json"
    original = member(metadata_archive, receipt_member, 64 * 1024)
    candidate_member = "stage-kaggle/candidate.csv"
    candidate = member(archive, candidate_member, 8 * 2**20)
    digest = sha256(candidate).hexdigest()
    recorded = json.loads(original)
    if (recorded["candidate_sha256"] != digest or str(recorded["submission"]["ref"]) != WANTED_OFFICIAL or
            recorded.get("competition") != "home-credit-default-risk"):
        raise ValueError("Archived candidate and author's Kaggle receipt differ.")
    staged = scratch / "historical-candidate.csv"
    staged.write_bytes(candidate)
    result = kaggle_history(policy, staged, digest, WANTED_OFFICIAL, **({"command": command} if command else {}))
    official = {"kind": "kaggle_history", "claim": "C1", "title": "Kaggle 既有官方評分 · #59425344",
                "artifact": artifact["id"], "sha256": artifact["sha256"], "version": VERSION,
                "candidate_member": candidate_member, "candidate_sha256": digest,
                "author_receipt": metadata_artifact["id"], "author_receipt_sha256": metadata_artifact["sha256"],
                "author_receipt_member_sha256": sha256(original).hexdigest(), **result}
    if result["status"] == "confirmed" and any(abs(official["official"][key] - recorded[key + "_auc"]) > 1e-9
                                             for key in ("public","private")):
        official["status"] = "inconsistent"
        official["reason"] = "官方查詢與作者封存回執的分數不符。"
    return [auc, official]


def load_papers(root):
    with closing(sqlite3.connect((root / "exchange.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT id,digest,body FROM submissions WHERE id IN (?,?)", (NESTED, AUX)).fetchall()
    papers = {revision: (digest, json.loads(body)) for revision, digest, body in rows}
    if set(papers) != {NESTED, AUX} or any(sha256(canonical(paper).encode()).hexdigest() != digest
                                         for digest, paper in papers.values()):
        raise ValueError("The frozen submissions or their manifest hashes do not match.")
    return papers


def main():
    import pandas as pd
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--exchange", type=Path, required=True)
    cli.add_argument("--training", type=Path, required=True)
    cli.add_argument("--write", action="store_true", help="Append receipts only after all four checks confirm.")
    args = cli.parse_args()
    if digest_file(args.training) != TRAIN_SHA:
        cli.error("The trusted training-file digest does not match the locally migrated official file.")
    labels = pd.read_csv(args.training, usecols=[ID,"TARGET"])
    if len(labels) != 307511 or not labels[ID].is_unique or set(labels.TARGET) != {0,1}:
        cli.error("Unexpected official training IDs or label domain.")
    papers = load_papers(args.exchange)
    policy = read_json(args.exchange / "verification-inputs.json").get("kaggle")
    with TemporaryDirectory(prefix="aq-e-replay-") as directory:
        scratch = Path(directory)
        checks = {NESTED: nested_checks(args.exchange, papers[NESTED][1], labels, scratch),
                  AUX: auxiliary_checks(args.exchange, papers[AUX][1], labels, scratch, policy)}
    confirmed = all(row["status"] == "confirmed" for group in checks.values() for row in group)
    receipts = ({revision: save(args.exchange, revision, papers[revision][0], group)
                 for revision, group in checks.items()} if args.write and confirmed else {})
    print(json.dumps({"checks": checks, "receipts": receipts, "kaggle_submit_calls": 0}, ensure_ascii=False))
    return 0 if confirmed else 1


if __name__ == "__main__":
    raise SystemExit(main())
