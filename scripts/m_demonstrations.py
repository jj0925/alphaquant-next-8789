"""Versioned AI demonstrations linked to their human solution revision."""
import json
from pathlib import Path

from me_memory import sha_file
from scholar_phase01 import ROOT


class Demonstrations:
    def __init__(self, solutions, releases=None, official_receipt=None, development=None):
        self.releases = releases or {}
        self.development = development
        self.demos = {}
        for path in sorted((ROOT / "config/memory/demonstrations").glob("*.json")):
            demo = json.loads(path.read_bytes())
            parent = demo["parent"]
            solution = solutions.get(parent["solution_id"], str(parent["solution_revision"]))
            if solution is None or {p["piece"] for p in demo["pieces"]} != {p["id"] for p in solution["pieces"]}:
                raise ValueError(f"Unknown demonstration parent or incomplete piece mapping: {path.name}")
            resources = {r["id"] for r in demo["resources"]}
            if len(resources) != len(demo["resources"]) or any(
                set(item["upstream"]) - resources for item in demo["resources"]
            ) or any(set(piece["resources"]) - resources for piece in demo["pieces"]):
                raise ValueError(f"Invalid demonstration resource references: {path.name}")
            if official_receipt and demo["id"] == "home-aloan-mother" and official_receipt.is_file():
                receipt = json.loads(official_receipt.read_bytes())
                official = next(metric for metric in demo["metrics"] if metric["scope"] == "official_late_submission")
                if receipt.get("version") == demo["revision"]:
                    official.update({key: receipt[key] for key in ("value", "note", "submission_id", "submitted_at", "score_scope") if key in receipt})
                    if receipt.get("status") == "scored" and receipt.get("public_value") is not None:
                        demo["metrics"].insert(demo["metrics"].index(official), {
                            "label":"Kaggle 晚交 Public", "value":receipt["public_value"],
                            "scope":"official_late_submission_public", "note":"官方 ROC-AUC · #" + receipt["submission_id"],
                        })
                        official["label"] = "Kaggle 晚交 Private"
            self.demos[demo["id"], demo["revision"]] = demo

    def for_solution(self, identity, revision):
        return [self.projection(d) for d in self.demos.values()
                if d["parent"] == {"solution_id": identity, "solution_revision": revision}]

    def projection(self, demo, *, local=False):
        release = self.releases.get(demo["id"])
        return {**demo, "resources": [
            {**{k: v for k, v in r.items() if k != "path"},
             "available": bool(local and ((release and r["access"] == "local" and (release / r["path"]).is_file())
                  or (self.development and r["access"] == "local-development" and (self.development / r["path"]).is_file())))}
            for r in demo["resources"]
        ]}

    def resource(self, demo_id, revision, resource_id):
        demo = self.demos.get((demo_id, revision))
        root = self.releases.get(demo_id)
        if not demo:
            raise LookupError("此版本的資源尚未配置。")
        item = next((r for r in demo["resources"] if r["id"] == resource_id), None)
        if not item:
            raise LookupError("找不到此資源。")
        if item["access"] == "local-development":
            root = self.development
        elif item["access"] != "local":
            raise PermissionError("此產物需要另行確認資料授權。")
        if not root:
            raise LookupError("此版本的資源尚未配置。")
        root = root.resolve(strict=True)
        path = (root / item["path"]).resolve()
        max_size = (64 if item["access"] == "local-development" else 1) * 2 ** 20
        if not path.is_relative_to(root) or not path.is_file() or path.stat().st_size > max_size:
            raise LookupError("此版本的資源尚未配置。")
        return path
