"""Reversible research visibility for the loopback H reader and live Memory lookup."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3


# The original eight and the five sealed deep sessions from the 2026-11-27 handoff.
INITIAL_TRASH = frozenset("""
7e08e9425720406288da24b4506f69e5 c270b9da4230409686252f1c92866695
fc801cf9b0a84d289a82eb526e35d424 72fd7439b58d4dc68945f2abb74f17b8
8733ff64ec1b430990fce6a7195837be 9497f34e7ccb4185b4868ed31ed8d384
9157e42e2baf47509d61cdf0d17e74a2 338e7311db094b53aea58b091c61d3ac
6b12a48e626542a68de49c0655043072 a4caaa54cec34f0caee6b6eb63fdc188
8eed4acde0604ac9a3d7d696638710de 478b3693459341ff8d1cfbde95079c0e
c2dc29ff099c45318f6e798f4c895521
""".split())
LEDGER_NAME = "h-visibility.sqlite3"


class ResearchVisibility:
    def __init__(self, path):
        self.path = Path(path)

    @staticmethod
    def _record(db, submission, trashed, actor, reason):
        db.execute("INSERT INTO visibility (submission,trashed,actor,reason,created) VALUES (?,?,?,?,?)",
                   (submission, trashed, actor, reason, datetime.now(timezone.utc).isoformat()))

    def initialize(self, revisions):
        if not INITIAL_TRASH <= revisions.keys():
            raise ValueError("The historical H seed is missing a sealed submission")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS revisions (submission TEXT NOT NULL, sha256 TEXT NOT NULL,
                    PRIMARY KEY (submission, sha256));
                CREATE TABLE IF NOT EXISTS visibility (
                    seq INTEGER PRIMARY KEY, submission TEXT NOT NULL, trashed INTEGER NOT NULL,
                    actor TEXT NOT NULL, reason TEXT NOT NULL, created TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS visibility_latest ON visibility (submission, seq DESC);
            """)
            db.execute("BEGIN IMMEDIATE")
            db.executemany("INSERT OR IGNORE INTO revisions VALUES (?,?)", sorted(revisions.items()))
            for submission in sorted(INITIAL_TRASH):
                if not db.execute("SELECT 1 FROM visibility WHERE submission=?", (submission,)).fetchone():
                    self._record(db, submission, True, "H v0.2.3 handoff", "historical_default")

    def _connect(self, mode):
        return sqlite3.connect(self.path.resolve(strict=True).as_uri() + "?mode=" + mode, uri=True, timeout=10)

    def set_trashed(self, submission, trashed, actor):
        with closing(self._connect("rw")) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM revisions WHERE submission=?", (submission,)).fetchone():
                raise ValueError("Unknown submission")
            row = db.execute("SELECT trashed FROM visibility WHERE submission=? ORDER BY seq DESC LIMIT 1",
                             (submission,)).fetchone()
            if bool(row and row[0]) != trashed:
                self._record(db, submission, trashed, actor, "move_to_trash" if trashed else "restore")
        return {"submission_id": submission, "trashed": trashed}

    def hidden(self):
        with closing(self._connect("ro")) as db:
            rows = db.execute("""
                SELECT r.submission, r.sha256 FROM revisions r JOIN visibility v
                ON v.seq = (SELECT max(seq) FROM visibility WHERE submission=r.submission)
                WHERE v.trashed=1
            """).fetchall()
        return frozenset(s for s, _ in rows), frozenset(h for _, h in rows)

    def source_filter(self):
        submissions, digests = self.hidden()
        return lambda source: (source.get("submission_id") not in submissions
                               and source.get("sha256") not in digests)

