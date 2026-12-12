"""Load the versioned human Solution catalog for local reading."""
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

CATALOG = Path(__file__).resolve().parents[1] / "config" / "memory" / "v0.2.1"
CATALOG_FORMAT = "m.solution_catalog.v1"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def unique_ids(records):
    ids = [entry["id"] for entry in records]
    if len(ids) != len(set(ids)) or any(not isinstance(value, str) or not value for value in ids):
        raise ValueError("Catalog records must have distinct, non-empty IDs")
    return set(ids)


def check_solution(solution, solution_id, revision):
    if solution["ref"] != {"solution_id": solution_id, "revision": revision}:
        raise ValueError("Solution identity does not match the catalog version")
    stages = unique_ids(solution["stages"])
    pieces = unique_ids(solution["pieces"])
    sources = unique_ids(solution["sources"])
    for source in solution["sources"]:
        url = urlsplit(source["url"])
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            raise ValueError("Solution sources must be HTTPS document links")
    for piece in solution["pieces"]:
        if piece["stage_id"] is not None and piece["stage_id"] not in stages:
            raise ValueError(f'Unknown stage for {piece["id"]}')
        if type(piece["revision"]) is not int or piece["revision"] < 1:
            raise ValueError(f'Missing piece revision for {piece["id"]}')
        evidence = piece["evidence"]
        unique_ids(evidence)
        if not set(piece["sources"]) <= sources or any(item["source"] not in piece["sources"] for item in evidence):
            raise ValueError(f'Unknown evidence source for {piece["id"]}')
    for edge in solution["edges"]:
        if {edge["from"], edge["to"]} - pieces or edge["from"] == edge["to"]:
            raise ValueError("An edge must connect two pieces in this solution version")
        if edge["kind"] not in {"input", "optional", "validation"}:
            raise ValueError("Unknown piece relationship")
    for result in solution["results"]:
        if result["evidence"] not in sources:
            raise ValueError("Unknown solution result source")


class SolutionCatalog:
    def __init__(self, root=CATALOG):
        root = Path(root)
        catalog = read(root / "catalog.json")
        if catalog["format"] != CATALOG_FORMAT:
            raise ValueError("Unknown human Solution catalog format")
        self.version = catalog["m_version"]
        self._solutions = {}
        self.index = {"format": CATALOG_FORMAT, "m_version": self.version, "solutions": []}
        seen = set()
        for entry in catalog["entries"]:
            solution_id = entry["solution_id"]
            current = entry["revision"]
            available = entry["available_revisions"]
            if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", solution_id) or solution_id in seen:
                raise ValueError("Invalid or duplicate human Solution ID")
            if current not in available or len(set(available)) != len(available):
                raise ValueError("Current Solution revision must be listed once")
            seen.add(solution_id)
            for revision in available:
                if type(revision) is not int or revision < 1:
                    raise ValueError("Invalid Solution revision")
                solution = read(root / "solutions" / solution_id / f"{revision}.json")
                check_solution(solution, solution_id, revision)
                self._solutions[solution_id, str(revision)] = solution
            solution = self.get(solution_id, str(current))
            card = {key: solution[key] for key in ("ref", "title", "competition", "year", "summary", "stages")}
            card["result"] = next(iter(solution["results"]), None)
            card["pieces"] = [{key: piece[key] for key in ("id", "stage_id")} for piece in solution["pieces"]]
            self.index["solutions"].append(card)

    def get(self, solution_id, revision):
        return self._solutions.get((solution_id, revision))
