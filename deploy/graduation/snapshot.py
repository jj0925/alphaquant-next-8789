"""Consistent SQLite copies, immutable content archive and explicit verification."""
import hashlib
import json
import os
import shutil
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

root, dest = [Path(x).resolve() for x in sys.argv[1:]]
if root == dest or dest.is_relative_to(root):
    raise ValueError("Store backups outside the runtime")
os.umask(0o077)
stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
stage = dest / (stamp + ".partial")
stage.mkdir(parents=True)
manifest = {}


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


for rel in ("accounts/h-accounts.sqlite3", "data/exchange.sqlite3"):
    target = stage / rel
    target.parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect((root / rel).as_uri() + "?mode=ro", uri=True)) as live, closing(sqlite3.connect(target)) as copy:
        live.backup(copy)
        if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or list(copy.execute("PRAGMA foreign_key_check")):
            raise ValueError(rel)
        if rel.startswith("data/"):
            expected = dict(copy.execute("SELECT digest,size FROM uploads"))
    manifest[rel] = digest(target)

objects = dest / "objects"
objects.mkdir(exist_ok=True)
for folder in ("data","development","trusted","mother","ledger","official-score.json","sample_submission.csv"):
    path = root / folder
    for p in (path.rglob("*") if path.is_dir() else [path]):
        if not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(root) or ".sqlite3" in p.name or p.suffix in (".part", ".tmp"):
            continue
        key = p.relative_to(root).as_posix()
        h = digest(p)
        obj = objects / h
        if not obj.exists():
            tmp = stage / (h + ".tmp")
            shutil.copyfile(p, tmp)
            if digest(tmp) != h:
                raise ValueError("Concurrent change: " + key)
            tmp.replace(obj)
        if obj.is_symlink() or digest(obj) != h:
            raise ValueError(key)
        manifest[key] = h
for h, size in expected.items():
    if manifest.get("data/blobs/" + h) != h or (objects / h).stat().st_size != size:
        raise ValueError("Broken attachment reference")
(stage / "manifest.json").write_text(json.dumps(manifest, sort_keys=True), encoding="utf8")
stage.rename(dest / stamp)
print(stamp, len(manifest), "verified entries")
