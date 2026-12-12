"""Versioned human progress projection. Official records remain the source of truth."""
from collections import defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile

from h_progress_evidence import (artifact_metrics, auc, doc_rows, number, typed_comparisons, valid_sha,
                                 comparison, time_window_contrasts, model_rows)
from research_verification import resource_registry
from scholar_guidance import material
from scholar_modes import submission_context

VERSION = "human-progress.v2"
EXTRACTOR = "source-spans.v5"
REVISION = re.compile(r"[a-f0-9]{32}")
ENGINEERING = {"bdc8a7abd3b748a6b1439f3970588ca2", "e0000b2af6c943a394f56c959aa47a09"}


def paper_url(ident, *, claim=None, tab=None):
    url = "/?view=paper&id=" + ident
    if claim:
        from urllib.parse import quote
        url += "&claim=" + quote(claim, safe="")
    return url + ("#" + tab if tab else "")


def short_span(value, limit=160):
    """Use the author's text, with sentence-aware truncation."""
    if not isinstance(value, str) or not value.strip():
        return None
    value = " ".join(value.split())
    if len(value) <= limit:
        return value
    match = list(re.finditer(r"[。！？]|[.!?](?=\s|$)", value[:limit]))
    end = match[-1].end() if match and match[-1].end() > 45 else limit - 1
    return value[:end] + ("…" if end == limit - 1 else "")


def source(ident, label, *, arm=None, claim=None, tab=None):
    return {"href": paper_url(ident, claim=claim, tab=tab), "label": label, "arm": arm,
            "claim": claim, "origin": "author"}


def reported_blend(document, provenance):
    """Display only. Never infer a submission, score, dependency or trusted recipe hash."""
    candidate = document.get("kaggle_candidate")
    frozen = document.get("frozen_recipe")
    if not isinstance(candidate, dict) or not isinstance(frozen, dict):
        return None
    names, weights = candidate.get("members"), candidate.get("weights")
    models = model_rows(names, weights)
    matches = [k for k, v in frozen.items() if isinstance(v, dict)
               and v.get("members") == names and v.get("weights") == weights]
    if not models or len(matches) != 1 or not re.fullmatch(r"[A-Za-z0-9_.-]{1,32}", matches[0]):
        return None
    return {"name": matches[0], "models": models, "reported": True,
            "source": {**provenance, "label": "作者提交的凍結配方", "pointer": "/kaggle_candidate"}}


def extract_static(ident, paper, blobs):
    arm = paper.get("arm", {})
    sections = {"idea":"hypothesis_value", "action":"methods", "outcome":"results", "meaning":"conclusion",
                "open":"discussion_limits"}
    labels = {"idea":"研究問題與假說", "action":"實作方法", "outcome":"實驗結果",
              "meaning":"作者結論", "open":"討論與限制"}
    narrative = {}
    for kind, name in sections.items():
        if text := short_span(arm.get(name)):
            # Internal identifiers do not establish a relation. Edges are resolved separately.
            text = re.sub(r"\b[a-f0-9]{32,64}\b", "所引研究版本", text)
            narrative[kind] = {"text": text, "source": source(ident, labels[kind], arm=name)}
    if findings := paper.get("overview", {}).get("findings"):
        narrative["finding"] = {"text": short_span(findings[0]), "source": source(ident, "主要發現")}
    evidence = []
    reported = []
    contrasts = []
    for asset, document in doc_rows(paper, blobs):
        try:
            provenance = {**source(ident, "作者實驗附件", tab="materials"),
                          "artifact": asset["id"], "sha256": asset["sha256"]}
            if blend := reported_blend(document, provenance):
                reported.append(blend)
            card = artifact_metrics(document, provenance)
            contrasts.extend(time_window_contrasts(document, provenance))
        except (KeyError, TypeError, AttributeError, ValueError, OverflowError):
            continue
        if card["comparisons"] or card["models"] or card["official"] or card.get("stopped"):
            evidence.append(card)
    return {"narrative": narrative, "artifacts": evidence, "contrasts": contrasts,
            "reported": reported[0] if len(reported) == 1 else None}


def read_cache(store, ident, digest, paper):
    """Cache contains only manuscript-derived facts. ACL and review are evaluated live."""
    root = store.directory / "h-progress-cache" / EXTRACTOR
    identity = sha256((ident + ":" + digest).encode("ascii")).hexdigest()
    path = root / (identity + ".json")
    try:
        if path.stat().st_size <= 256 * 1024:
            value = json.loads(path.read_bytes())
            if value["digest"] == digest and value["revision"] == ident and value["version"] == EXTRACTOR:
                return value["projection"]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        pass
    data = extract_static(ident, paper, store.blobs)
    temporary = None
    try:
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=root, prefix=identity, suffix=".tmp", delete=False) as fd:
            temporary = Path(fd.name)
            fd.write(json.dumps({"digest": digest, "revision": ident, "version": EXTRACTOR, "projection": data},
                                ensure_ascii=False, allow_nan=False).encode("utf-8"))
        os.replace(temporary, path)
    except (OSError, ValueError):
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
    return data


def claim_state(checks, identity):
    hits = [row for row in checks if not row["id"].startswith("content:") and
            (row.get("claim") == identity or row["id"] == "metric:" + identity)]
    states = {row["status"] for row in hits}
    if "inconsistent" in states:
        return "證據不一致"
    labels = {"auc": "可信逐筆 AUC", "paired_auc": "可信逐筆 AUC", "blend": "可信預測融合",
              "kaggle": "新 Kaggle 官方評分", "kaggle_history": "既有 Kaggle 成績已核驗"}
    confirmed = list(dict.fromkeys(labels[r["kind"]] for r in hits if r["status"] == "confirmed" and r.get("kind") in labels))
    if confirmed:
        return " · ".join(confirmed)
    if any(r.get("official") for r in hits):
        return "官方 Public 成績已核對"
    if any(r.get("kind") == "aggregate" and r["status"] == "partial" for r in hits):
        return "附件彙總已核對 · 逐筆證據不足" if "insufficient" in states else "附件彙總已核對"
    if states & {"partial", "confirmed"}:
        return "有限重算"
    if "insufficient" in states:
        return "證據不足"
    return "尚無逐項數值核驗"


def status(record):
    evaluation, decision = record["eval"], record["decision"]
    checks = evaluation.get("checks", []) + record.get("supplemental_checks", [])
    return {"scores": [{k: layer[k] for k in ("title", "score", "scored", "total")}
                       for layer in evaluation.get("layers", [])],
            "suggestion": {"request_material":"E 建議補件", "admit":"E 建議准入", "reject":"E 建議退回"}.get(
                evaluation.get("recommendation")),
            "governance": {"admitted":"已人工准入", "ready":"等待人工處置", "queued":"等待評估",
                           "reviewing":"評估中", "needs_material":"等待補件", "interrupted":"評估中斷"}.get(record["state"]),
            "accepted": decision.get("knowledge", []) if record["state"] == "admitted" else [],
            "assets_checked": sum(c["id"].startswith("content:") and c["status"] == "confirmed" for c in checks),
            "narrow_checks": sum(c.get("kind") in ("aggregate", "author_auc") for c in checks),
            "verification_types": [label for kinds, label in (
                ({"aggregate"}, "附件彙總核對"), ({"auc", "paired_auc", "blend"}, "可信逐筆 AUC"),
                ({"kaggle"}, "新 Kaggle 官方評分"), ({"kaggle_history"}, "既有 Kaggle 成績已核驗"))
                if any(c.get("kind") in kinds and (c["status"] == "confirmed" or
                       ("aggregate" in kinds and c["status"] == "partial")) for c in checks)],
            "inconsistent": any(c["status"] == "inconsistent" for c in checks),
            "href": paper_url(record["id"], tab="published-evaluation")}


def topic_reference(record, candidate, item):
    claims = [c["id"] for c in candidate["paper"]["claims"]
              if re.search(r"(?<![\w])" + re.escape(c["id"]) + r"(?![\w])", item["source"])]
    kind = "引用前序研究"
    if len(claims) == 1 and any(
        "修正" in claim["statement"] and ("前稿 " in claim["statement"] or "第一份稿件" in claim["statement"])
        and re.search(r"\b" + re.escape(claims[0]) + r"\b", claim["statement"])
        for claim in record["paper"]["claims"]
    ):
        kind = "作者提出修正"
    return {"id": candidate["id"], "title": candidate["paper"]["title"], "kind": kind,
            "href": paper_url(candidate["id"], claim=claims[0] if len(claims) == 1 else None),
            "source": source(record["id"], "作者引用與研究論證", tab="materials")}


def relationships(record, records, recipes):
    result = []
    paper = record["paper"]
    if target := records.get(paper.get("supersedes")):
        if target["task"] == record["task"]:
            result.append({"id": target["id"], "title": target["paper"]["title"], "kind": "正式修訂版本",
                           "href": paper_url(target["id"]), "source": source(record["id"], "原稿版本記錄")})
    if parent := record.get("parent"):
        target = recipes[parent]["record"]
        if target["id"] != record["id"]:
            result.append({"id": target["id"], "title": target["paper"]["title"], "kind": "配方延續",
                           "href": paper_url(target["id"]), "source": record["recipe"]["source"]})
    for item in paper.get("references", []):
        text = item.get("source", "")
        values = set(REVISION.findall(text)) if "AlphaQuant" in text else set()
        if len(values) != 1:
            continue
        target = records.get(values.pop())
        if target and target["id"] != record["id"] and target["at"] <= record["at"]:
            if not any(edge["id"] == target["id"] for edge in result):
                result.append(topic_reference(record, target, item))
    return result


def visible_records(store, account):
    sql = ("SELECT s.id,s.task,s.at,s.digest,s.body,s.state,s.evaluation,s.decision "
           "FROM submissions s JOIN grants g ON g.id=s.task WHERE s.state != 'rejected' ")
    parameters = ()
    if account.role != "admin":
        sql += "AND (g.owner = ? OR s.state = 'admitted') "
        parameters = (account.username,)
    with store.connect() as db:
        rows = [(dict(row), submission_context(db, row["id"])) for row in db.execute(sql + "ORDER BY s.at, s.id", parameters)
                if row["id"] not in ENGINEERING]
    from evaluation_supplements import load as supplemental_checks
    from research_verification_services import kaggle_updates
    policy = resource_registry(store.directory).get("kaggle")
    records = {}
    for row, context in rows:
        paper = json.loads(row["body"])
        if not REVISION.fullmatch(row["id"]) or not valid_sha(row["digest"]):
            continue
        static = read_cache(store, row["id"], row["digest"], paper)
        recipes = [a for a in static["artifacts"] if valid_sha(a.get("recipe"))]
        evaluation = json.loads(row["evaluation"] or "{}")
        checks = evaluation.get("checks", [])
        updates = kaggle_updates(policy, checks)
        artifact_digests = {item["id"]:item["sha256"] for item in paper["artifacts"]}
        for check in checks:
            update = updates.get(check["id"], {})
            if update and artifact_digests.get(check.get("artifact")) == check.get("sha256") == update["candidate_sha256"]:
                if update["outcome"] == "scored":
                    check.update(status="confirmed", official=update)
                elif (update.get("state") or "").lower().endswith("complete") and update.get("public") is not None:
                    check.update(status="partial", official=update)
        records[row["id"]] = {
            "id": row["id"], "at": row["at"], "state": row["state"], "task": row["task"], "paper": paper,
            "digest": row["digest"],
            "static": static, "recipe": recipes[0] if len(recipes) == 1 else None,
            "mode": context.get("research_mode"), "eval": evaluation,
            "supplemental_checks": supplemental_checks(store.directory, row["id"], row["digest"], paper),
            "decision": json.loads(row["decision"] or "{}")
        }
    return records


def official_marks(store, records, registry):
    mothers = []
    results = defaultdict(list)
    for demo in store.demos.demos.values():
        metrics = {r["scope"]: r for r in demo["metrics"]}
        mark = metrics.get("official_late_submission", {})
        if not (mark.get("submission_id") and auc(mark.get("value"))):
            continue
        parent = demo["parent"]
        solution = store.solutions.get(parent["solution_id"], str(parent["solution_revision"]))
        if not solution:
            continue
        # Current mother demonstrations declare their source scope in M.
        lane = "home-credit-default-risk" if solution.get("competition") == "Home Credit Default Risk" else None
        if not lane:
            continue
        pub = metrics.get("official_late_submission_public", {}).get("value")
        href = "/?view=memory&solution=" + parent["solution_id"] + "&revision=" + str(parent["solution_revision"])
        mothers.append({"id": str(mark["submission_id"]), "private": mark["value"],
                        "public": pub if auc(pub) else None, "at": mark.get("submitted_at", ""), "label": "示範母版",
                        "href": href, "revision": None, "reference": demo["revision"]})
        results[lane].append(mothers[-1])
    trusted = registry.get("kaggle", {}).get("trusted_receipts", {})
    for record in records.values():
        if record["state"] != "admitted":
            continue
        candidates = []
        for article in record["static"]["artifacts"]:
            if data := article["official"]:
                info = trusted.get(data["sha"], {})
                if info.get("competition") and info.get("candidate_sha256") == data["sha"] and str(info.get("id")) == data["id"]:
                    candidates.append((info, data["source"]))
        checks = record["eval"].get("checks", []) + record.get("supplemental_checks", [])
        typed = {item["id"]: item for item in record["paper"]["artifacts"]}
        for check in checks:
            official = check.get("official")
            if check.get("kind") not in {"kaggle", "kaggle_history"} or not isinstance(official, dict):
                continue
            artifact = typed.get(check.get("artifact"), {})
            if valid_sha(check.get("sha256")) and check["sha256"] == artifact.get("sha256") and (
                official.get("candidate_sha256") == check.get("candidate_sha256", check["sha256"]) and official.get("competition")
            ):
                candidates.append((official,
                                   {**source(record["id"], "既有官方成績核驗" if check["kind"] == "kaggle_history"
                                             else "新 Kaggle 官方評分", tab="published-evaluation"), "origin": "platform",
                                    "receipt": check["id"]}))
        for item, provenance in candidates:
            identity = str(item.get("id") or "")
            if not identity.isdigit() or not (auc(item.get("private")) or auc(item.get("public"))):
                continue
            results[item["competition"]].append({
                "id": identity, "private": item.get("private") if auc(item.get("private")) else None,
                "public": item.get("public") if auc(item.get("public")) else None,
                "at": record["at"], "label": (record["recipe"] or {}).get("name") or record["paper"]["title"],
                "href": provenance["href"], "revision": record["id"], "source": provenance})
    for scope, points in results.items():
        canonical = {}
        for point in sorted(points, key=lambda a: a["at"]):
            canonical.setdefault(point["id"], point)
        results[scope] = list(canonical.values())
    return dict(results)


def local_marks(records, recipes):
    groups = defaultdict(list)
    for record in records.values():
        ident = record["id"]
        recipe = record["recipe"]
        if recipe:
            current = recipe.get("recipe")
            group = recipe.get("split")
            if parent := recipe.get("parent"):
                older = recipes.get(parent)
                if older and older["record"]["at"] < record["at"]:
                    root = older["group"]
                    requested = recipe.get("parent_split")
                    if root and requested == root:
                        group = root
                        record["parent"] = parent
                        if recipe.get("development_score") is not None and not any(
                            point["kind"] == "development" for point in recipe["comparisons"]
                        ):
                            previous = next((p for p in older["record"]["recipe"]["comparisons"]
                                             if p["kind"] == "development"), None)
                            if previous and (pair := comparison("development", previous["candidate"], recipe["development_score"],
                                                               "/selected/result/mean_auc", recipe["source"])):
                                pair["baseline_source"] = previous["source"]
                                recipe["comparisons"].append(pair)
            if valid_sha(current):
                recipes.setdefault(current, {"record": record, "group": group})
            for item in recipe["comparisons"]:
                # Match only an explicit lineage with a comparable baseline. Indeterminate lineage stays isolated.
                lane = group or ident
                parent = recipes.get(record.get("parent"))
                if parent:
                    baseline = next((p["candidate"] for p in parent["record"]["recipe"]["comparisons"]
                                     if p["kind"] == item["kind"]), None)
                    if not auc(baseline) or abs(baseline - item["baseline"]) > 1e-9:
                        lane = ident
                receipts = [c for c in record["eval"].get("checks", [])
                            if c.get("pointer") == item["source"].get("pointer") and c.get("status") == "partial"]
                check = next(iter(receipts), None)
                groups[(lane, item["kind"])].append({
                    **item, "label": recipe.get("name"), "revision": ident, "stopped": recipe.get("stopped", False),
                    "support": {"label":"平台核對彙總算術", "href":paper_url(ident, tab="published-evaluation"),
                                "receipt":check["id"]} if check else None})
        for scoped, kind, item in typed_comparisons(record["eval"].get("checks", []),
                                                      paper_url(ident, tab="published-evaluation")):
            groups[(scoped, kind)].append({**item, "label": record["paper"]["title"], "revision": ident})
    labels = {"holdout": "Holdout", "development": "開發集 · 逐折平均",
              "pooled_oof": "平台核驗 · 合併 OOF", "mean_fold": "平台核驗 · 逐折平均"}
    return [{"kind": kind, "label": labels[kind], "items": rows, "protocol": (
        "固定配方系譜下的作者配對結果" if all(i["source"]["origin"] == "author" for i in rows)
        else "同一可信資料身分及評估協定")} for (_, kind), rows in groups.items()]


def record_projection(store, record, records, recipes, supplements):
    ident, paper = record["id"], record["paper"]
    checks = record["eval"].get("checks", []) + record.get("supplemental_checks", [])
    judging = status(record)
    pieces = []
    for change in paper.get("changes", []):
        scope = change.get("solution")
        if not scope:
            continue
        solution = store.solutions.get(scope["solution_id"], str(scope["solution_revision"]))
        piece = next((p for p in (solution or {}).get("pieces", [])
                      if p["id"] == change["piece_id"] and p["revision"] == change["piece_revision"]), None)
        if piece:
            url = "/?view=memory&solution=" + scope["solution_id"] + "&revision=" + str(scope["solution_revision"])
            pieces.append({"id": piece["id"], "title": piece["title"], "action": change["action"],
                           "detail": change["description"], "href": url + "&piece=" + piece["id"],
                           "source": source(ident, "作者申報知識改動", tab="knowledge")})
    official_note = next((
        "作者未指定官方候選" if c.get("status") == "not_applicable" else
        "有官方收據" if (c.get("official") or {}).get("id") else "尚未取得官方收據"
        for c in checks if c.get("kind") == "kaggle"), None)
    claims = [{"id": c["id"], "title": short_span(c["statement"], 150), "state": claim_state(checks, c["id"]),
               "accepted": c["id"] in judging["accepted"], "source": source(ident, "作者主張", claim=c["id"])}
              for c in paper["claims"]]
    recipe = record["recipe"]
    item = {"id": ident, "title": paper["title"], "mode": record["mode"], "href": paper_url(ident),
            "text": record["static"]["narrative"], "status": judging, "pieces": pieces,
            "official_note": official_note, "contrasts": record["static"].get("contrasts", []),
            "edges": relationships(record, records, recipes), "claims": claims,
            "recipe": {k:recipe[k] for k in ("name","models","criterion","recipe_pointer","source",
                       "old_count","diagnostic","tabm_auc","stopped") if k in recipe} if recipe else record["static"].get("reported")}
    if extra := supplements.get(ident):
        item["supplement"] = extra
    return item


def progress(store, account):
    records = visible_records(store, account)
    registry = resource_registry(store.directory)
    recipes = {}
    comparisons = local_marks(records, recipes)
    official = official_marks(store, records, registry)
    supplements = {}
    for thread in registry.get("progress_curation", {}).get("topics", []):
        for step in thread.get("steps", []):
            proof = step.get("supplement", {})
            if step.get("revision") in records and proof.get("method") == "development pooled OOF" and (
                auc(proof.get("baseline")) and auc(proof.get("candidate")) and type(proof.get("rows")) is int
            ):
                supplements[step["revision"]] = {**proof, "scope": "隔離重算 · 合併 OOF",
                   "source": source(step["revision"], "原研究及原評估", tab="published-evaluation")}
    items = [record_projection(store, r, records, recipes, supplements) for r in records.values()]
    scheme = store.solutions.get("home-aloan", "1") or {}
    champion = next((x["value"] for x in scheme.get("results", []) if x.get("rank") == 1 and
                     x.get("metric") == "ROC-AUC" and auc(x["value"])), None)
    brief = material("home-credit-brief")
    return {"version": VERSION, "challenge": {"title": scheme.get("competition", brief["title"]), "description": brief["goal"],
            "champion": champion, "href":"/?view=memory&solution=home-aloan&revision=1"},
            "official": official, "comparisons": comparisons, "research": items}
