"""Run Scholar's original offline regression against pinned local inputs and scratch writes."""

import argparse
from contextlib import ExitStack
import importlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from me_web import copy_review_databases
from prepare_r2 import PIN, sha, verify_bundle
from me_baseline import read_json
import r2_session
from scholar_phase01 import ROOT, Workspace


MODULES = (
    "audit_scholar_phase01", "audit_scholar_slice01", "audit_scholar_slice11", "audit_scholar_slice12",
    "audit_scholar_goal_author", "audit_scholar_goal_context", "audit_scholar_goal_evidence",
    "audit_scholar_goal_runtime",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream_root", type=Path)
    args = parser.parse_args()
    upstream = args.upstream_root
    env = upstream / "data/environments/home-credit"
    snap = upstream / "data/r21-v1"
    db = snap / "explore/home_credit.duckdb"
    verify_bundle(env, read_json(env / "environment.json"))
    if sha(db) != PIN["db"] or sha(snap / "operator/manifest.json") != PIN["manifest"]:
        raise ValueError("Historical input snapshot does not match the acceptance seal")
    old = upstream / "runs/scholar-slice11"
    old12 = upstream / "runs/scholar-slice12"
    scratch_root = ROOT / "runs/me"
    scratch_root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="regression-", dir=scratch_root) as directory, ExitStack() as settings:
        scratch = Path(directory)
        previous = scratch / "prior-slice11"
        previous.mkdir()
        copy_review_databases(old, previous)
        for name in ("model-replay.json", "draft-history.json", "revision-v0.2.1.json"):
            (previous / name).write_bytes((old / name).read_bytes())
        settings.enter_context(patch.object(Workspace.__init__, "__defaults__", (env,)))
        settings.enter_context(patch.object(r2_session, "DB", db))
        suite = unittest.TestSuite()
        for name in MODULES:
            module = importlib.import_module(name)
            for symbol, value in {
                "DB": db, "SNAP": snap, "RUN": scratch / "phase1", "OLD": previous,
                "RETRY": old12 / "acceptance-retry",
            }.items():
                if hasattr(module, symbol):
                    settings.enter_context(patch.object(module, symbol, value))
            if hasattr(module, "PRIVATE"):
                folder = old12 if name == "audit_scholar_goal_evidence" else scratch / name
                if folder != old12:
                    folder.mkdir(exist_ok=True)
                settings.enter_context(patch.object(module, "PRIVATE", folder))
            suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(module))
        result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)


if __name__ == "__main__":
    main()
