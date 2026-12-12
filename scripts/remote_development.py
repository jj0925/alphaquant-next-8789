"""Development-only files with separate human and Agent distribution approvals."""
import json
import re

from research_verification import digest_file

KINDS = {"development-matrix", "development-labels", "development-ids", "development-fold",
         "development-oof", "development-model", "recipe", "evaluation-protocol"}
NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,100}", re.ASCII)
SHA = re.compile(r"[a-f0-9]{64}", re.ASCII)
REVISION = re.compile(r"[a-f0-9]{32}", re.ASCII)
ARTIFACT = re.compile(r"[A-Za-z0-9._-]{1,80}", re.ASCII)
FILENAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}", re.ASCII)
FIELDS = {"id", "version", "name", "kind", "bytes", "sha256", "scope", "rights_ref", "members"}


def release_catalog(directory, username, source_lookup=None):
    root = directory / "remote-development"
    source = root / "manifest.json"
    if not source.is_file():
        return root, []
    try:
        if source.stat().st_size > 256 * 1024:
            raise ValueError()
        manifest = json.loads(source.read_bytes())
        entries = manifest["files"]
        if manifest["version"] != 1 or not isinstance(entries, list) or len(entries) > 100:
            raise ValueError()
        used = set()
        visible = []
        for item in entries:
            if not isinstance(item, dict) or not FIELDS <= item.keys() <= FIELDS | {"agent_release", "solution", "source"}:
                raise ValueError()
            if (not all(isinstance(item[k], str) and NAME.fullmatch(item[k]) for k in ("id", "version"))
                    or not isinstance(item["name"], str) or not FILENAME.fullmatch(item["name"])):
                raise ValueError()
            identity = (item["id"], item["version"])
            if identity in used or item["kind"] not in KINDS or item["scope"] != "development-only":
                raise ValueError()
            used.add(identity)
            if (not isinstance(item["sha256"], str) or not SHA.fullmatch(item["sha256"])
                    or type(item["bytes"]) is not int or not 0 < item["bytes"] <= 4 * 2**30
                    or not isinstance(item["rights_ref"], str) or not 1 <= len(item["rights_ref"].strip()) <= 160):
                raise ValueError()
            members = item["members"]
            if not isinstance(members, list) or not members or any(
                not isinstance(name, str) or (name != "*" and not NAME.fullmatch(name)) for name in members
            ) or ("*" in members and members != ["*"]):
                raise ValueError()
            release = item.get("agent_release")
            solution = item.get("solution")
            if "agent_release" in item or "solution" in item:
                if (members != ["*"] or not isinstance(release, str) or not NAME.fullmatch(release)
                        or not isinstance(solution, dict) or set(solution) != {"solution_id", "solution_revision"}
                        or not isinstance(solution["solution_id"], str) or not NAME.fullmatch(solution["solution_id"])
                        or type(solution["solution_revision"]) is not int or solution["solution_revision"] < 1):
                    raise ValueError()
            if "*" not in members and username not in members:
                continue
            if "source" in item:
                reference = item["source"]
                if (not release or not isinstance(reference, dict)
                        or not {"revision", "artifact"} <= reference.keys() <= {"revision", "artifact", "derived"}
                        or type(reference.get("derived", False)) is not bool
                        or not isinstance(reference["revision"], str) or not REVISION.fullmatch(reference["revision"])
                        or not isinstance(reference["artifact"], str) or not ARTIFACT.fullmatch(reference["artifact"])):
                    raise ValueError()
                provenance = source_lookup(item) if source_lookup else None
                if provenance is None:
                    continue
                item = {**item, "source": provenance}
            path = payload(root, item)
            if path.is_file() and path.stat().st_size == item["bytes"]:
                visible.append({k: v for k, v in item.items() if k not in {"members", "rights_ref"}})
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        raise RuntimeError("開發資源清單目前無法驗證。") from None
    return root, visible


def catalog(directory, username, source_lookup=None):
    root, entries = release_catalog(directory, username, source_lookup)
    return root, [public_entry(item) for item in entries]


def public_entry(item):
    return {key: item[key] for key in ("id", "version", "name", "kind", "bytes", "sha256", "scope", "source") if key in item}


def agent_options(directory, username, source_lookup=None):
    _, entries = release_catalog(directory, username, source_lookup)
    result = {}
    for item in entries:
        if "agent_release" in item:
            result.setdefault(item["agent_release"], []).append(item)
    return result


def pin_release(directory, username, release, refs, source_lookup=None):
    group = agent_options(directory, username, source_lookup).get(release)
    if not group:
        raise LookupError("找不到已核准給 Agent 的開發資源包。")
    if any(not within_solutions(item, refs) for item in group):
        raise ValueError("請授權開發資源包對應的人類方案及版本。")
    return [pin(item) for item in group]


def within_solutions(item, refs):
    return all(ref in refs for ref in item.get("source", {}).get("solutions", [item["solution"]]))


def pin(item):
    value = [item["id"], item["version"], item["sha256"], item["solution"]]
    if "source" in item:
        source = item["source"]
        value.append([source["revision"], source["artifact"], source["submission_sha256"], source.get("derived", False)])
    return value


def payload(root, item):
    source = item.get("source")
    storage = root.parent if source and not source.get("derived") else root
    base = (storage / "blobs").resolve()
    target = (base / item["sha256"]).resolve()
    if not base.is_relative_to(storage.resolve()) or not target.is_relative_to(base):
        raise ValueError("研究資源路徑不符。")
    return target


def get_file(root, entries, identity, version):
    item = next((x for x in entries if (x["id"], x["version"]) == (identity, version)), None)
    if not item:
        raise LookupError("找不到已授權的開發資源。")
    try:
        path = payload(root, item)
        matches = path.stat().st_size == item["bytes"] and digest_file(path) == item["sha256"]
    except (OSError, ValueError):
        raise RuntimeError("發佈版本的檔案目前無法讀取。") from None
    if not matches:
        raise RuntimeError("研究資源與發佈版本不一致。")
    return path, item["name"]
