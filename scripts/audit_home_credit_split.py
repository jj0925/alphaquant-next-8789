"""Independent check of the published application IDs and labels against the source CSV."""
import argparse
import csv
from collections import Counter
from pathlib import Path

from build_home_credit import reader, check


def audit(folder, snapshot):
    with (snapshot / "operator/split.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    parts = {int(r["id"]): r["part"] for r in rows}
    check(len(parts) == len(rows), "duplicate split IDs")
    with reader(snapshot / "explore/home_credit.duckdb") as db:
        visible = dict(db.execute("SELECT SK_ID_CURR,TARGET FROM application_train").fetchall())
    counts = Counter()
    with (folder / "application_train.csv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            k, y = int(r["SK_ID_CURR"]), int(r["TARGET"])
            part = parts.pop(k)
            check(part in {"explore", "holdout"}, "bad train partition")
            counts[y, part] += 1
            if part == "explore":
                check(visible.pop(k) == y, "source label mismatch")
            else:
                check(k not in visible, "visible holdout ID")
    check(not visible, "extra visible IDs")
    for y in (0, 1):
        e, h = counts[y, "explore"], counts[y, "holdout"]
        check(e == (e + h) * 4 // 5, "wrong per-class allocation")
        print(f"TARGET={y}: explore={e}, holdout={h}")
    official_test = set(parts)
    with (folder / "application_test.csv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            check(parts.pop(int(r["SK_ID_CURR"])) == "test", "bad test partition")
    check(not parts, "extra split IDs")
    with (folder / "sample_submission.csv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            official_test.remove(int(r["SK_ID_CURR"]))
    check(not official_test, "submission template missing test IDs")
    print("Official test IDs and submission template match")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--csv", required=True, type=Path)
    p.add_argument("--snapshot", required=True, type=Path)
    args = p.parse_args()
    audit(args.csv, args.snapshot)
