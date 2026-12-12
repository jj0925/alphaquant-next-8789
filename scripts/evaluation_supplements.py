"""Append independently computed receipts alongside the original review."""
from hashlib import sha256
import json
import os
import re
from tempfile import NamedTemporaryFile

from research_verification import read_json
from scholar_external import canonical, utc


KINDS = {"paired_auc", "kaggle_history"}


def receipt_directory(directory, revision):
    if not re.fullmatch("[0-9a-f]{32}", revision):
        raise ValueError("Invalid revision.")
    return directory / "evaluations" / revision / "supplemental"


def save(directory, revision, paper_digest, checks):
    target = receipt_directory(directory, revision)
    target.mkdir(parents=True, exist_ok=True)
    data = {"revision": revision, "srp_sha256": paper_digest, "checks": checks}
    identity = sha256(canonical(data).encode()).hexdigest()
    destination = target / (identity + ".json")
    body = canonical({**data, "finished": utc()}).encode()
    with NamedTemporaryFile(dir=target, suffix=".tmp", delete=False) as stream:
        stream.write(body)
        temporary = stream.name
    try:
        try:
            os.link(temporary, destination)
        except FileExistsError:
            pass
    finally:
        os.unlink(temporary)
    return identity


def load(directory, revision, paper_digest, paper):
    artifacts = {item["id"]: item["sha256"] for item in paper["artifacts"]}
    claims = {item["id"] for item in paper["claims"]}
    checks = []
    for path in sorted(receipt_directory(directory, revision).glob("*.json")):
        try:
            receipt = read_json(path)
            core = {key: receipt[key] for key in ("revision", "srp_sha256", "checks")}
            if (receipt["revision"] != revision or receipt["srp_sha256"] != paper_digest or
                    sha256(canonical(core).encode()).hexdigest() != path.stem):
                continue
            for index, check in enumerate(receipt["checks"], 1):
                if (check["kind"] in KINDS and check["claim"] in claims and
                        check["sha256"] == artifacts.get(check["artifact"])):
                    checks.append({**check, "id": f"supplement:{path.stem}:{index}",
                                   "supplemental_at": receipt["finished"]})
        except (OSError, ValueError, TypeError, KeyError, OverflowError, AttributeError):
            continue
    return checks
