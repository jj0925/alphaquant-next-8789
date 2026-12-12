"""Permission-filtered research lineage from sealed manuscripts and reviewed annotations."""
from collections import defaultdict
from functools import lru_cache
import math
import json
from pathlib import Path
import re

from h_progress import local_marks, official_marks, paper_url, relationships, status, visible_records
from research_verification import digest_file, resource_registry

VERSION = "research-evolution.v1"
ANNOTATIONS = Path(__file__).resolve().parents[1] / "config/memory/evolution-reviewed.v1.json"
TYPES = {
    "citation": "引用", "authorization": "資源授權", "acquisition": "實際取得",
    "reuse": "實際使用", "change": "方法改動", "verification": "結果核驗",
    "revision": "正式修訂", "recipe": "配方承接",
}
DEPENDENCIES = {"reuse", "change", "revision", "recipe"}


def annotations(path):
    try:
        if path.stat().st_size > 512 * 1024:
            return []
        doc = json.loads(path.read_bytes())
        return doc["entries"] if doc["version"] == 1 and isinstance(doc["entries"], list) else []
    except (OSError, ValueError, KeyError, TypeError):
        return []


@lru_cache(maxsize=128)
def checked_blob(path, size, modified, changed, sha):
    return digest_file(path) == sha


def location(pin, records, blobs):
    if not isinstance(pin, dict):
        return None
    revision = pin.get("revision")
    if not isinstance(revision, str):
        return None
    record = records.get(revision)
    if not record or pin.get("srp_sha256") != record["digest"]:
        return None
    paper = record["paper"]
    aid, sha = pin.get("artifact"), pin.get("sha256")
    asset = next((a for a in paper["artifacts"] if a["id"] == aid and a["sha256"] == sha), None)
    if aid:
        if not asset:
            return None
        path = blobs / sha
        try:
            stat = path.stat()
            if stat.st_size != asset["bytes"] or not checked_blob(path, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, sha):
                return None
        except OSError:
            return None
    claim = pin.get("claim")
    if claim and not any(c["id"] == claim for c in paper["claims"]):
        return None
    label = "查看原研究" if not asset else asset["name"]
    member = pin.get("location")
    if isinstance(member, str) and member:
        label += " · " + member[:160]
    return {"label": label, "href": paper_url(revision, claim=claim, tab="materials" if asset else None)}


def display_text(row, key, limit):
    value = row.get(key)
    return value.strip()[:limit] if isinstance(value, str) and value.strip() else None


def visual_description(value):
    if not isinstance(value, dict):
        return None
    if value.get("type") == "comparison":
        before, after = (display_text(value, key, 120) for key in ("before", "after"))
        return {"type": "comparison", "before": before, "after": after} if before and after else None
    if value.get("type") != "blend" or not isinstance(value.get("parts"), list) or len(value["parts"]) != 2:
        return None
    parts = []
    for part in value["parts"]:
        if not isinstance(part, dict):
            return None
        name, weight = display_text(part, "label", 44), part.get("weight")
        if not name or type(weight) not in (int, float) or not 0 < weight < 100:
            return None
        parts.append({"label": name, "weight": weight})
    return {"type": "blend", "parts": parts} if math.isclose(sum(p["weight"] for p in parts), 100) else None


def research_evolution(store, account):
    records = visible_records(store, account)
    recipes = {}
    local_marks(records, recipes)
    registry = resource_registry(store.directory)
    official = official_marks(store, records, registry).get("home-credit-default-risk", [])
    marks = {}
    for mark in official:
        ident = mark.get("revision")
        if ident not in records or mark["private"] is None:
            continue
        record = records[ident]
        receipt = mark.get("source", {}).get("receipt")
        if receipt and not any(check["id"] == receipt and check["status"] in {"confirmed", "partial"}
                               for check in record["eval"].get("checks", []) + record["supplemental_checks"]):
            continue
        if ident not in marks or mark["private"] > marks[ident]["private"]:
            marks[ident] = {key: mark[key] for key in ("private", "public", "href", "id")}
    pairs = defaultdict(list)
    brief = {}
    annotations_rows = {row.get("id"): row for path in (ANNOTATIONS, store.directory / "evolution-reviewed.v1.json")
                        for row in annotations(path) if isinstance(row, dict) and isinstance(row.get("id"), str)}
    for row in annotations_rows.values():
        pins = row.get("evidence", [])
        if row.get("state") != "reviewed" or not isinstance(pins, list) or not pins:
            continue
        locators = [location(pin, records, store.blobs) for pin in pins]
        if not all(locators):
            continue
        parents = {pin["revision"] for pin in pins}
        child, parent = row.get("node"), row.get("parent")
        if not isinstance(child, str) or child not in parents:
            continue
        summary = row.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            continue
        if parent is None:
            brief[child] = {"summary": summary[:900], "sources": locators,
                            **{key: display_text(row, key, limit) for key, limit in (
                                ("label", 35), ("action", 60), ("finding", 65), ("handoff", 220))}}
        elif isinstance(parent, str) and parent in parents and records[parent]["at"] < records[child]["at"]:
            kind = row.get("kind")
            if isinstance(kind, str) and kind in TYPES:
                pairs[parent, child].append({"kind": kind, "label": TYPES[kind], "summary": summary[:900],
                                             "sources": locators, "reviewed": True,
                                             "caption": display_text(row, "caption", 32),
                                             "visual": visual_description(row.get("visual"))})
    auto_types = {"正式修訂版本": "revision", "配方延續": "recipe", "作者提出修正": "citation", "引用前序研究": "citation"}
    for child, record in records.items():
        for relation in relationships(record, records, recipes):
            kind = auto_types[relation["kind"]]
            summary = {"revision": "平台封存的前版與修訂關係。",
                       "recipe": "前序配方雜湊與評估協定相符。", "citation": relation["kind"]}[kind]
            pairs[relation["id"], child].append({"kind": kind, "label": TYPES[kind], "summary": summary,
                                                "sources": [relation["source"]]})
        for ref in record["paper"].get("references", []):
            # Some authors cite a platform revision by identifier without the platform name.
            ids = set(re.findall(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])", ref.get("source", "")))
            if len(ids) != 1:
                continue
            parent = ids.pop()
            if parent in records and records[parent]["at"] < record["at"] and not any(
                    item["kind"] == "citation" for item in pairs[parent, child]):
                pairs[parent, child].append({"kind": "citation", "label": TYPES["citation"], "summary": ref["title"][:200],
                                             "sources": [{"label": "作者引用", "href": paper_url(child, tab="materials")}]})

    # Match the existing paper detail rule for who may see the operating account.
    with store.connect() as db:
        operators = dict(db.execute("SELECT id,owner FROM grants")) if records else {}
    nodes = []
    for ident, record in records.items():
        paper = record["paper"]
        assessments = status(record)
        nodes.append({"id": ident, "title": paper["title"], "href": paper_url(ident), "status": record["state"],
                      "subject": paper.get("area"),
                      "at": record["at"], "mode": record["mode"], "official": marks.get(ident),
                      "operator": operators.get(record["task"]) if account.role == "admin" or
                                  operators.get(record["task"]) == account.username else None,
                      "narrative": record["static"]["narrative"], "annotation": brief.get(ident),
                      "evidence": {"verification": assessments["verification_types"],
                                   "governance": assessments["governance"], "suggestion": assessments["suggestion"],
                                   "href": assessments["href"]},
                      "outcome": "依停止規則停下" if (record["recipe"] or {}).get("stopped") else None,
                      "solutions": [{**ref, "title": solution["title"]} for ref in paper["solutions"]
                                    if (solution := store.solutions.get(ref["solution_id"], str(ref["solution_revision"])))],
                      "artifacts": len(paper["artifacts"])})
    edges = [{"from": parent, "to": child, "details": items,
              "dependency": any(d["kind"] in DEPENDENCIES for d in items),
              "confirmedUse": any(d["kind"] == "reuse" and d.get("reviewed") for d in items)}
             for (parent, child), items in pairs.items() if items]
    best = max(marks, default=None, key=lambda ident: marks[ident]["private"])
    return {"version": VERSION, "nodes": nodes, "edges": edges, "best": best}
