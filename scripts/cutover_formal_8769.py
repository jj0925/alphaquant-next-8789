"""Archive the known legacy 8769 stores and start a separate formal environment on Windows."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
from time import sleep
from urllib.request import urlopen

import psutil

from scholar_external import utc


ME = Path(__file__).resolve().parents[1]
OFFICIAL = ME / "runs/home-aloan-official-v1/official-score.json"
ACCOUNT_SIDECARS = {"h-accounts.sqlite3","human-admin.txt","review-url.txt","review-operator.txt","rehearsal-reader.json"}


def listener(port):
    found = [c for c in psutil.net_connections("tcp") if c.status == "LISTEN" and
             c.laddr.ip == "127.0.0.1" and c.laddr.port == port]
    if len(found) != 1:
        raise LookupError(f"Expected one listener on port {port}.")
    return psutil.Process(found[0].pid)


def process_record(process):
    args = process.cmdline()[1:]
    if Path(process.cwd()).resolve() != ME or not any(Path(arg).name == "serve_scholar_goal.py" for arg in args):
        raise ValueError(f"Port has an unexpected 8769 service: {process.pid}")
    return {"pid":process.pid,"started":process.create_time(),"command":[process.parent().exe(), *args]}


def from_flag(record, flag, offset=1):
    args = record["command"]
    return (ME / args[args.index(flag)+offset]).resolve()


def sha(path):
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda:stream.read(2 ** 20),b""):
            digest.update(chunk)
    return digest.hexdigest()


def sql_copy(source, destination):
    with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True,timeout=10)) as original, \
            closing(sqlite3.connect(destination)) as copied:
        original.backup(copied)
        if copied.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError(f"SQLite snapshot integrity failure: {source}")


def archive(root, record):
    lab = ME / "runs/me/exchange-deployment"
    folders = {
        "scholar-architecture":from_flag(record,"--archive"),
        "scholar-deep":from_flag(record,"--deep-archive"),
        "scholar-knowledge-trials":from_flag(record,"--trial-archive"),
        "me-history":ME / "runs/me",
        "legacy-exchange":from_flag(record,"--exchange"),
        "rehearsal-luna-exchange":lab / "luna-staging/exchange",
        "rehearsal-transport":lab / "luna-research-v1b",
        "rehearsal-browser":lab / "browser-luna",
        "rehearsal-fixture-exchange":lab / "staging/exchange",
    }
    copies, excluded = [], []
    for category, source in folders.items():
        if not source.is_dir():
            raise ValueError(f"Archive source is missing: {source}")
        for parent, dirs, files in os.walk(source):
            here = Path(parent)
            dirs[:] = [item for item in dirs if item != "exchange-deployment"]
            for name in dirs + files:
                info = (here/name).lstat()
                if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    raise ValueError(f"An archive source is a Windows reparse point: {here/name}")
            for name in files:
                original = here / name
                if name in ACCOUNT_SIDECARS or name.startswith("h-accounts.sqlite3") or ("-grant-" in name and name.endswith(".json")):
                    excluded.append({"path":str(original),"reason":"identity or session material kept at its existing location"})
                    continue
                if name.endswith((".sqlite3-wal",".sqlite3-shm",".sqlite3-journal")):
                    continue
                if category == "rehearsal-transport" and name == "received-development.csv":
                    reference = lab / "authorized-development/paired-development.csv"
                    if sha(original) != sha(reference):
                        raise ValueError("The retained development view differs from its rehearsal copy.")
                    excluded.append({"path":str(original),"same_retained_bytes":str(reference),"sha256":sha(reference)})
                    continue
                copies.append((category, original, root / category / original.relative_to(source)))
    expected = sum(source.stat().st_size for _,source,_ in copies)
    if shutil.disk_usage(root).free < expected + 2*2**30:
        raise ValueError("Not enough free space for the archive and disk reserve.")
    inventory = []
    for category, original, destination in copies:
        destination.parent.mkdir(parents=True,exist_ok=True)
        if original.suffix in {".sqlite3",".db"}:
            sql_copy(original,destination)
            check = "SQLite backup and quick_check"
        else:
            shutil.copy2(original,destination)
            check = "byte copy"
        checksum = sha(destination)
        if check == "byte copy" and sha(original) != checksum:
            raise ValueError(f"Archive bytes differ: {original}")
        inventory.append({"category":category,"source":str(original),"archived":destination.relative_to(root).as_posix(),
                          "bytes":destination.stat().st_size,"sha256":checksum,"check":check})
    doc = {"created":utc(),"source_process":record,"sources":{k:str(v) for k,v in folders.items()},
           "items":inventory,"excluded_from_copy":excluded,
           "formal_seed":["human Solution catalog","Home Aloan AI demonstration","frozen Kaggle receipt"],
           "account_database_retained":str(from_flag(record,"--entry-directory")/"h-accounts.sqlite3")}
    (root/"archive-manifest.json").write_text(json.dumps(doc,ensure_ascii=False,indent=2),encoding="utf-8")
    return {"files":len(inventory),"bytes":sum(item["bytes"] for item in inventory)}


def stop(process):
    process.terminate()
    process.wait(timeout=15)


def start(command, output, tag):
    with (output/f"{tag}.log").open("ab") as log:
        return subprocess.Popen(command,cwd=ME,stdin=subprocess.DEVNULL,stdout=log,stderr=log,
                                creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP)


def check_ready(process, formal):
    for _ in range(150):
        if process.poll() is not None:
            raise RuntimeError(f"8769 exited with code {process.returncode}.")
        try:
            with urlopen("http://127.0.0.1:8769/api/revision",timeout=2) as response:
                payload = json.load(response)
                if bool(payload.get("formal")) == formal:
                    return
        except (OSError, ValueError):
            pass
        sleep(.15)
    raise RuntimeError("8769 did not become ready.")


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--vault", type=Path, required=True)
    cli.add_argument("--formal", type=Path, required=True)
    cli.add_argument("--mother", type=Path, required=True)
    cli.add_argument("--retire-rehearsals", action="store_true")
    args=cli.parse_args()
    vault, formal = args.vault.resolve(), args.formal.resolve()
    runs = (ME/"runs").resolve()
    if (not vault.is_relative_to(runs) or not formal.is_relative_to(runs) or
            vault.is_relative_to(formal) or formal.is_relative_to(vault) or vault.exists() or formal.exists()):
        cli.error("Use separate new directories inside this worktree's runs.")
    existing=listener(8769)
    retained=listener(8771)
    record=process_record(existing)
    if not OFFICIAL.is_file():
        raise ValueError("Missing frozen Kaggle proof.")
    protected = {path:sha(path) for path in (OFFICIAL,args.mother/"runs/holdout-final/result.json",
                                            args.mother/"runs/mother-v1-assets/manifest.json")}
    rehearsals = []
    if args.retire_rehearsals:
        for port, label in ((63841,"staging"),(53661,"luna-staging")):
            try:
                proc = listener(port)
            except LookupError:
                continue
            info = process_record(proc)
            expected = ME/"runs/me/exchange-deployment"/label
            if from_flag(info,"--entry-directory") != expected:
                raise ValueError("A rehearsal listener differs from the recorded directory.")
            rehearsals.append((proc,info))
    vault.mkdir(parents=True,exist_ok=False)
    old=record["command"]
    (vault/"legacy-launch.json").write_text(json.dumps({"8769":record,"8771":{"pid":retained.pid,"started":retained.create_time()},
                         "rehearsals":[info for _,info in rehearsals]},indent=2),encoding="utf-8")
    command = [old[0],"-B","scripts/serve_scholar_formal.py","--port","8769","--accounts",str(from_flag(record,"--entry-directory")),
               "--data",str(formal),"--mother-root",str(args.mother.resolve()),"--official-receipt",str(OFFICIAL),
               "--demonstration-development",str(from_flag(record,"--demonstration-development"))]
    for process,_ in rehearsals:
        stop(process)
    stop(existing)
    next_proc = None
    try:
        snapshot=archive(vault,record)
        print(f"Archive verified: {snapshot['files']} files, {snapshot['bytes']} bytes.",flush=True)
        next_proc=start(command,vault,"formal-service")
        check_ready(next_proc,True)
        with closing(sqlite3.connect((formal/"exchange.sqlite3").as_uri()+"?mode=ro",uri=True)) as db:
            assert all(db.execute("SELECT COUNT(*) FROM "+table).fetchone()==(0,) for table in ("grants","submissions","uploads","audit"))
        if listener(8771).pid != retained.pid or listener(8771).create_time()!=retained.create_time():
            raise RuntimeError("8771 listener identity changed.")
        if any(sha(path)!=digest for path,digest in protected.items()):
            raise RuntimeError("Frozen research evidence changed.")
        (vault/"formal-launch.json").write_text(json.dumps({"command":command,"listener_pid":listener(8769).pid,
             "8771_pid":retained.pid,"archive":snapshot,"verified_at":utc()},indent=2),encoding="utf-8")
        print("Formal 8769 ready, clean ledger verified, 8771 unchanged.",flush=True)
    except BaseException:
        if next_proc and next_proc.poll() is None:
            try:
                stop(listener(8769))
            except LookupError:
                pass
            if next_proc.poll() is None:
                next_proc.terminate()
        rollback=start(old,vault,"rollback")
        check_ready(rollback,False)
        raise


if __name__=="__main__":
    main()
