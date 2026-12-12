"""Check the public metadata CLI against the frozen database and official dictionary."""
import argparse
import csv
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

from build_home_credit import reader
from research_resources import ROOT, BRIEF, CATALOG, respond


def cli(*args, code=0):
    p = subprocess.run([sys.executable, str(ROOT / "scripts/research_resources.py"), *args],
                       capture_output=True, encoding="utf-8")
    assert p.returncode == code, (args, p.stderr)
    return json.loads(p.stdout)


def audit(dictionary):
    d = json.loads(CATALOG.read_text(encoding="utf-8"))
    index = cli("map")["data"]
    assert len(index["tools"]) == 5 and len(index["other_resources"]) == 3
    brief = cli("brief")
    assert brief["data"]["markdown"] == BRIEF.read_text(encoding="utf-8-sig")
    with dictionary.open(encoding="cp1252", newline="") as f:
        official = {r[""]:r for r in csv.DictReader(f)}
    used = []
    coverage = Counter()
    with reader(ROOT / "data/r21-v1/explore/home_credit.duckdb") as db:
        assert set(index["explore"]) == {r[0] for r in db.execute("SHOW TABLES").fetchall()}
        for table, summary in index["explore"].items():
            schema = db.execute(f'DESCRIBE "{table}"').fetchall()
            detail = cli("table", table)["data"]
            assert detail["fields"] == [r[0] for r in schema]
            assert summary["rows"] == db.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
            if summary["parent"]:
                parent, keys = summary["parent"]
                assert set(keys) <= set(detail["fields"]) & set(d["tables"][parent]["fields"])
            for name, dtype, *_ in schema:
                out = respond(d, "field", table, name)["data"]
                assert out["type"] == dtype
                coverage[out["status"]] += 1
                for entry in out["entries"]:
                    r = official[entry["entry"]]
                    assert r["Row"].strip() == name and r["Description"] == entry["description"]
                    assert r["Table"] in {table + ".csv", "application_{train|test}.csv" if table == "application_train" else ""}
                    used.append(entry["entry"])
    gaps = cli("gaps")["data"]
    used.extend(e["entry"] for g in gaps["unmatched_entries"] for e in g["entries"])
    assert sorted(used) == sorted(official)
    assert cli("field","application_train","TARGET")["data"]["entries"][0]["entry"] == "2"
    assert cli("field","bureau","SK_ID_BUREAU")["data"]["status"] == "missing"
    for name in ("application_test", "members", "../operator/split.csv"):
        assert cli("table", name, code=1)["error"]["code"] == "unknown_or_unavailable_table"
    assert cli("field","bureau","not_a_field",code=1)["error"]["code"] == "unknown_column"
    print(dict(coverage), "dictionary entries:", len(official), "unmatched:", len(gaps["unmatched_entries"]))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("dictionary", type=Path)
    audit(p.parse_args().dictionary)
