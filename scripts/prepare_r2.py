"""Operator command: prepare a versioned offline workspace using the accepted R2.1 database."""
import argparse
import json
import os
import platform
import shutil
import tempfile
from pathlib import Path

import duckdb
from build_home_credit import digest, sources
from build_resource_catalog import SNAP, build
from research_resources import BRIEF, ROOT, respond
from r2_query import query

CSV = Path(r"C:\python_practice\alphaquant-commons\.alphaquant\home-credit-real-20261031\official-csv")
ZIP = Path(r"C:\python_practice\alphaquant-commons\home-credit-default-risk.zip")
DB = SNAP / "explore/home_credit.duckdb"
DEFAULT = ROOT / "data/environments/home-credit"
PIN = {"db":"f93320b288dce0456ed13836e86ce1f22b88b1073686a05540114ee19c193cb2",
       "manifest":"2a59a54abe78f32ff8e118069064315abbc05382b909e433178ecc467b0fd6d7"}


def sha(path):
    with path.open("rb") as f:
        return digest(f)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def versions():
    return {p:sha(ROOT / "scripts" / p) for p in
            ("r2_query.py","research_resources.py","build_resource_catalog.py","build_home_credit.py","prepare_r2.py","r2_session.py")}


def verify_bundle(env, report):
    require(report["status"] == "READY" and report["snapshot"] == "r21-v1", "environment not ready")
    require(report["engine"] == duckdb.__version__ and report["code"] == versions(), "runtime changed; prepare again")
    for name in ("brief.md","catalog.json","R21_DATA_SCOPE.md"):
        require(sha(env/name) == report["artifacts"][name], "resource changed: " + name)


def prepare(env, folder, archive):
    env = env.resolve()
    require(env.is_relative_to(ROOT/"data/environments") and env != ROOT/"data/environments", "use data/environments/<name>")
    env.mkdir(parents=True, exist_ok=True)
    with (env/".lock").open("a+b") as lock:
        lock.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        marker = env/"environment.json"
        old = marker.read_bytes() if marker.exists() else None
        marker.unlink(missing_ok=True)
        try:
            require(duckdb.__version__ == "1.4.3", "DuckDB version mismatch")
            manifest = SNAP/"operator/manifest.json"
            require(sha(manifest) == PIN["manifest"] and sha(DB) == PIN["db"], "frozen snapshot differs")
            m = json.loads(manifest.read_bytes())
            require(sha(SNAP/"operator/split.csv") == m["split_sha256"], "split differs")
            require(sources(folder, archive) == m["sources"], "official CSV sources differ")
            with tempfile.TemporaryDirectory(dir=env) as tmp:
                stage = Path(tmp)
                build(folder/"HomeCredit_columns_description.csv", stage/"catalog.json")
                shutil.copyfile(BRIEF, stage/"brief.md")
                shutil.copyfile(ROOT/"docs/R21_DATA_SCOPE.md", stage/"R21_DATA_SCOPE.md")
                c = json.loads((stage/"catalog.json").read_bytes())
                require("TARGET" in respond(c,"brief",brief=stage/"brief.md")["data"]["markdown"], "brief check")
                check = query(DB,c,{"table":"application_train","metrics":[["count"]]})
                require(check.get("data",{}).get("rows")==[(m["membership"]["explore"],)], "query smoke failed")
                artifacts = {p.name:sha(p) for p in stage.iterdir()}
                report = dict(status="READY",snapshot="r21-v1",engine=duckdb.__version__,python=platform.python_version(),
                              frozen=PIN, split=m["split_sha256"],sources={k:v["sha256"] for k,v in m["sources"].items()},
                              artifacts=artifacts,code=versions(), checks=["ZIP/CSV bytes","snapshot and split","dictionary/schema","brief","count query"])
                for name in artifacts:
                    if not (env/name).exists() or sha(env/name)!=artifacts[name]:
                        os.replace(stage/name,env/name)
                verify_bundle(env,report)
                raw = json.dumps(report,sort_keys=True,indent=2).encode()
                (stage/"report").write_bytes(raw)
                os.replace(stage/"report",marker)
            return "revalidated_same_version" if old == raw else "prepared"
        except BaseException as exc:
            (env/"last_failure.txt").write_text(type(exc).__name__ + ": " + str(exc),encoding="utf-8")
            raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--env",type=Path,default=DEFAULT)
    p.add_argument("--csv",type=Path,default=CSV)
    p.add_argument("--zip",type=Path,default=ZIP)
    a=p.parse_args()
    print(prepare(a.env,a.csv,a.zip))


if __name__=="__main__":
    main()
