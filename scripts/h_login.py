"""Human accounts for the loopback H reader. Scholar identities live in Workspace."""
from collections import deque
from contextlib import closing
from dataclasses import dataclass
from hashlib import pbkdf2_hmac, sha256
import hmac
import os
import re
import secrets
import sqlite3
from threading import BoundedSemaphore, Lock
from time import monotonic


SESSION_LIFETIME = 8 * 60 * 60
PASSWORD_ROUNDS = 600_000
AUTH_WINDOW = 60
AUTH_LIMIT = 30
KEY = re.compile(r"[A-Za-z0-9_-]{43}")
USERNAME = re.compile(r"[a-z0-9][a-z0-9_.-]{2,31}", re.ASCII)


def first_admin_code(path):
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        code = path.read_text(encoding="ascii").strip()
    else:
        code = secrets.token_urlsafe(32)
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            stream.write(code + "\n")
    if not KEY.fullmatch(code):
        raise ValueError("Invalid first-admin setup code")
    return sha256(code.encode("ascii")).digest()


def normalize_username(username):
    if not isinstance(username, str) or not username.isascii():
        raise ValueError("帳號須使用 3～32 個英文字母、數字、點、底線或連字號。")
    username = username.strip().lower()
    if not USERNAME.fullmatch(username):
        raise ValueError("帳號須使用 3～32 個英文字母、數字、點、底線或連字號。")
    return username


def password_bytes(password):
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        raise ValueError("密碼須有 12～128 個字元。")
    try:
        return password.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("密碼包含無法讀取的字元。") from None


@dataclass(frozen=True)
class HumanAccount:
    username: str
    role: str
    private_read: bool

    def public(self):
        return {"username": self.username, "role": self.role, "private_read": self.private_read}


class HumanLogin:
    def __init__(self, directory, operator_enabled):
        self.db_path = directory / "h-accounts.sqlite3"
        self.db_path.touch(mode=0o600, exist_ok=True)
        self.operator_enabled = operator_enabled
        self.sessions = {}
        self.attempts = deque()
        self.lock = Lock()
        self.hash_slots = BoundedSemaphore(2)
        self.dummy = (secrets.token_bytes(16), secrets.token_bytes(32), PASSWORD_ROUNDS)
        with closing(self.connect()) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS accounts (
                    username TEXT PRIMARY KEY, role TEXT NOT NULL CHECK (role IN ('reader','admin')),
                    private_read INTEGER NOT NULL CHECK (private_read IN (0,1)),
                    salt BLOB NOT NULL, password_hash BLOB NOT NULL, rounds INTEGER NOT NULL
                )
            """)
        self.bootstrap_fingerprint = first_admin_code(directory / "human-admin.txt") if self.setup_available() else None

    def connect(self):
        return sqlite3.connect(self.db_path, timeout=5)

    def setup_available(self):
        if not self.operator_enabled:
            return False
        with closing(self.connect()) as db:
            return db.execute("SELECT 1 FROM accounts WHERE role='admin'").fetchone() is None

    def allow_auth_attempt(self):
        with self.lock:
            now = monotonic()
            while self.attempts and self.attempts[0] <= now - AUTH_WINDOW:
                self.attempts.popleft()
            if len(self.attempts) >= AUTH_LIMIT:
                return False
            self.attempts.append(now)
            return True

    def derive(self, password, salt, rounds):
        with self.hash_slots:
            return pbkdf2_hmac("sha256", password, salt, rounds)

    def create_account(self, username, password, *, bootstrap_code=None):
        username = normalize_username(username)
        password = password_bytes(password)
        admin = bootstrap_code is not None
        if admin:
            if not self.setup_available():
                raise FileExistsError("管理者已設定。請使用帳號密碼登入。")
            if (not isinstance(bootstrap_code, str) or not KEY.fullmatch(bootstrap_code)
                    or not self.bootstrap_fingerprint or not hmac.compare_digest(
                        sha256(bootstrap_code.encode("ascii")).digest(), self.bootstrap_fingerprint)):
                raise PermissionError("首次設定憑證有誤。")
        role = "admin" if admin else "reader"
        salt = secrets.token_bytes(16)
        fingerprint = self.derive(password, salt, PASSWORD_ROUNDS)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if admin and db.execute("SELECT 1 FROM accounts WHERE role='admin'").fetchone():
                raise FileExistsError("管理者已設定。請使用帳號密碼登入。")
            try:
                db.execute("INSERT INTO accounts VALUES (?,?,?,?,?,?)",
                           (username, role, int(admin), salt, fingerprint, PASSWORD_ROUNDS))
            except sqlite3.IntegrityError:
                raise FileExistsError("此帳號已被使用。") from None
        return self.issue(HumanAccount(username, role, admin))

    def login(self, username, password):
        try:
            username = normalize_username(username)
            password = password_bytes(password)
        except ValueError:
            return None
        with closing(self.connect()) as db:
            row = db.execute("""SELECT role,private_read,salt,password_hash,rounds
                              FROM accounts WHERE username=?""", (username,)).fetchone()
        salt, expected, rounds = row[2:] if row else self.dummy
        matches = hmac.compare_digest(self.derive(password, salt, rounds), expected)
        if not matches or row is None:
            return None
        return self.issue(HumanAccount(username, row[0], bool(row[1])))

    def issue(self, account):
        token = secrets.token_urlsafe(32)
        now = monotonic()
        with self.lock:
            self.sessions = {key: value for key, value in self.sessions.items() if value[1] > now}
            self.sessions[token] = (account.username, now + SESSION_LIFETIME)
        return {**account.public(), "session": token}

    def identity(self, token):
        if not token or not KEY.fullmatch(token):
            return None
        with self.lock:
            username, deadline = self.sessions.get(token, (None, 0))
        if deadline <= monotonic():
            return None
        with closing(self.connect()) as db:
            row = db.execute("SELECT role,private_read FROM accounts WHERE username=?", (username,)).fetchone()
        return HumanAccount(username, row[0], bool(row[1])) if row else None

    def set_private_read(self, username, enabled):
        username = normalize_username(username)
        if type(enabled) is not bool:
            raise ValueError("請選擇開放或收回閱讀權限。")
        with closing(self.connect()) as db, db:
            changed = db.execute("UPDATE accounts SET private_read=? WHERE username=? AND role='reader'",
                                 (enabled, username)).rowcount
            if changed != 1:
                raise LookupError("找不到此一般帳號。")

    def revoke(self, token):
        with self.lock:
            self.sessions.pop(token, None)

