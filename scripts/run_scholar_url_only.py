"""Run one cold-start research attempt with generic, bounded workspace tools."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

from r3_transport import DISABLED


def redact(data, token):
    return (data or b"").decode("utf-8",errors="replace").replace(token,"[REDACTED]")


def main():
    cli=argparse.ArgumentParser()
    for flag in ("invitation","sandbox","engine"):
        cli.add_argument("--" + flag,type=Path,required=True)
    cli.add_argument("--node",help="Node.js 18+ executable")
    cli.add_argument("--timeout", type=int, default=1500)
    cli.add_argument("--check-config", action="store_true")
    args=cli.parse_args()
    invitation=args.invitation.resolve(strict=True)
    link=invitation.read_text(encoding="utf-8-sig").strip()
    url=urlsplit(link)
    if url.scheme!="http" or url.netloc!="127.0.0.1:8769" or len(url.fragment)<32 or url.path!="/api/s/connect":
        cli.error("Use the locally authorized 8769 invitation URL.")
    origin=f"{url.scheme}://{url.netloc}"
    secret=url.fragment
    sandbox=args.sandbox.resolve(strict=True)
    operator=sandbox/"operator"
    if not invitation.is_relative_to(operator):
        cli.error("Store the invitation in the separate operator directory.")
    exe=shutil.which("codex")
    node=shutil.which(args.node or "node")
    if not exe or not node:
        cli.error("This run requires the locally available Codex CLI and Node.")
    node_version=subprocess.check_output([node,"--version"],text=True,timeout=10).strip()
    if int(node_version.lstrip("v").split(".",1)[0]) < 18:
        cli.error("Select a Node.js 18+ executable with --node.")
    name=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    root=sandbox/"luna-medium-url-only"/name
    evidence=operator/name
    root.mkdir(parents=True)
    evidence.mkdir()
    mcp_args=["-B",str(Path(__file__).with_name("scholar_workspace_mcp.py")),
              "--root",str(root),"--audit",str(evidence/"tool-audit.jsonl"),
              "--invitation",str(invitation),"--origin",origin,"--node",node,
              "--engine",str(args.engine.resolve(strict=True))]
    mcp=[
        "-c","mcp_servers.workspace.command="+json.dumps(sys.executable),
        "-c","mcp_servers.workspace.args="+json.dumps(mcp_args),
        "-c","mcp_servers.workspace.required=true",
        "-c","mcp_servers.workspace.tool_timeout_sec=180",
    ]
    workspace_tools = ["http", "files", "read_text", "write_text", "run_js"]
    mcp += ["-c", "mcp_servers.workspace.enabled_tools=" + json.dumps(workspace_tools)]
    for tool in workspace_tools:
        mcp += ["-c", f'mcp_servers.workspace.tools.{tool}.approval_mode="approve"']
    if args.check_config:
        with tempfile.TemporaryDirectory() as where:
            subprocess.run([exe,"mcp","list",*mcp],check=True,cwd=where,timeout=20)
        return
    prompt="請透過以下科研連結加入科研平台，依照平台提供的引導自主完成一次科研及正式成果交付。\n\n"+link
    model="gpt-6-luna"
    command=[exe,"-a","never","exec","--ignore-user-config","--ignore-rules","--ephemeral",
             "--skip-git-repo-check","-s","read-only","-m",model,"-c",'model_reasoning_effort="medium"',
             "-c","project_doc_max_bytes=0","-c",'web_search="disabled"', "--json",
             "--enable","skip_host_skill_discovery","--enable","code_mode_host",*mcp]
    for feature in DISABLED:
        if feature != "code_mode_host":
            command += ["--disable",feature]
    command += ["-"]
    (evidence/"initial-input-redacted.txt").write_text(prompt.replace(secret,"[REDACTED]"),encoding="utf-8")
    configuration={"model_requested":model,"effort_requested":"medium","workspace":str(root),"node":node_version,
                   "model_confirmation":"CLI request only","origin":origin,
                   "boundary":"Only the listed workspace MCP tools are preapproved for this process. HTTP is limited to the original service's Agent API. Native shell and browser are disabled. Research JS runs in QuickJS without host I/O."}
    (evidence/"run.json").write_text(json.dumps(configuration,indent=2),encoding="utf-8")
    print(f"Cold-start run {name} is active. Audit: {evidence}",flush=True)
    # The only prompt is the invitation. MCP supplies generic tools without dataset or platform knowledge.
    env={k:v for k,v in os.environ.items() if not k.startswith("CODEX_") or k=="CODEX_HOME"}
    try:
        result=subprocess.run(command,input=prompt.encode(),capture_output=True,cwd=root,env=env,timeout=args.timeout)
        stdout,stderr,code=result.stdout,result.stderr,result.returncode
    except subprocess.TimeoutExpired as interrupted:
        stdout,stderr,code=interrupted.stdout,interrupted.stderr,124
    (evidence/"transport-redacted.jsonl").write_text(redact(stdout,secret),encoding="utf-8")
    (evidence/"diagnostics-redacted.txt").write_text(redact(stderr,secret),encoding="utf-8")
    events=[]
    audit=evidence/"tool-audit.jsonl"
    if audit.is_file():
        events=[json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines() if line]
    receipts=[event["receipt"] for event in events if "receipt" in event]
    outcome={"run":name,"process_exit_code":code,"real_computations":sum(event.get("tool")=="run_js" for event in events),
             "receipts":receipts}
    (evidence/"outcome.json").write_text(json.dumps(outcome,indent=2),encoding="utf-8")
    print(json.dumps(outcome),flush=True)
    if code or not receipts or not outcome["real_computations"]:
        raise SystemExit(code or 1)


if __name__=="__main__":
    main()
