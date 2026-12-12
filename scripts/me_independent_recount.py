"""Independently derive the archived aggregates and their denominators on the explore snapshot."""

import argparse
from contextlib import closing
import json
from math import isclose
from pathlib import Path
import sqlite3

from build_home_credit import reader
from me_baseline import read_json
from me_evidence import CASES, digest, readonly, verify_archive
from prepare_r2 import PIN, sha


APPLICATION = "application_train"
BUREAU = "bureau"
APP_FIELDS = {"TARGET", "NAME_EDUCATION_TYPE", "CODE_GENDER", "AMT_REQ_CREDIT_BUREAU_YEAR", "AMT_INCOME_TOTAL"}
APP_METRICS = {("count",), ("avg", "application_train.TARGET"), ("avg", "application_train.AMT_INCOME_TOTAL")}


def finite_equal(expected, result):
    if isinstance(expected, float) and isinstance(result, (int, float)):
        return isclose(expected, result, rel_tol=1e-12, abs_tol=1e-12)
    return expected == result


def app_profile(db, spec):
    if spec.get("where") or spec.get("parent") or not spec.get("group"):
        raise ValueError("Unsupported independent application recount profile")
    names = []
    for token in spec["group"]:
        table, name = token.split(".")
        if table != APPLICATION or name not in APP_FIELDS:
            raise ValueError("Unsupported group field for independent application profile")
        names.append(f'a."{name}"')
    operations = [tuple(metric) for metric in spec["metrics"]]
    if not set(operations) <= APP_METRICS:
        raise ValueError("Unsupported metric for independent application profile")
    extra = []
    for metric in operations:
        if metric[0] == "avg":
            field = metric[1].split(".")[1]
            extra.extend([f'SUM(CAST(a."{field}" AS DECIMAL(28,8)))', f'COUNT(a."{field}")'])
    group = ", ".join(names)
    order = ", ".join(name + " NULLS LAST" for name in names)
    fields = ", ".join([*names, "COUNT(*)", *extra])
    result = db.execute(f"SELECT {fields} FROM application_train AS a GROUP BY {group} ORDER BY {order}").fetchall()
    restored = []
    denominators = []
    nulls_excluded = False
    for row in result:
        width = len(names)
        values = list(row[:width])
        count = row[width]
        index = width + 1
        sub = []
        for op in operations:
            if op[0] == "count":
                values.append(count)
                sub.append(count)
            else:
                total, valid = row[index:index + 2]
                values.append(float(total / valid) if valid else None)
                sub.append(valid)
                nulls_excluded = nulls_excluded or valid < count
                index += 2
        denominators.append(sub)
        restored.append(values)
    return restored, denominators, "application_row", nulls_excluded


def bureau_profile(db, spec):
    if not spec.get("parent") or spec["group"] != ["application_train.TARGET"] \
            or spec["metrics"] != [["distinct", "bureau.SK_ID_CURR"]]:
        raise ValueError("Unsupported independent bureau recount profile")
    predicates = spec.get("where", [])
    if predicates not in ([], [["bureau.CREDIT_DAY_OVERDUE", ">", "0"]]):
        raise ValueError("Unsupported independent bureau condition")
    overdue = " AND CAST(b.CREDIT_DAY_OVERDUE AS DECIMAL(28,8)) > 0" if predicates else ""
    qualifying = db.execute(
        "SELECT a.TARGET, COUNT(*) FROM application_train AS a "
        "WHERE EXISTS (SELECT 1 FROM bureau AS b WHERE b.SK_ID_CURR = a.SK_ID_CURR"
        + overdue + ") GROUP BY a.TARGET ORDER BY a.TARGET NULLS LAST"
    ).fetchall()
    populations = dict(db.execute("SELECT TARGET, COUNT(*) FROM application_train GROUP BY TARGET").fetchall())
    return [list(row) for row in qualifying], [[populations[target]] for target, _ in qualifying], "unique_applicant", False


def independent(db, spec, data):
    if spec.get("select") or set(spec) - {"table", "group", "where", "metrics", "limit", "parent"}:
        raise ValueError("Independent recount supports sealed aggregate specs only")
    handlers = {APPLICATION: app_profile, BUREAU: bureau_profile}
    if spec["table"] not in handlers:
        raise ValueError("Independent recount rejected a table outside the approved profiles")
    rows, denominators, grain, nulls_excluded = handlers[spec["table"]](db, spec)
    limit = spec.get("limit", 50)
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("Independent recount requires a bounded result")
    rows_to_compare = rows[:limit]
    actual = data["rows"]
    truncation = len(rows) > limit
    matches = (
        truncation == data["truncated"]
        and len(actual) == len(rows_to_compare)
        and all(len(left) == len(right) and all(finite_equal(x, y) for x, y in zip(left, right))
                for left, right in zip(actual, rows_to_compare))
    )
    return {
        "passed": matches, "grain": grain, "independent_rows": len(rows_to_compare),
        "denominator_sha256": digest(denominators[:limit]),
        "denominator_missing_from_projection": any(metric[0] == "distinct" for metric in spec["metrics"]),
        "average_excludes_missing_values": nulls_excluded,
        "groups_are_exhaustive": not truncation,
    }


def run(archive, scholar_root):
    audit = verify_archive(archive)
    if any(item["integrity_defects"] for item in audit):
        raise ValueError("Independent recount requires the earlier archive integrity gate")
    scope = scholar_root / "data/r21-v1"
    db = scope / "explore/home_credit.duckdb"
    if sha(db) != PIN["db"] or sha(scope / "operator/manifest.json") != PIN["manifest"]:
        raise ValueError("Exploration snapshot does not match the project seal")
    receipts = []
    with closing(reader(db)) as sql, closing(readonly(archive / "workspace.sqlite3.r2.sqlite3")) as journal:
        sql.execute("SET threads=2")
        sql.execute("SET memory_limit='256MB'")
        size, unique = sql.execute("SELECT COUNT(*), COUNT(DISTINCT SK_ID_CURR) FROM application_train").fetchone()
        if size != unique:
            raise ValueError("Application rows cannot represent a unique applicant denominator")
        for case in CASES:
            report = read_json(archive / case / "revision-v0.2.3.json")
            session = report["platform"]["session_id"]
            boundary = report["platform"]["event_boundary"]
            events = {seq: json.loads(body) for seq, body in journal.execute(
                "SELECT seq,body FROM events WHERE session=? AND seq<=? ORDER BY seq", (session, boundary))}
            for event in events.values():
                response = event.get("response", {})
                if response.get("tool") != "query" or "data" not in response:
                    continue
                request = events[event["request"]]
                spec, data = request["args"], response["data"]
                result = independent(sql, spec, data)
                receipts.append({"case": case, "revision_sha256": report["payload_sha256"], "session": session,
                                 "request_event": request["seq"], "response_event": event["seq"],
                                 "request_sha256": digest(spec), "original_data_sha256": digest(data), **result})
    return {"scope": "r21-v1/explore", "database_sha256": PIN["db"], "manifest_sha256": PIN["manifest"],
            "applicant_key_unique": True, "method": "independent_sql_with_explicit_denominators",
            "limit": "Same data snapshot. No external replication or effect estimate.",
            "receipts": receipts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "scholar_root", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        results = run(args.archive, args.scholar_root)
    except (ValueError, sqlite3.Error) as error:
        parser.exit(2, str(error) + "\n")
    with args.output.open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
    passed = sum(row["passed"] for row in results["receipts"])
    total = len(results["receipts"])
    print(json.dumps({"passed": passed, "total": total, "applicant_key_unique": True}))
    if total == 0 or passed != total:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
