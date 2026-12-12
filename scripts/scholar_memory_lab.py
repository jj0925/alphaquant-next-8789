"""Session-scoped knowledge from an explicitly frozen M projection."""
import json
from contextlib import closing
from pathlib import Path

from h_visibility import LEDGER_NAME
from m_solution_catalog import CATALOG, SolutionCatalog
from me_evidence import readonly
from me_governance import Governance
from me_memory import digest, json_bytes, load_snapshot
from scholar_phase01 import ROOT
import sqlite3


ID = {"type": "string", "minLength": 1, "maxLength": 80}
REF = {"solution_id": ID, "solution_revision": {"type": "integer", "minimum": 1}}
TOOLS = {
    "memory_catalog": ("List authorized human solutions and pinned versions.", {}),
    "memory_open": ("Select a solution and read architecture, evidence limits and optional guide.", REF),
    "memory_read": ("Read up to three specific pieces of a selected solution.", {
        **REF, "piece_ids": {"type": "array", "items": ID, "minItems": 1, "maxItems": 3, "uniqueItems": True}}),
    "memory_search": ("Find previously admitted AI knowledge about a selected solution.", {
        **REF, "query": {"type": "string", "minLength": 1, "maxLength": 200}}),
}
MATERIAL = ("id", "revision", "title", "stage_id", "summary", "original", "reference",
            "reconstruction", "limitation", "inputs", "outputs", "formula", "evidence", "sources")


def knowledge_package(grant, catalog_root=CATALOG):
    catalog = SolutionCatalog(catalog_root)
    solutions = []
    for ref in grant["versions"]:
        identity, version = ref["solution_id"], ref["solution_revision"]
        source = catalog.get(identity, str(version))
        if not source:
            raise ValueError("Authorized Solution version missing from M")
        guide_path = catalog_root / "guides" / identity / f"{version}.json"
        guide = json.loads(guide_path.read_bytes()) if guide_path.is_file() else None
        if guide is not None:
            if type(guide.get("version")) is not int or guide["version"] < 1:
                raise ValueError("Research guide requires a positive version")
            guide = {**guide, "sha256": digest(json_bytes(guide))}
        solutions.append({
            "ref": ref, "guide": guide,
            **{field: source[field] for field in ("title", "summary", "analysis", "limitation", "stages", "edges")},
            "pieces": [{key: p[key] for key in MATERIAL if key in p} for p in source["pieces"]],
            "sources": [{key: item[key] for key in ("id", "label", "url") if key in item}
                        for item in source["sources"]],
        })
    if not solutions:
        raise ValueError("No human Solution versions were authorized")
    return {"grant": grant, "solutions": solutions}


def freeze_memory(directory, grant_path, governance_path):
    grant = json.loads(grant_path.read_bytes())
    package = knowledge_package(grant)
    governed = load_snapshot(ROOT / grant["governed_snapshot"])
    package["governed_snapshot_id"] = governed["snapshot_id"]
    (directory / "knowledge.json").write_bytes(json_bytes(package))
    (directory / "governed-memory.json").write_bytes(json_bytes(governed))
    for source in (governance_path, governance_path.with_name(LEDGER_NAME)):
        if source.is_file():
            with closing(readonly(source)) as db, closing(sqlite3.connect(directory / source.name)) as copied:
                db.backup(copied)


class MemoryLab:
    def __init__(self, directory):
        package = json.loads((directory / "knowledge.json").read_bytes())
        self.sha256 = digest(json_bytes(package))
        self.solutions = {(s["ref"]["solution_id"], s["ref"]["solution_revision"]): s for s in package["solutions"]}
        self.selected = set()
        self.governed = load_snapshot(directory / "governed-memory.json")
        if self.governed["snapshot_id"] != package["governed_snapshot_id"]:
            raise ValueError("M snapshot mismatch")
        self.ledger = Governance(directory / "governance.sqlite3")

    @staticmethod
    def published_tools():
        return {name: {"description": label, "args_schema": {
            "type": "object", "additionalProperties": False, "required": list(fields), "properties": fields}}
                for name, (label, fields) in TOOLS.items()}

    def lookup(self, name, args, sid):
        if name == "memory_catalog":
            return {"solutions": [{"ref": s["ref"], "title": s["title"], "summary": s["summary"],
                                    "has_guide": s["guide"] is not None} for s in self.solutions.values()]}
        key = (args["solution_id"], args["solution_revision"])
        solution = self.solutions.get(key)
        if solution is None:
            raise ValueError("方案版本未取得當次授權，請查 memory_catalog。")
        if name == "memory_open":
            self.selected.add(key)
            return {**{k:v for k,v in solution.items() if k != "pieces"},
                    "pieces": [{k:p[k] for k in ("id", "revision", "title", "stage_id")} for p in solution["pieces"]]}
        if key not in self.selected:
            raise ValueError("請先使用 memory_open 閱讀這個方案。")
        ref = solution["ref"]
        if name == "memory_search":
            eligible = {unit["id"] for unit in self.governed["units"] if ref in unit.get("solution_refs", [])}
            scope = self.ledger.search(self.governed, args["query"], audience="scholar", consumer=sid,
                                       case_version=self.sha256, eligible_unit_ids=eligible, limit=4)
            return {"ref": ref, **scope}
        pieces = {p["id"]: p for p in solution["pieces"]}
        if any(pid not in pieces for pid in args["piece_ids"]):
            raise ValueError("指定拼圖不在該方案版本。")
        requested = [pieces[pid] for pid in args["piece_ids"]]
        return {"ref":ref, "title":solution["title"], "pieces":requested,
                "sources":[src for src in solution["sources"] if any(src["id"] in p["sources"] for p in requested)]}

    def call(self, journal, name, args, sid, snapshot):
        request = journal.add("call", tool=name, args=args)
        response = {"version":1, "snapshot":snapshot, "tool":name,
                    "source_refs":[f"m-human/{self.sha256}"]}
        try:
            response["data"] = {"memory_sha256":self.sha256, **self.lookup(name, args, sid)}
        except ValueError as exc:
            response["error"] = {"code":"knowledge_request", "message":str(exc)}
        event = journal.add("response", request=request, response=response)
        return {"session_id":sid, "event":event, "response":response}

