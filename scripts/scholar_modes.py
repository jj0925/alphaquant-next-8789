"""Versioned mode guidance and a provenance ledger separate from sealed manuscripts."""
import json
from pathlib import Path

DEFAULT = "exploration"
VERSION = "research-mode-guidance.v1"
CORE = "scholar-guidance.v1"
MODES = ("exploration", "verification", "optimization")
CONFIG = Path(__file__).resolve().parents[1] / "config/scholar/external-v1"


def checked(value):
    if value not in MODES:
        raise ValueError("請選擇有效的科研模式。")
    return value


def prompt(version=VERSION):
    if version != VERSION:
        raise ValueError("找不到此版本的科研模式引導。")
    return json.loads((CONFIG / (version + ".json")).read_bytes())


def init_modes(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS grant_research_modes (
            task TEXT PRIMARY KEY REFERENCES grants(id),
            mode TEXT NOT NULL, version TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS submission_research_modes (
            revision TEXT PRIMARY KEY REFERENCES submissions(id),
            mode TEXT NOT NULL, version TEXT, origin TEXT NOT NULL,
            reason TEXT
        );
    """)


def grant_context(db, task):
    row = db.execute("SELECT mode,version FROM grant_research_modes WHERE task=?", (task,)).fetchone()
    return (row["mode"], row["version"]) if row else (DEFAULT, VERSION)


def put_grant(db, task, mode, version):
    db.execute("""INSERT INTO grant_research_modes VALUES (?,?,?)
                  ON CONFLICT(task) DO UPDATE SET mode=excluded.mode,version=excluded.version""",
               (task, mode, version))


def mode_context(mode=DEFAULT, version=None, origin="historical_default"):
    return {"research_mode": mode, "mode_guidance_version": version,
            "core_guidance_version": CORE if version == VERSION else None,
            "research_mode_origin": origin}


def submission_context(db, revision):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='submission_research_modes'").fetchone():
        return None
    row = db.execute("SELECT mode,version,origin FROM submission_research_modes WHERE revision=?", (revision,)).fetchone()
    return mode_context(*row) if row else mode_context()
