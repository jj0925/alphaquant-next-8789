"""Generic filesystem, same-origin HTTP, and isolated JS tools for a cold-start researcher."""
import argparse
from contextlib import nullcontext
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


MAX_FILE = 64 * 2**20
MAX_TEXT = 128 * 1024
STRING = {"type": "string", "minLength": 1}


def spec(name, description, fields, required):
    return {"name":name, "description":description,
            "inputSchema":{"type":"object","properties":fields,"required":required,"additionalProperties":False}}


TOOLS = [
    spec("http", "Make HTTP requests to the original invitation's origin. Supply authentication headers yourself. "
         "Use save_as to write a download. Use upload to send an existing file. Redirects are blocked.",
         {"url":STRING,"method":{"enum":["GET","POST","PUT"]},"headers":{"type":"object","additionalProperties":STRING},
          "json_body":{"type":"object"},"save_as":STRING,"upload":STRING}, ["url","method"]),
    spec("write_text","Create or update a UTF-8 file in your independent workspace.",
         {"path":STRING,"text":{"type":"string"}},["path","text"]),
    spec("read_text","Read a small source, JSON, or output file. Arbitrary downloaded binary or tabular data is not echoed.",
         {"path":STRING},["path"]),
    spec("files","List artifacts in the independent workspace with sizes and SHA-256.",{},[]),
    spec("run_js","First use write_text to save a .js file defining function main(files). Then call run_js "
         "with script_path set to that relative file name, e.g. 'analysis.js'. Do not put JS source in script_path. "
         "QuickJS has no host I/O. files maps each requested input path to its UTF-8 text. Return a JSON-serializable "
         "result, for example column names and aggregate statistics. For restricted inputs never return input rows or score vectors.",
         {"script_path":{**STRING, "description":"Relative path to the .js file already saved with write_text."},
          "inputs":{"type":"array","items":STRING,"maxItems":8},
          "output":{**STRING, "description":"Relative file name for the JSON result."}},
         ["script_path","inputs","output"]),
]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Workspace:
    def __init__(self,args,secret):
        self.root = args.root.resolve(strict=True)
        self.operator = args.audit
        self.origin = args.origin
        self.secret = secret
        self.engine = args.engine
        self.node = args.node
        self.http_client = build_opener(ProxyHandler({}), NoRedirect)

    def path(self, value):
        path = Path(value)
        reserved = {"CON","NUL","PRN","AUX",*(f"COM{i}" for i in range(1,10)),*(f"LPT{i}" for i in range(1,10))}
        if not path.parts or path.is_absolute() or any(
            part.startswith(".") or ":" in part or part.rstrip(" .").split(".",1)[0].upper() in reserved
            for part in path.parts
        ):
            raise ValueError("Use a relative, visible workspace path.")
        path = (self.root / path).resolve()
        if not path.is_relative_to(self.root) or path == self.root:
            raise ValueError("Path is outside the independent workspace.")
        return path

    def clean(self, message):
        return message.replace(self.secret,"[REDACTED]")

    def audit(self,event):
        with self.operator.open("a",encoding="utf-8") as stream:
            stream.write(self.clean(json.dumps(event,ensure_ascii=False)) + "\n")

    def record(self,path):
        with path.open("rb") as stream:
            digest = sha256()
            for chunk in iter(lambda:stream.read(2**20), b""):
                digest.update(chunk)
        return {"path":path.relative_to(self.root).as_posix(),"bytes":path.stat().st_size,"sha256":digest.hexdigest()}

    def read_small(self,path):
        path = self.path(path)
        if path.suffix.lower() in {".csv",".tsv",".parquet",".bin",".npz",".zip"} or path.stat().st_size > MAX_TEXT:
            raise ValueError("Use isolated JS for binary or tabular inputs, and report aggregate results.")
        return {"path":path.relative_to(self.root).as_posix(),"text":path.read_text(encoding="utf-8")}

    def write(self,path,text):
        path = self.path(path)
        if self.secret in text or len(text.encode()) > MAX_TEXT:
            raise ValueError("Remove credentials and keep editable files below 128 KiB.")
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(text,encoding="utf-8")
        return self.record(path)

    def http(self,url,method,headers=None,json_body=None,save_as=None,upload=None):
        dest = urlsplit(url)
        if dest.scheme + "://" + dest.netloc != self.origin or dest.username or dest.password:
            raise ValueError("HTTP is limited to the original invitation's same origin.")
        if not dest.path.startswith("/api/s/") or "%" in dest.path or "\\" in dest.path or ".." in dest.path.split("/"):
            raise ValueError("HTTP is limited to the original service's Agent API.")
        if self.secret in (dest.path + dest.query):
            raise ValueError("Use the Authorization header for the credential.")
        if method not in {"GET","POST","PUT"} or json_body is not None and upload:
            raise ValueError("Choose one request body and a valid method.")
        heads = {k:v for k,v in (headers or {}).items() if k.lower() in {"authorization","content-type","accept"}}
        data = json.dumps(json_body,ensure_ascii=False).encode() if json_body is not None else None
        if data is not None:
            if self.secret.encode() in data or len(data)>MAX_FILE:
                raise ValueError("Do not transmit credentials in the request body.")
            heads["Content-Type"] = "application/json"
        file = self.path(upload) if upload else None
        if file:
            size = file.stat().st_size
            if not 0 < size <= MAX_FILE:
                raise ValueError("Workspace upload limit is 64 MiB.")
            with file.open("rb") as check:
                tail = b""
                for chunk in iter(lambda:check.read(2**20), b""):
                    combined = tail + chunk
                    if self.secret.encode() in combined:
                        raise ValueError("Remove the invitation credential from the artifact.")
                    tail = combined[-len(self.secret):]
            heads["Content-Length"] = str(size)
            heads["Content-Type"] = "application/octet-stream"
        with file.open("rb") if file else nullcontext(data) as body:
            req = Request(dest._replace(fragment="").geturl(),data=body,headers=heads,method=method)
            try:
                response = self.http_client.open(req,timeout=150)
            except HTTPError as error:
                response = error
            with response as response:
                content = response.read(MAX_FILE + 1)
                if len(content)>MAX_FILE:
                    raise ValueError("Download exceeds workspace limit.")
                status = response.status
        out = {"status":status}
        event = {"method":method,"route":dest.path,"query":dest.query,"status":status}
        if save_as and 200 <= status < 300:
            target = self.path(save_as)
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(content)
            out["saved"] = self.record(target)
            event["saved"] = out["saved"]
        else:
            if len(content)>MAX_TEXT:
                raise ValueError("Use save_as for responses over 128 KiB.")
            try:
                out["body"] = json.loads(content)
            except ValueError:
                out["body"] = content.decode("utf-8",errors="replace")
            if dest.path.endswith("/submissions") and method == "POST" and status == 201:
                event["receipt"] = out["body"]
        self.audit(event)
        return out

    def run_js(self,script_path,inputs,output):
        source = self.path(script_path)
        if source.suffix != ".js" or not source.is_file():
            raise ValueError("First save the JavaScript using write_text, then pass its relative .js file name as script_path.")
        if source.stat().st_size > MAX_TEXT or len(inputs)>8:
            raise ValueError("Use at most eight inputs and a script of at most 128 KiB.")
        total = 0
        files = {}
        for name in inputs:
            item = self.path(name)
            total += item.stat().st_size
            if total>MAX_FILE:
                raise ValueError("JS input limit is 64 MiB.")
            files[name] = item.read_text(encoding="utf-8")
        payload = json.dumps({"code":source.read_text(encoding="utf-8"),"files":files},ensure_ascii=False).encode()
        result = subprocess.run([self.node,str(Path(__file__).with_name("scholar_workspace_wasm.cjs")),self.engine],
                                input=payload,capture_output=True,timeout=100,cwd=self.root)
        if result.returncode:
            return {"error":self.clean(result.stderr.decode("utf-8",errors="replace")[-700:])}
        report = result.stdout.decode()
        if self.secret in report:
            raise ValueError("Remove credentials from the result.")
        target = self.path(output)
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(report,encoding="utf-8")
        evidence = self.record(target)
        self.audit({"tool":"run_js","script":self.record(source),"inputs":[self.record(self.path(p)) for p in inputs],
                    "output":evidence})
        return {"saved":evidence, "preview":json.loads(report) if len(result.stdout) <= 8192 else None}

    def call(self,name,arguments):
        actions = {"http":self.http,"write_text":self.write,"read_text":self.read_small,"run_js":self.run_js,
                   "files":lambda: [self.record(p) for p in sorted(self.root.rglob("*"))
                                    if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(self.root)][:128]}
        if name not in actions:
            raise ValueError("Unknown workspace tool.")
        if name == "run_js" and "script_path" not in arguments:
            raise ValueError("Use write_text to save a .js file, then pass its relative file name as script_path.")
        return actions[name](**arguments)


def main():
    parser=argparse.ArgumentParser()
    for name in ("root","audit","invitation"):
        parser.add_argument("--"+name,type=Path,required=True)
    for name in ("origin","node","engine"):
        parser.add_argument("--"+name,required=True)
    args=parser.parse_args()
    secret=urlsplit(args.invitation.read_text(encoding="utf-8-sig").strip()).fragment
    if len(secret)<32:
        raise SystemExit("Could not load a valid local invitation.")
    worker=Workspace(args,secret)
    for line in sys.stdin.buffer:
        call=json.loads(line)
        method, params=call["method"],call.get("params",{})
        if "id" not in call:
            continue
        if method=="initialize":
            result={"protocolVersion":params.get("protocolVersion","2024-11-05"),
                    "serverInfo":{"name":"research-workspace","version":"1.0"},"capabilities":{"tools":{}}}
        elif method=="tools/list":
            result={"tools":TOOLS}
        elif method=="tools/call":
            try:
                data=worker.call(params["name"],params.get("arguments",{}))
                result={"content":[{"type":"text","text":worker.clean(json.dumps(data,ensure_ascii=False))}]}
            except (ValueError, TypeError, KeyError, OSError, RuntimeError, subprocess.SubprocessError) as error:
                result={"isError":True,"content":[{"type":"text","text":worker.clean(str(error))}]}
        else:
            result={}
        print(json.dumps({"jsonrpc":"2.0","id":call["id"],"result":result},ensure_ascii=True),flush=True)


if __name__=="__main__":
    main()
