"""Read-only cloud projection and time-limited offline reading grants (stdlib only)."""
import argparse
from base64 import urlsafe_b64decode, urlsafe_b64encode
from datetime import datetime, timezone
from hashlib import sha256
from hmac import compare_digest, digest
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from time import time
from urllib.parse import parse_qs, urlsplit


LIMIT = 16 * 2 ** 20
TTL = 20 * 60
COOKIE = "alphaquant_snapshot"
ONLINE_COOKIE = "alphaquant_h"
FORMAT = "alphaquant.publication-snapshot.v1"
IDENTITY = re.compile(r"[a-z0-9][a-z0-9_.-]{2,31}", re.ASCII)


def https_origin(value):
    if not value:
        return None
    item = urlsplit(value)
    if (item.scheme != "https" or not item.hostname or not item.hostname.isascii()
            or not re.fullmatch(r"[a-zA-Z0-9.-]+", item.hostname) or item.username or item.password
            or item.path not in ("", "/") or item.query or item.fragment
            or (item.port is not None and not 1 <= item.port <= 65535)):
        raise ValueError("External service must be a single HTTPS origin.")
    return "https://" + item.netloc.lower()


def json_bytes(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def secret(path):
    key = Path(path).read_bytes().strip()
    if not re.fullmatch(rb"[A-Za-z0-9_-]{43,128}", key):
        raise ValueError("Invalid cloud reading key.")
    return key


def cookie_value(header, name):
    if len(header) > 4096:
        return None
    try:
        cookies = SimpleCookie(header)
        return cookies[name].value if name in cookies else None
    except CookieError:
        return None


def reading_cookie(value="", seconds=0, *, name=COOKIE):
    return f"{name}={value}; Max-Age={seconds}; Path=/; Secure; HttpOnly; SameSite=Strict"


def mint(key, origin, username, deadline, now=None):
    now = int(time()) if now is None else now
    expiry = min(now + TTL, deadline)
    if expiry <= now:
        return reading_cookie()
    payload = {"purpose":"offline_read","aud":origin,"sub":username,"iat":now,"exp":expiry}
    body = urlsafe_b64encode(json_bytes(payload)).rstrip(b"=")
    signature = urlsafe_b64encode(digest(key, body, "sha256")).rstrip(b"=")
    return reading_cookie((body + b"." + signature).decode("ascii"), expiry - now)


def identity(key, origin, token, now=None):
    if not token or not re.fullmatch(r"[A-Za-z0-9_-]{20,1024}\.[A-Za-z0-9_-]{43}", token):
        return None
    now = int(time()) if now is None else now
    body, sig = token.encode().split(b".")
    expected = urlsafe_b64encode(digest(key, body, "sha256")).rstrip(b"=")
    if not compare_digest(expected, sig):
        return None
    try:
        value = json.loads(urlsafe_b64decode(body + b"=" * (-len(body) % 4)))
        if (value["purpose"] == "offline_read" and value["aud"] == origin and IDENTITY.fullmatch(value["sub"])
                and type(value["iat"]) is int and type(value["exp"]) is int
                and value["iat"] <= now + 60 and now < value["exp"] <= value["iat"] + TTL):
            return value["sub"]
    except (KeyError, TypeError, ValueError):
        pass
    return None


def envelope(content):
    return {"format":FORMAT,"generated_at":datetime.now(timezone.utc).isoformat(timespec="microseconds"),
            "sha256":sha256(json_bytes(content)).hexdigest(),"content":content}


def decode(blob):
    if len(blob) > LIMIT:
        raise ValueError("Snapshot exceeds its size limit.")
    payload = json.loads(blob)
    if (not isinstance(payload, dict) or set(payload) != {"format","generated_at","sha256","content"}
            or payload["format"] != FORMAT or not isinstance(payload["content"], dict)
            or payload["sha256"] != sha256(json_bytes(payload["content"])).hexdigest()):
        raise ValueError("Snapshot integrity check failed.")
    generated = datetime.fromisoformat(payload["generated_at"])
    if generated.tzinfo != timezone.utc or generated.timestamp() > time() + 60:
        raise ValueError("Invalid snapshot generation time.")
    if set(payload["content"]) != {"catalog","solutions","demos","research"}:
        raise ValueError("Unexpected snapshot contents.")
    return payload


def ingest(destination, stream):
    blob = stream.read(LIMIT + 1)
    incoming = decode(blob)
    # Serialize concurrent ingestion and atomically advance the visible snapshot.
    lock = destination.with_name("write.lock")
    with lock.open("a+b") as guard:
        if os.name == "nt":
            import msvcrt
            if guard.tell() == 0:
                guard.write(b"\0")
                guard.flush()
            guard.seek(0)
            msvcrt.locking(guard.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(guard, fcntl.LOCK_EX)
        if destination.exists():
            current = decode(destination.read_bytes())
            if incoming["generated_at"] < current["generated_at"]:
                raise ValueError("Snapshot generation regressed.")
            if incoming["generated_at"] == current["generated_at"]:
                if incoming["sha256"] == current["sha256"]:
                    return current["sha256"]
                raise ValueError("A snapshot generation must be immutable.")
        fd, temp = tempfile.mkstemp(dir=destination.parent, prefix=".snapshot-")
        try:
            with os.fdopen(fd,"wb") as out:
                out.write(blob)
                out.flush()
                os.fsync(out.fileno())
            os.replace(temp,destination)
        finally:
            Path(temp).unlink(missing_ok=True)
    return incoming["sha256"]


class OfflineReader(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, value, status=200, cookies=()):
        body = json_bytes(value)
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","private, no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        for cookie in cookies:
            self.send_header("Set-Cookie",cookie)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get_all("Host",[]) != [urlsplit(self.server.origin).netloc]:
            return self.reply({"error":"服務地址無效。"},403)
        parsed = urlsplit(self.path)
        if parsed.path.startswith("/api/s/"):
            return self.unavailable()
        try:
            snap = self.server.snapshot()
            query = parse_qs(parsed.query,max_num_fields=8)
        except (OSError, KeyError, TypeError, ValueError):
            return self.unavailable()
        latest = snap["generated_at"] if snap else None
        content = snap["content"] if snap else None
        user = identity(self.server.reading_key,self.server.origin,cookie_value(self.headers.get("Cookie",""),COOKIE))
        if parsed.path == "/api/cloud/meta":
            return self.reply({"last_sync":latest})
        if parsed.path == "/api/h/session":
            return self.reply({"session_mode":"cookie","cloud":True,"backend_online":False,
                               "role":"reader" if user and snap else None,"username":user if snap else None,
                               "setup_available":False,"last_sync":latest})
        if not user:
            return self.reply({"error":"需要未過期的離線閱讀授權。"},403)
        if not content:
            return self.unavailable()
        key = query.get("id",[""])[0]
        ref = key + "@" + query.get("revision",[""])[0]
        if parsed.path == "/api/me/solutions":
            return self.reply(content["catalog"])
        if parsed.path == "/api/me/solution" and ref in content["solutions"]:
            return self.reply(content["solutions"][ref])
        if parsed.path == "/api/me/demonstrations":
            return self.reply(content["demos"].get(ref,[]))
        if parsed.path == "/api/h/research/records":
            return self.reply({"connections":[],"queue":[],"trash":[],"submissions":[],
                               "admitted":[item["card"] for item in content["research"].values()]})
        if parsed.path == "/api/h/research/record" and key in content["research"]:
            return self.reply(content["research"][key]["publication"])
        return self.reply({"error":"此內容不在離線科研快照中。"},404)

    def unavailable(self):
        return self.reply({"error":"本機研究服務離線，這項操作目前無法完成。"},503)

    def do_POST(self):
        if self.headers.get_all("Host",[]) != [urlsplit(self.server.origin).netloc]:
            return self.reply({"error":"服務地址無效。"},403)
        if self.path == "/api/h/logout" and self.headers.get_all("Origin",[]) == [self.server.origin]:
            return self.reply({"role":None},cookies=(reading_cookie(),reading_cookie(name=ONLINE_COOKIE)))
        return self.unavailable()

    do_PUT = unavailable
    do_DELETE = unavailable


class EdgeServer(ThreadingHTTPServer):
    def __init__(self, port, origin, path, key):
        super().__init__(("127.0.0.1",port),OfflineReader)
        self.origin, self.path, self.reading_key = origin, path, key
        self.cache = None

    def snapshot(self):
        try:
            info = self.path.stat()
        except FileNotFoundError:
            return None
        version = (info.st_ino,info.st_mtime_ns,info.st_size)
        cached = self.cache
        if cached and cached[0] == version:
            return cached[1]
        with self.path.open("rb") as stream:
            value = decode(stream.read(LIMIT+1))
        self.cache = version,value
        return value


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("operation",choices=("serve","ingest"))
    cli.add_argument("--snapshot",required=True,type=Path)
    cli.add_argument("--port",type=int,default=18770)
    cli.add_argument("--origin")
    cli.add_argument("--key",type=Path)
    args = cli.parse_args()
    if args.operation=="ingest":
        print(ingest(args.snapshot,sys.stdin.buffer),flush=True)
    else:
        if not args.origin or not args.key:
            cli.error("Use the cloud HTTPS origin and reading key.")
        with EdgeServer(args.port,args.origin,args.snapshot,secret(args.key)) as service:
            service.serve_forever()


if __name__ == "__main__":
    main()
