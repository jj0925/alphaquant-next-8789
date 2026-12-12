"""Switch an identified 8769 formal service to the authorized Azure hybrid origin."""
import argparse
import json
from pathlib import Path
import subprocess

from cutover_formal_8769 import check_ready, listener, start, stop
from cloud_edge import https_origin


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime",type=Path,required=True)
    actions=parser.add_mutually_exclusive_group()
    actions.add_argument("--restart",action="store_true")
    actions.add_argument("--rollback",action="store_true")
    args=parser.parse_args()
    root=args.runtime.resolve(strict=True)
    config=json.loads((root/"bridge.json").read_bytes())
    origin=https_origin(config["origin"])
    proxy=root/"proxy.key"
    reading=root/"reading.key"
    if not proxy.is_file() or not reading.is_file():
        raise ValueError("Missing independent deployment keys.")
    current=listener(8769)
    preserved=listener(8771)
    argv=current.cmdline()[1:]
    if not any(Path(arg).name=="serve_scholar_formal.py" for arg in argv):
        raise ValueError("8769 is not the formal AlphaQuant service.")
    old=[current.parent().exe(),*argv]
    ledger=root/"local-launch.json"
    if args.restart or args.rollback:
        saved=json.loads(ledger.read_bytes())
        if argv not in (saved["prior"][1:],saved["hybrid"][1:]):
            raise ValueError("8769 does not match either saved launch configuration.")
        new=saved["prior" if args.rollback else "hybrid"]
    else:
        if "--public-origin" in argv:
            raise ValueError("8769 already has an external origin. Use --restart to reload it.")
        new=old+["--public-origin",origin,"--proxy-key-file",str(proxy),"--cloud-reading-key-file",str(reading)]
        with ledger.open("x",encoding="utf-8") as stream:
            json.dump({"prior":old,"hybrid":new,"8771_pid":preserved.pid},stream,indent=2)
    active=None
    stop(current)
    try:
        active=start(new,root,"hybrid-backend")
        check_ready(active,True)
        if listener(8771).pid!=preserved.pid:
            raise RuntimeError("Unexpected change in the separate 8771 service.")
    except BaseException:
        if active and active.poll() is None:
            try:
                stop(listener(8769))
            except LookupError:
                active.terminate()
        check_ready(start(old,root,"restore-local-backend"),True)
        raise
    print("Formal 8769 ready in", "local mode." if args.rollback else "Azure hybrid mode.", "8771 preserved.")


if __name__=="__main__":
    main()
