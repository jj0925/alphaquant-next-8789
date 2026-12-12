"""Persisted human sessions in the existing 8769 account database."""
from collections import deque
from contextlib import closing
from hashlib import sha256
import secrets
from time import monotonic, time

from h_login import HumanAccount, HumanLogin, KEY, SESSION_LIFETIME, normalize_username


class FormalHumanLogin(HumanLogin):
    def __init__(self, directory, operator_enabled):
        super().__init__(directory, operator_enabled)
        self.target_attempts = {}
        with closing(self.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS human_sessions (
                fingerprint TEXT PRIMARY KEY, username TEXT NOT NULL REFERENCES accounts(username),
                expires INTEGER NOT NULL, audience TEXT NOT NULL DEFAULT 'local'
            )""")
            columns = {row[1] for row in db.execute("PRAGMA table_info(human_sessions)")}
            if "audience" not in columns:
                db.execute("ALTER TABLE human_sessions ADD COLUMN audience TEXT NOT NULL DEFAULT 'local'")
            db.execute("CREATE INDEX IF NOT EXISTS human_sessions_expiry ON human_sessions(expires)")
            db.execute("DELETE FROM human_sessions WHERE expires<=?", (int(time()),))
            db.execute("""CREATE TABLE IF NOT EXISTS human_admin_changes (
                id INTEGER PRIMARY KEY, actor TEXT NOT NULL, member TEXT NOT NULL,
                old_role TEXT NOT NULL, new_role TEXT NOT NULL, at INTEGER NOT NULL
            )""")

    def allow_attempt(self, username, route):
        if not self.allow_auth_attempt():
            return False
        if route != "/api/h/session" or not isinstance(username, str):
            return True
        now = monotonic()
        key = username.strip().lower()[:32]
        with self.lock:
            self.target_attempts = {k: v for k, v in self.target_attempts.items() if v[-1] > now - 60}
            attempts = self.target_attempts.setdefault(key, deque())
            while attempts and attempts[0] <= now - 60:
                attempts.popleft()
            if len(attempts) >= 8:
                return False
            attempts.append(now)
        return True

    def issue(self, account):
        token = secrets.token_urlsafe(32)
        now = int(time())
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM human_sessions WHERE expires<=?", (now,))
            db.execute("INSERT INTO human_sessions (fingerprint,username,expires) VALUES (?,?,?)",
                       (sha256(token.encode("ascii")).hexdigest(), account.username, now + SESSION_LIFETIME))
        return {**account.public(), "session": token}

    def bind_cloud(self, token):
        with closing(self.connect()) as db, db:
            db.execute("UPDATE human_sessions SET audience='cloud' WHERE fingerprint=?",
                       (sha256(token.encode("ascii")).hexdigest(),))

    def deadline(self, token, audience):
        if not token or not KEY.fullmatch(token):
            return 0
        with closing(self.connect()) as db:
            row = db.execute("SELECT expires FROM human_sessions WHERE fingerprint=? AND audience=?",
                             (sha256(token.encode("ascii")).hexdigest(), audience)).fetchone()
        return row[0] if row else 0

    def identity(self, token, audience="local"):
        if not token or not KEY.fullmatch(token):
            return None
        with closing(self.connect()) as db:
            row = db.execute("""SELECT a.username,a.role,a.private_read FROM human_sessions s
                JOIN accounts a ON a.username=s.username WHERE s.fingerprint=? AND s.expires>? AND s.audience=?""",
                (sha256(token.encode("ascii")).hexdigest(), int(time()), audience)).fetchone()
        return HumanAccount(row[0], row[1], bool(row[2])) if row else None

    def has_admin(self, username):
        with closing(self.connect()) as db:
            return db.execute("SELECT role FROM accounts WHERE username=?", (username,)).fetchone() == ("admin",)

    def members(self, account):
        if account.role != "admin":
            raise PermissionError("只有本機管理者可以管理成員。")
        with closing(self.connect()) as db:
            rows = [{"username": name, "role": role} for name, role in
                    db.execute("SELECT username,role FROM accounts ORDER BY role,username")]
            history = [{"actor": a, "member": m, "before": b, "after": n, "at": t}
                       for a,m,b,n,t in db.execute("""SELECT actor,member,old_role,new_role,at
                                                      FROM human_admin_changes ORDER BY id DESC LIMIT 20""")]
        return {"members": rows, "recent_changes": history, "current": account.username}

    def change_members(self, account, changes):
        if account.role != "admin":
            raise PermissionError("只有本機管理者可以管理成員。")
        if not isinstance(changes, list) or not 1 <= len(changes) <= 100:
            raise ValueError("請選擇要儲存的權限變更。")
        updates = {}
        for item in changes:
            if (not isinstance(item, dict) or set(item) != {"username", "previous", "admin"}
                    or item["previous"] not in ("reader", "admin") or type(item["admin"]) is not bool):
                raise ValueError("成員權限資料錯誤。")
            name = normalize_username(item["username"])
            if name == account.username or name in updates:
                raise ValueError("不能修改自己的權限或重複指定成員。")
            updates[name] = (item["previous"], "admin" if item["admin"] else "reader")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            actor = db.execute("SELECT role FROM accounts WHERE username=?", (account.username,)).fetchone()
            if not actor or actor[0] != "admin":
                raise PermissionError("此帳號的管理者權限已失效。")
            for name, (before, after) in updates.items():
                existing = db.execute("SELECT role FROM accounts WHERE username=?", (name,)).fetchone()
                if existing != (before,):
                    raise RuntimeError("成員權限已由其他管理者更新，請重新整理。")
                if before == after:
                    continue
                db.execute("UPDATE accounts SET role=?,private_read=? WHERE username=?", (after, int(after == "admin"), name))
                db.execute("""INSERT INTO human_admin_changes (actor,member,old_role,new_role,at)
                              VALUES (?,?,?,?,?)""", (account.username, name, before, after, int(time())))
        return self.members(account)

    def revoke(self, token):
        if token and KEY.fullmatch(token):
            with closing(self.connect()) as db, db:
                db.execute("DELETE FROM human_sessions WHERE fingerprint=?", (sha256(token.encode("ascii")).hexdigest(),))
