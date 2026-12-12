"""Install the HTTPS edge from a provisioned Azure VM and prepare the local bridge."""
import argparse
from io import BytesIO
import json
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tarfile
import tempfile
from time import sleep
from urllib.request import urlopen

from cloud_edge import https_origin


ROOT = Path(__file__).resolve().parents[1]


def ensure_key(path):
    public = Path(str(path)+".pub")
    if path.exists() != public.exists():
        raise ValueError("An SSH identity is incomplete.")
    if not path.exists():
        subprocess.run([shutil.which("ssh-keygen") or "ssh-keygen","-q","-t","ed25519",
                        "-N","","-C",path.name,"-f",str(path)],check=True)
    return public


def set_once(path,value):
    if path.exists():
        if path.read_bytes()!=value:
            raise ValueError(f"Existing deployment file differs: {path.name}")
    else:
        with path.open("xb") as stream:
            stream.write(value)


def setup_file(path):
    if not path.exists():
        with path.open("xb") as stream:
            stream.write(secrets.token_urlsafe(48).encode("ascii") + b"\n")


def package(target, runtime, tunnel, sync, *, frontend_only):
    include = {p:"web/"+p.name for p in (ROOT/"web/scholar").iterdir()
               if p.is_file() and p.suffix in {".html",".js",".css",".svg",".ico",".png",".woff2"}}
    include[ROOT/"deploy/azure-hybrid/install-frontend.sh"] = "install-frontend.sh"
    if not frontend_only:
        include.update({ROOT/"scripts/cloud_edge.py":"cloud_edge.py", ROOT/"deploy/azure-hybrid/bootstrap.sh":"bootstrap.sh",
                        ROOT/"deploy/azure-hybrid/Caddyfile.template":"Caddyfile.template",
                        runtime/"proxy.key":"proxy.key",runtime/"reading.key":"reading.key",
                        tunnel:"tunnel.pub",sync:"sync.pub"})
    with tarfile.open(target,"w:gz") as bundle:
        for path,name in sorted(include.items(),key=lambda pair:pair[1]):
            content = path.read_bytes()
            if name.endswith(".sh"):
                content = content.replace(b"\r\n",b"\n")
            member = tarfile.TarInfo(name)
            member.size = len(content)
            member.mode = 0o600
            bundle.addfile(member,BytesIO(content))


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--origin",required=True)
    cli.add_argument("--runtime",type=Path,required=True)
    cli.add_argument("--admin-key",type=Path,required=True)
    cli.add_argument("--identity-directory",type=Path)
    cli.add_argument("--azure-host-public-key",type=Path,required=True)
    cli.add_argument("--data",type=Path)
    cli.add_argument("--official-receipt",type=Path)
    mode=cli.add_mutually_exclusive_group()
    mode.add_argument("--prepare-only",action="store_true")
    mode.add_argument("--frontend-only",action="store_true")
    args=cli.parse_args()
    if not args.frontend_only and not all((args.identity_directory,args.data,args.official_receipt)):
        cli.error("Backend setup requires --identity-directory, --data, and --official-receipt.")
    origin=https_origin(args.origin)
    host=origin.removeprefix("https://")
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]+\.cloudapp\.azure\.com",host):
        cli.error("Use the provisioned Azure public IP DNS name.")
    runtime = args.runtime.resolve()
    if not runtime.is_relative_to(ROOT/"runs"):
        cli.error("Place runtime material in the Git-ignored runs directory.")
    runtime.mkdir(parents=True,exist_ok=True)
    parts = args.azure_host_public_key.read_text(encoding="ascii").strip().split()
    if len(parts)<2 or parts[0]!="ssh-ed25519" or not re.fullmatch(r"[A-Za-z0-9+/=]+",parts[1]):
        raise ValueError("Expected the ED25519 server public key retrieved from Azure ARM.")
    known = runtime/"known_hosts"
    set_once(known,(host+" "+" ".join(parts[:2])+"\n").encode("ascii"))
    tunnel_public = sync_public = None
    if not args.frontend_only:
        identities = args.identity_directory.resolve(strict=True)
        tunnel, sync = (identities/("alphaquant-hybrid-"+name) for name in ("tunnel","sync"))
        tunnel_public, sync_public = ensure_key(tunnel), ensure_key(sync)
        for name in ("reading.key","proxy.key"):
            setup_file(runtime/name)
        config = {"origin":origin,"ssh_host":host,"known_hosts":str(known),
                  "tunnel_key":str(tunnel),"sync_key":str(sync),"data":str(args.data.resolve(strict=True)),
                  "official_receipt":str(args.official_receipt.resolve(strict=True))}
        set_once(runtime/"bridge.json",(json.dumps(config,indent=2)+"\n").encode("utf-8"))
    if args.prepare_only:
        print("Local bridge configuration ready.")
        return
    key=str(args.admin_key.resolve(strict=True))
    ssh_args=["-o","BatchMode=yes","-o","IdentitiesOnly=yes","-o",'UserKnownHostsFile="'+known.as_posix()+'"',
              "-o","StrictHostKeyChecking=yes","-o","ConnectTimeout=12","-i",key]
    account="aqadmin@"+host
    remote_name=".alphaquant-install-"+secrets.token_hex(8)+".tar.gz"
    with tempfile.TemporaryDirectory(dir=runtime) as stage:
        payload=Path(stage)/"edge.tar.gz"
        package(payload,runtime,tunnel_public,sync_public,frontend_only=args.frontend_only)
        subprocess.run([shutil.which("scp") or "scp",*ssh_args,str(payload),account+":"+remote_name],check=True)
        command=("set -eu; umask 077; stage=$(mktemp -d); "
                 f"""trap 'rm -f "$HOME/{remote_name}"; rm -rf "$stage"' EXIT; """
                 f"""tar -xf "$HOME/{remote_name}" -C "$stage"; """)
        if args.frontend_only:
            command += 'sudo bash "$stage/install-frontend.sh"'
        else:
            command += f'sudo bash "$stage/bootstrap.sh" "{host}"'
        subprocess.run([shutil.which("ssh") or "ssh",*ssh_args,account,command],check=True)
    if args.frontend_only:
        with urlopen(origin+"/formal.js",timeout=20) as reply:
            if reply.read() != (ROOT/"web/scholar/formal.js").read_bytes():
                raise RuntimeError("The public frontend does not match the deployed assets.")
        print("Azure static frontend updated:",origin)
        return
    for _ in range(30):
        try:
            with urlopen(origin+"/api/cloud/meta",timeout=5) as reply:
                if "last_sync" in json.load(reply):
                    print("Azure HTTPS and offline edge verified:",origin)
                    return
        except OSError:
            sleep(3)
    raise RuntimeError("Azure VM is configured, but trusted HTTPS did not become ready.")


if __name__=="__main__":
    main()
