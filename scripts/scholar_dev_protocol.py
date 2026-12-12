"""Freeze a development comparison split inside the authorized R2 exploration snapshot."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from build_home_credit import reader
from prepare_r2 import DB, PIN, ROOT, sha
from r2_query import wire

PROTOCOL = "scholar-home-credit-development.v1"
SPLIT_SEED = "alphaquant-home-credit-development-v1"
PRIVATE = ROOT / "data/scholar-deep-private"


def digest(value):
    return hashlib.sha256(wire(value).encode("utf-8")).hexdigest()


def partition(labels):
    by_target = defaultdict(list)
    seen = set()
    for applicant, label in labels:
        if applicant in seen or type(label) is not int or label not in (0, 1):
            raise ValueError("invalid applicant labels in development source")
        seen.add(applicant)
        order = hashlib.sha256(f"{SPLIT_SEED}:{applicant}".encode("ascii")).digest()
        by_target[label].append((order, applicant))
    if set(by_target) != {0, 1} or any(len(group) < 5 for group in by_target.values()):
        raise ValueError("development source needs both classes and five applicants per class")

    train, dev = [], []
    counts = {"train": {}, "dev": {}}
    for label, group in sorted(by_target.items()):
        ordered = [applicant for _, applicant in sorted(group)]
        size = len(ordered) // 5
        dev.extend(ordered[:size])
        train.extend(ordered[size:])
        counts["dev"][str(label)] = size
        counts["train"][str(label)] = len(ordered) - size
    return {"train": sorted(train), "dev": sorted(dev)}, counts


def build_protocol(db=DB):
    if sha(db) != PIN["db"]:
        raise ValueError("unexpected exploration snapshot for development")
    with reader(db) as conn:
        labels = conn.execute('SELECT "SK_ID_CURR", "TARGET" FROM "application_train"').fetchall()
    members, class_counts = partition(labels)
    receipt = {"protocol": PROTOCOL, "source_snapshot": "r21-v1",
               "source_sha256": PIN["db"], "unit": "SK_ID_CURR",
               "partition_rule": "within each observed TARGET class, first floor(n/5) by SHA-256(seed:id) are dev",
               "split_seed": SPLIT_SEED, "members_sha256": digest(members),
               "counts": {role: len(ids) for role, ids in members.items()},
               "label_counts": class_counts,
               "metric": {"name": "ROC-AUC", "positive_label": 1, "ties": "half credit"}}
    return {"receipt": receipt, "members": members}


def freeze(folder=PRIVATE):
    package = build_protocol()
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / "development-protocol.json"
    # A changed source or protocol gets a new explicit version instead of overwriting membership.
    if output.exists():
        if json.loads(output.read_bytes()) != package:
            raise ValueError("existing development protocol differs")
    else:
        with TemporaryDirectory(dir=folder) as staging:
            ready = Path(staging) / output.name
            ready.write_text(wire(package) + "\n", encoding="utf-8")
            ready.rename(output)
    return package["receipt"]


if __name__ == "__main__":
    print(wire(freeze()))
