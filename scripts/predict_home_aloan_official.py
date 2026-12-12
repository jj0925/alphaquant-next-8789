"""Operator-only inference for the frozen Home Aloan release on official unlabeled rows."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import duckdb
import numpy as np


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--mother", type=Path, required=True)
    cli.add_argument("--csv", type=Path, required=True)
    cli.add_argument("--manifest", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--threads", type=int, default=4)
    args = cli.parse_args()
    root = args.mother.resolve()
    output = args.out.resolve()
    if output.is_relative_to(root) or output.is_relative_to(args.csv.resolve()):
        cli.error("Use a new output directory outside the frozen release and raw data.")
    frozen_file = root / "runs/holdout-final/frozen.json"
    frozen_bytes = frozen_file.read_bytes()
    frozen = json.loads(frozen_bytes)
    receipt = json.loads((root / "runs/holdout-final/result.json").read_bytes())
    if sha256(frozen_bytes).hexdigest() != receipt["frozen_sha256"]:
        raise ValueError("Original evaluation receipt does not bind this freeze.")
    snapshot = output / "frozen-code"
    (snapshot / "src").mkdir(parents=True, exist_ok=False)
    (snapshot / "protocol").mkdir()
    def code_blob(relative):
        return subprocess.check_output(["git", "-C", str(root), "show", f"{frozen['revision']}:{relative}"])
    for name, expected in frozen["code"].items():
        content = code_blob(f"src/{name}")
        if sha256(content).hexdigest() != expected:
            raise ValueError(f"Frozen code checksum mismatch for {name}.")
        (snapshot / "src" / name).write_bytes(content)
    (snapshot / "protocol/development.json").write_bytes(code_blob("protocol/development.json"))
    sys.path.insert(0, str(snapshot / "src"))
    from common import digest_file, ident, json_file, literal, utc
    from holdout import TABLES, scores, validate_candidate
    from model_replay import load_record, verify_bytes
    models = list(validate_candidate(frozen))
    if len(models) != 4 or frozen["method"] != "mean" or len(set(frozen["weights"])) != 1:
        raise ValueError("This adapter requires the frozen equal-weight four-model release.")
    manifest = load_record(verify_bytes(args.manifest, "2a59a54abe78f32ff8e118069064315abbc05382b909e433178ecc467b0fd6d7"))
    sources = {}
    def scan(name):
        spec = manifest["sources"][name]
        path = verify_bytes(args.csv / f"{name}.csv", spec["sha256"])
        sources[name] = spec["sha256"]
        columns = ",".join(literal(col) + ":" + literal("BIGINT" if col.startswith("SK_ID_") else "VARCHAR")
                           for col in spec["columns"])
        return f"""read_csv({literal(path)},header=true,delim=',',quote='"',columns={{{columns}}})"""

    with duckdb.connect(":memory:", config={"threads": args.threads, "memory_limit": "3GB",
                        "temp_directory": str(output / "spill"), "max_temp_directory_size": "5GB"}) as con:
        con.execute("ATTACH ':memory:' AS source")
        # The frozen feature code expects this table name. All rows are official test; its target is null.
        con.execute(f"CREATE TABLE source.application_train AS SELECT *, CAST(NULL AS BIGINT) AS TARGET FROM {scan('application_test')}")
        ids = con.execute("SELECT SK_ID_CURR FROM source.application_train ORDER BY SK_ID_CURR").fetchnumpy()["SK_ID_CURR"]
        sample = con.execute(f"SELECT SK_ID_CURR FROM {scan('sample_submission')}").fetchnumpy()["SK_ID_CURR"]
        if len(ids) != 48744 or len(sample) != len(ids) or not np.array_equal(ids, np.sort(sample)) or not (np.diff(ids) > 0).all():
            raise ValueError("Official application IDs and sample submission are not a bijection.")
        for table in TABLES[1:]:
            if table == "bureau_balance":
                join = "JOIN source.bureau p ON r.SK_ID_BUREAU=p.SK_ID_BUREAU"
            elif table in {"bureau", "previous_application"}:
                join = "JOIN source.application_train p ON r.SK_ID_CURR=p.SK_ID_CURR"
            else:
                join = "JOIN source.previous_application p ON r.SK_ID_PREV=p.SK_ID_PREV AND r.SK_ID_CURR=p.SK_ID_CURR"
            con.execute(f"CREATE TABLE source.{ident(table)} AS SELECT r.* FROM {scan(table)} r {join}")
            print(f"Official test features: {table}", flush=True)
        values = scores(con, frozen, models, ids, args.threads)
        if values.shape != ids.shape or not np.isfinite(values).all() or ((values < 0) | (values > 1)).any():
            raise ValueError("Expected one finite probability per official ID.")

    prediction = output / "submission.csv"
    with prediction.open("x", encoding="ascii", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("SK_ID_CURR", "TARGET"))
        writer.writerows(zip(sample, values[np.searchsorted(ids, sample)]))
    json_file(output / "prediction-receipt.json", {
        "status": "predictions_validated", "version": "home-aloan-mother-v1", "rows": len(ids),
        "scope": "official unlabeled test", "prediction_sha256": digest_file(prediction),
        "frozen_sha256": digest_file(frozen_file), "adapter_sha256": digest_file(Path(__file__)),
        "method": "5 frozen folds per branch, 4 branches, equal mean of raw probabilities",
        "sources": sources, "created_at": utc(),
    })
    print(f"Verified {len(ids)} prediction rows.", flush=True)


if __name__ == "__main__":
    main()
