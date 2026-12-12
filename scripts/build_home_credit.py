"""Build and audit one Home Credit exploration snapshot from local official files."""
import argparse
import csv
import hashlib
import json
import os
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

import duckdb

SEED = 20261117
HISTORY = ["bureau", "previous_application", "bureau_balance", "POS_CASH_balance",
           "credit_card_balance", "installments_payments"]
FILES = ["application_train", "application_test", *HISTORY, "sample_submission",
         "HomeCredit_columns_description"]


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(stream):
    h = hashlib.sha256()
    for block in iter(lambda: stream.read(1 << 20), b""):
        h.update(block)
    return h.hexdigest()


def sources(folder, archive):
    result = {}
    with zipfile.ZipFile(archive) as z:
        check(sorted(z.namelist()) == sorted(t + ".csv" for t in FILES), "ZIP member set")
        for t in FILES:
            name = t + ".csv"
            with (folder / name).open("rb") as local, z.open(name) as packed:
                h = digest(local)
                check(h == digest(packed), name + " differs from archive")
            with (folder / name).open(encoding="cp1252" if t.startswith("HomeCredit") else "utf-8-sig", newline="") as f:
                cols = next(csv.reader(f))
            check(len(cols) == len(set(cols)), name + " duplicate column")
            result[t] = dict(sha256=h, bytes=(folder / name).stat().st_size, columns=cols)
    check([c for c in result["application_train"]["columns"] if c != "TARGET"]
          == result["application_test"]["columns"], "train/test schema")
    return result


def split(folder):
    groups = {0: [], 1: []}
    membership = {}
    for table in ["application_train", "application_test"]:
        with (folder / (table + ".csv")).open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                key = int(row["SK_ID_CURR"])
                check(key not in membership, "duplicate application ID")
                membership[key] = "test"
                if table == "application_train":
                    groups[int(row["TARGET"])].append(key)
    for ids in groups.values():
        ids.sort(key=lambda k: (hashlib.sha256(f"{SEED}:{k}".encode()).digest(), k))
        n = len(ids) * 4 // 5
        membership.update((k, "explore" if i < n else "holdout") for i, k in enumerate(ids))
    return membership


def literal(p):
    return "'" + str(p).replace("'", "''") + "'"


def reader(db):
    return duckdb.connect(str(db), read_only=True, config={"enable_external_access": "false"})


def build(folder, archive, out):
    meta = sources(folder, archive)
    members = split(folder)
    check(members == split(folder), "split replay mismatch")
    priv = out / "operator"
    pub = out / "explore"
    priv.mkdir()
    pub.mkdir()
    with (priv / "split.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "part"])
        writer.writerows(sorted(members.items()))
    print("Verified ZIP and replayed split", flush=True)
    db = pub / "home_credit.duckdb"
    counts = {}
    with duckdb.connect() as con:
        q = con.execute
        q("SET threads=4")
        q("SET memory_limit='2GB'")
        q("SET temp_directory=" + literal(priv / "temp"))
        q("ATTACH " + literal(db) + " AS exposed")
        q("CREATE TABLE members AS SELECT * FROM read_csv_auto(" + literal(priv / "split.csv") + ")")
        for t in ["application_train", *HISTORY]:
            # Preserve source codes and decimal text exactly; identifiers and TARGET are integers.
            columns = meta[t]["columns"]
            spec = ", ".join(literal(c) + ":" + literal("BIGINT" if c.startswith("SK_ID_") or c == "TARGET" else "VARCHAR") for c in columns)
            q("CREATE OR REPLACE TEMP TABLE raw AS SELECT * FROM read_csv(" +
              literal(folder / (t + ".csv")) + ", header=true, delim=',', quote='\"', columns={" + spec + "})")
            if t in ("bureau", "previous_application"):
                key = "SK_ID_BUREAU" if t == "bureau" else "SK_ID_PREV"
                q(f"CREATE TABLE map_{t} AS SELECT {key} AS child, SK_ID_CURR AS owner FROM raw")
                q(f"CREATE UNIQUE INDEX idx_{t} ON map_{t}(child)")
                check(q(f"SELECT count(*) FROM map_{t} WHERE child IS NULL OR owner IS NULL").fetchone()[0] == 0, t + " invalid key")
            joins = ""
            owner = "r.SK_ID_CURR"
            missing = "false"
            if t == "bureau_balance":
                joins = "LEFT JOIN map_bureau p ON r.SK_ID_BUREAU=p.child"
                owner = "p.owner"
                missing = "p.child IS NULL"
            elif t in HISTORY[3:]:
                joins = "LEFT JOIN map_previous_application p ON r.SK_ID_PREV=p.child"
                missing = "p.child IS NULL"
                check(q(f"SELECT count(*) FROM raw r {joins} WHERE p.child IS NOT NULL AND p.owner IS DISTINCT FROM r.SK_ID_CURR").fetchone()[0] == 0, t + " conflicting owners")
            q(f"CREATE OR REPLACE TEMP VIEW classified AS SELECT r.*, CASE WHEN {missing} THEN 'missing_parent' ELSE coalesce(m.part,'unknown_owner') END AS scope FROM raw r {joins} LEFT JOIN members m ON {owner}=m.id")
            counts[t] = dict(q("SELECT scope,count(*) FROM classified GROUP BY scope").fetchall())
            n = q("SELECT count(*) FROM raw").fetchone()[0]
            check(sum(counts[t].values()) == n, t + " classification multiplied rows")
            q(f"CREATE TABLE exposed.{t} AS SELECT * EXCLUDE(scope) FROM classified WHERE scope='explore'")
            published = q(f"SELECT count(*) FROM exposed.{t}").fetchone()[0]
            check(published == counts[t].get("explore", 0), t + " output count")
            print(t, counts[t], flush=True)
        # Verify actual output via independent anti-joins, without using classified.
        for t in ["application_train", *HISTORY]:
            if t != "bureau_balance":
                check(q(f"SELECT count(*) FROM exposed.{t} t ANTI JOIN (SELECT id FROM members WHERE part='explore') m ON t.SK_ID_CURR=m.id").fetchone()[0] == 0, t + " out-of-scope ID")
            if t in HISTORY[2:]:
                parent, key = ("bureau", "SK_ID_BUREAU") if t == "bureau_balance" else ("previous_application", "SK_ID_PREV")
                extra = "" if t == "bureau_balance" else " AND t.SK_ID_CURR=p.SK_ID_CURR"
                check(q(f"SELECT count(*) FROM exposed.{t} t ANTI JOIN exposed.{parent} p ON t.{key}=p.{key}{extra}").fetchone()[0] == 0, t + " unresolved published parent")
        check(q("SELECT count(*) FROM members m ANTI JOIN exposed.application_train t ON m.id=t.SK_ID_CURR WHERE m.part='explore'").fetchone()[0] == 0, "missing explore IDs")
        classes = q("SELECT TARGET,count(*) FROM exposed.application_train GROUP BY TARGET ORDER BY TARGET").fetchall()
        q("DETACH exposed")
    with reader(db) as ro:
        check(set(r[0] for r in ro.execute("SHOW TABLES").fetchall()) == {"application_train", *HISTORY}, "unexpected tables")
        for sql, expected in [("CREATE TABLE forbidden(i INT)", "read-only"), ("SELECT * FROM application_test", "does not exist"),
                              ("SELECT * FROM members", "does not exist"), ("SELECT * FROM read_csv_auto(" + literal(priv / "split.csv") + ")", "disabled")]:
            try:
                ro.execute(sql)
            except duckdb.Error as exc:
                check(expected in str(exc).lower(), str(exc))
            else:
                raise ValueError("Isolation control failed: " + sql)
    with (priv / "split.csv").open("rb") as f:
        split_hash = digest(f)
    report = dict(seed=SEED, split_sha256=split_hash, membership=dict(Counter(members.values())),
                  exploration_labels=classes, rows=counts, sources=meta, duckdb=duckdb.__version__)
    (priv / "manifest.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("csv", "zip", "out"):
        parser.add_argument("--" + arg, required=True, type=Path)
    args = parser.parse_args()
    dest = args.out.resolve()
    check(not dest.exists(), "Output exists; choose a new snapshot directory")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        staging = Path(temp) / "snapshot"
        staging.mkdir()
        build(args.csv.resolve(), args.zip.resolve(), staging)
        os.rename(staging, dest)
