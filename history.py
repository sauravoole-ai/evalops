"""Anonymous history. The browser holds a random capability; the database stores its hash."""
import hashlib
import json
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

COOKIE = "evalops_history"
TTL = 7 * 24 * 3600
MAX_REPORTS = 40
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}\Z")
STORE_ERRORS = (sqlite3.Error, psycopg.Error)


def valid_token(value):
    return value if value and TOKEN.fullmatch(value) else None


def new_token():
    return secrets.token_urlsafe(32)


def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def redact_finding(item):
    return {**{key: value for key, value in item.items() if key not in {"evidence", "expected"}}, "evidence": None}


def summary(report):
    """Persist scoring facts without candidate names, excerpts, or raw inputs."""
    result = {**report, "results": []}
    for index, entry in enumerate(report["results"], 1):
        stored = {key: value for key, value in entry.items() if key not in {"criteria", "suspected_risks"}}
        stored["name"] = f"Candidate {index}"
        stored["risk_leads"] = len(entry.get("suspected_risks", []))
        stored["criteria"] = [
            {**criterion, "findings": [redact_finding(item) for item in criterion["findings"]]}
            for criterion in entry["criteria"]
        ]
        result["results"].append(stored)
    return result


class History:
    def __init__(self, database_url: str | None, sqlite_path: Path):
        self.database_url = database_url
        self.sqlite_path = sqlite_path

    @contextmanager
    def connect(self):
        if self.database_url:
            with psycopg.connect(self.database_url, connect_timeout=5, row_factory=dict_row,
                                 options="-c statement_timeout=5000") as connection:
                yield connection, "%s"
        else:
            self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.sqlite_path, timeout=5)
            connection.row_factory = sqlite3.Row
            try:
                with connection:
                    yield connection, "?"
            finally:
                connection.close()

    def prepare(self):
        with self.connect() as (db, _):
            if not self.database_url:
                db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS evalops_history_v1 (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, created BIGINT NOT NULL,
                expires BIGINT NOT NULL, mode TEXT NOT NULL, candidates INTEGER NOT NULL, report TEXT NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS history_v1_owner_order ON evalops_history_v1(owner, created DESC, id)")
            db.execute("CREATE INDEX IF NOT EXISTS history_v1_expiry ON evalops_history_v1(expires)")

    def purge(self):
        with self.connect() as (db, slot):
            db.execute(f"DELETE FROM evalops_history_v1 WHERE expires <= {slot}", (int(time.time()),))

    def save(self, token, report):
        owner, uid, now = digest(token), uuid4().hex, int(time.time())
        details = json.dumps(summary(report), ensure_ascii=False, separators=(",", ":"))
        with self.connect() as (db, slot):
            if self.database_url:
                db.execute(f"SELECT pg_advisory_xact_lock({slot})",
                           (int.from_bytes(bytes.fromhex(owner[:16]), "big", signed=True),))
            db.execute(f"DELETE FROM evalops_history_v1 WHERE expires <= {slot}", (now,))
            db.execute(f"INSERT INTO evalops_history_v1 VALUES ({', '.join([slot] * 7)})",
                       (uid, owner, now, now + TTL, report["mode"], len(report["results"]), details))
            db.execute(f"""DELETE FROM evalops_history_v1 WHERE owner = {slot} AND id NOT IN (
                SELECT id FROM evalops_history_v1 WHERE owner = {slot}
                ORDER BY created DESC, CASE WHEN id = {slot} THEN 0 ELSE 1 END, id LIMIT {MAX_REPORTS}
            )""", (owner, owner, uid))
        return uid

    def list(self, token):
        with self.connect() as (db, slot):
            return [dict(row) for row in db.execute(f"""SELECT id, mode, candidates, created
                FROM evalops_history_v1 WHERE owner = {slot} AND expires > {slot}
                ORDER BY created DESC, id LIMIT {MAX_REPORTS}""", (digest(token), int(time.time()))).fetchall()]

    def get(self, token, uid):
        with self.connect() as (db, slot):
            row = db.execute(f"""SELECT report, created FROM evalops_history_v1
                WHERE owner = {slot} AND id = {slot} AND expires > {slot}""",
                             (digest(token), uid, int(time.time()))).fetchone()
            return {"report": json.loads(row["report"]), "created": row["created"]} if row else None

    def clear(self, token):
        with self.connect() as (db, slot):
            owner = digest(token)
            if self.database_url:
                db.execute(f"SELECT pg_advisory_xact_lock({slot})",
                           (int.from_bytes(bytes.fromhex(owner[:16]), "big", signed=True),))
            db.execute(f"DELETE FROM evalops_history_v1 WHERE owner = {slot}", (owner,))
