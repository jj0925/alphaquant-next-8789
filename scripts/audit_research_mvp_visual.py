"""Run the visual and browser workflow suite against a private copy of synthetic data."""
import argparse
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sys
import time


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for flag in ("app", "seed", "mother", "score", "run", "node", "modules", "chrome"):
        cli.add_argument("--" + flag, required=True, type=Path)
    cli.add_argument("--baseline", required=True, help="Frozen reference directory, or '-' to capture into a new directory.")
    args = cli.parse_args()
    run = args.run.resolve()
    seed = args.seed.resolve()
    ids = json.loads((seed / "ids.json").read_bytes())
    database = (seed / "data/exchange.sqlite3").resolve()
    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as db:
        synthetic = db.execute("SELECT body FROM submissions WHERE id=?", (ids["published"],)).fetchone()
    if not synthetic or json.loads(synthetic[0]).get("title") != "融合重現與配對比較":
        cli.error("Use the synthetic browser fixture.")
    run.mkdir(parents=True, exist_ok=False)
    for key in ("accounts", "data"):
        shutil.copytree(args.seed / key, run / key)
    proxy = run / "fixture-proxy.key"
    proxy.write_text(secrets.token_urlsafe(42), encoding="ascii")
    command = [sys.executable, "-B", str(args.app.resolve() / "scripts/serve_scholar_formal.py"),
               "--port", "0", "--accounts", str(run / "accounts"), "--data", str(run / "data"),
               "--mother-root", str(args.mother.resolve()), "--official-receipt", str(args.score.resolve()),
               "--public-origin", "https://scholar.example.test", "--proxy-key-file", str(proxy)]
    service_log = run / "service.log"
    origin_file = run / "data/test-origin.txt"
    with service_log.open("wb") as log:
        service = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(120):
                if origin_file.is_file() and origin_file.stat().st_size:
                    break
                if service.poll() is not None:
                    raise RuntimeError(f"Fixture stopped. See {service_log}")
                time.sleep(.1)
            receipt = run / "browser-input.json"
            origin = origin_file.read_text(encoding="ascii").strip()
            receipt.write_text(json.dumps({**ids, "origin": origin, "marker": "aq-mvp-synthetic-browser"}),
                               encoding="utf-8")
            env = {**os.environ, "AQ_VISUAL_MODULES": str(args.modules.resolve()),
                   "AQ_VISUAL_CHROME": str(args.chrome.resolve())}
            subprocess.run([str(args.node.resolve()), str(Path(__file__).with_suffix(".cjs").resolve()),
                            str(receipt), str(run / "screens"), args.baseline], env=env, check=True)
        finally:
            if service.poll() is None:
                service.terminate()
                service.wait(timeout=15)


if __name__ == "__main__":
    main()
