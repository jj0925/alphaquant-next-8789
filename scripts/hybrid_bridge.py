"""Local Azure reverse tunnel and offline snapshot synchronization supervisor."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from threading import Event, Thread
from time import monotonic
from urllib.request import urlopen

from cloud_edge import decode
from export_cloud_snapshot import export


def ssh_options(config, kind):
    return [shutil.which("ssh") or "ssh","-F",os.devnull,"-T","-o","BatchMode=yes",
            "-o","IdentitiesOnly=yes","-o","StrictHostKeyChecking=yes",
            "-o","ConnectTimeout=12","-o","ServerAliveInterval=15","-o","ServerAliveCountMax=3",
            "-o",'UserKnownHostsFile="'+Path(config["known_hosts"]).as_posix()+'"',"-i",config[kind+"_key"]]


def supervise(runtime, config, snapshot_only=False):
    shutdown = Event()
    origin = config["origin"].rstrip("/")
    endpoint = config["ssh_host"]
    if not re.fullmatch(r"[a-zA-Z0-9.-]+",endpoint) or not origin.startswith("https://"):
        raise ValueError("Expected the Azure host and HTTPS origin.")
    stop = runtime / "stop"
    state = runtime / "status.json"
    log = runtime / "bridge.log"

    def announce(message):
        with log.open("a",encoding="utf-8") as stream:
            from datetime import datetime, timezone
            stream.write(f"{datetime.now(timezone.utc).isoformat()} {message}\n")

    def sync():
        # The snapshot may advance only while the formal local API is healthy.
        with urlopen("http://127.0.0.1:8769/api/health",timeout=3) as response:
            if not json.load(response).get("backend_online"):
                raise RuntimeError("local backend not ready")
        data = export(Path(config["data"]),Path(config["official_receipt"]))
        result = subprocess.run(ssh_options(config,"sync")+["aq-sync@"+endpoint],
                                input=data,capture_output=True,timeout=90)
        expected = decode(data)["sha256"]
        if result.returncode or result.stdout.decode("ascii",errors="replace").strip() != expected:
            raise RuntimeError("snapshot sync not acknowledged")
        return decode(data)["generated_at"]

    if snapshot_only:
        print(sync())
        return

    def snapshots():
        delay = 0
        while not shutdown.wait(delay):
            try:
                when = sync()
                announce("snapshot synchronized " + when)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
                announce("snapshot unavailable " + type(exc).__name__)
            delay = 30

    def update(alive):
        temporary = state.with_suffix(".tmp")
        temporary.write_text(json.dumps({"pid":os.getpid(),"origin":origin,"tunnel_process_active":alive}),encoding="utf-8")
        os.replace(temporary,state)

    sync_worker = Thread(target=snapshots,daemon=True)
    sync_worker.start()
    process = None
    try:
        next_attempt = 0
        while not stop.exists():
            if process and process.poll() is not None:
                announce("tunnel disconnected")
                process = None
                update(False)
                next_attempt = monotonic() + 5
            if process is None and monotonic() >= next_attempt:
                with (runtime/"ssh.log").open("ab") as stderr:
                    process = subprocess.Popen(ssh_options(config,"tunnel")+
                        ["-o","ExitOnForwardFailure=yes","-N","-R","127.0.0.1:18769:127.0.0.1:8769","aq-tunnel@"+endpoint],
                        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=stderr,
                        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                update(True)
            shutdown.wait(1)
    finally:
        shutdown.set()
        if process and process.poll() is None:
            process.terminate()
            process.wait(timeout=10)
        update(False)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode",choices=("run","sync"))
    cli.add_argument("--runtime",type=Path,required=True)
    args = cli.parse_args()
    path = args.runtime.resolve(strict=True)
    config = json.loads((path/"bridge.json").read_bytes())
    supervise(path, config, snapshot_only=args.mode=="sync")


if __name__=="__main__":
    main()
