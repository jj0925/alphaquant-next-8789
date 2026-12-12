"""Curated findings projected through the current research reader's permissions."""
from pathlib import Path
from research_verification import digest_file, read_json, resource_registry


CURATION = Path(__file__).resolve().parents[1] / "config/evaluation/research-progress-v1.json"


def read_official_receipt(store, revision):
    registry = resource_registry(store.directory)
    match = next((row for row in read_json(CURATION)["official"] if row["revision"] == revision), None)
    if not match:
        return None
    digest = match["candidate_sha256"]
    receipt = registry.get("kaggle", {}).get("trusted_receipts", {}).get(digest)
    if receipt and receipt.get("competition") == "home-credit-default-risk" and receipt.get("candidate_sha256") == digest:
        return {"claim": match["claim"], "sha256": digest,
                "official": {k: receipt.get(k) for k in ("id", "submitted", "state", "public", "private")}}
    return None


def progress(store, account):
    curated = read_json(CURATION)
    registry = resource_registry(store.directory)
    official_receipts = registry.get("kaggle", {}).get("trusted_receipts", {})
    cache = {}

    def readable(ident):
        if ident not in cache:
            try:
                record = store.read_record(account, ident)
                cache[ident] = record if record["state"] != "rejected" else None
            except LookupError:
                cache[ident] = None
        return cache[ident]

    def projection(item):
        record = readable(item["revision"])
        if not record:
            return None
        accepted = set((record["decision"] or {}).get("knowledge", []))
        evidence = item.get("claim")
        checks = (record["evaluation"] or {}).get("checks", [])
        if evidence:
            relevant = [check for check in checks if (
                (check.get("claim") == evidence or evidence in check.get("claims", [])
                 or check["id"] == "metric:" + evidence)
                and check.get("kind") != "integrity"
            )]
            states = {check["status"] for check in relevant}
            verification = ("有矛盾" if "inconsistent" in states else "有數值核驗" if any(
                row["status"] == "confirmed" and row.get("kind") not in (None, "author_auc") for row in relevant
            ) else "部分或有限核驗" if states & {"confirmed", "partial"} else "數值證據不足" if "insufficient" in states else
                "尚無對應數值收據")
        else:
            verification = None
        return {**item, "title": record["srp"]["title"], "state": record["state"],
                "knowledge_accepted": evidence in accepted and record["state"] == "admitted",
                "verification": verification}

    official = []
    for demo in store.demos.demos.values():
        if demo["id"] != "home-aloan-mother":
            continue
        metrics = {row["scope"]: row for row in demo["metrics"]}
        private = metrics.get("official_late_submission", {})
        public = metrics.get("official_late_submission_public", {})
        if private.get("submission_id") and public.get("value") is not None:
            official.append({"label": "平台示範母版", "id": private["submission_id"], "submitted": private["submitted_at"],
                             "public": public["value"], "private": private["value"],
                             "url": "/?view=memory", "method": "四個模型家族，逐折平均後，以等權平均原始機率。"})
    for row in curated["official"]:
        item = projection(row)
        if item and item["state"] == "admitted":
            receipt = official_receipts.get(row["candidate_sha256"])
            if receipt and receipt.get("competition") == "home-credit-default-risk" and (
                receipt.get("candidate_sha256") == row["candidate_sha256"] and receipt.get("id")
            ):
                official.append({**item, **{key: receipt.get(key) for key in ("id", "submitted", "public", "private")}})

    lanes = [{**lane, "items": [item for row in lane["items"] if (item := projection(row))]}
             for lane in curated["lanes"]]
    threads = []
    private = registry.get("progress_curation", {})
    for thread in [*curated["topics"], *private.get("topics", [])]:
        steps = [item for row in thread["steps"] if (item := projection(row))]
        if steps:
            threads.append({**thread, "steps": steps})

    residual = private.get("unsubmitted")
    current = readable(residual["revision"]) if residual else None
    stopped = None
    if current:
        asset = next((a for a in current["srp"]["artifacts"] if a["name"] == "aggregate-evidence.json"), None)
        if asset:
            try:
                path = store.blobs / asset["sha256"]
                if path.stat().st_size == asset["bytes"] and digest_file(path) == asset["sha256"]:
                    report = read_json(path)
                    holdout = report["frozen_holdout"]
                    check = holdout["comparisons"]["best_vs_strong"]
                    if not report.get("official_receipt") and not report.get("local_candidate"):
                        points = holdout["point_estimates"]
                        stopped = {**projection(residual), "baseline": points[check["baseline"]],
                                   "candidate": points[check["candidate"]], "delta": check["delta"],
                                   "ci": check["paired_ci95"], "official": "未送件"}
            except (OSError, KeyError, TypeError, ValueError, OverflowError):
                pass

    return {"version": curated["version"], "official": official, "lanes": [lane for lane in lanes if lane["items"]],
            "topics": threads, "unsubmitted": stopped}
