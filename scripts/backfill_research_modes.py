"""Add operator-reviewed mode labels without altering any sealed SRP or evaluation."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from scholar_modes import checked, init_modes


def backfill(path, labels):
    with closing(sqlite3.connect(path.resolve(strict=True))) as db:
        db.execute("PRAGMA foreign_keys=ON")
        init_modes(db)
        with db:
            db.execute("BEGIN IMMEDIATE")
            for revision, item in labels.items():
                mode = checked(item["mode"])
                reason = item["reason"]
                if not reason.strip() or not db.execute("SELECT 1 FROM submissions WHERE id=?", (revision,)).fetchone():
                    raise ValueError("Each label needs an existing submission and a reason.")
                prior = db.execute("SELECT mode,origin,reason FROM submission_research_modes WHERE revision=?",
                                   (revision,)).fetchone()
                if prior and prior != (mode, "historical", reason):
                    raise ValueError("An existing mode assignment must be preserved.")
                if not prior:
                    db.execute("INSERT INTO submission_research_modes VALUES (?,?,NULL,'historical',?)",
                               (revision, mode, reason))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--data", required=True, type=Path)
    cli.add_argument("--labels", required=True, type=Path)
    args = cli.parse_args()
    marker = json.loads((args.data / "research-environment.json").read_bytes())
    if marker != {"environment": "alphaquant.formal.v1"}:
        cli.error("Use a formal environment.")
    entries = json.loads(args.labels.read_bytes())
    backfill(args.data / "exchange.sqlite3", entries)
    print(f"Historical mode labels verified: {len(entries)}")


if __name__ == "__main__":
    main()
