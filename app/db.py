"""
Database layer.

The main target is PostgreSQL (psycopg 3). The same code also runs on SQLite for fast local tests:
queries are written in PostgreSQL syntax and adapted for SQLite with small rewrites.

Usage:
    with db.transaction() as c:
        rows = c.all("SELECT * FROM channels WHERE status = %s", ("active",))
"""
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .settings import SETTING

MIGRATION_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "migrations")
JSON_COLUMNS = {"plan", "publish_hours", "data", "ai_notes"}


class Cursor:
    """Queries within a single transaction."""

    def __init__(self, kind, connection):
        self.kind, self.b = kind, connection

    def _sql(self, sql):
        if self.kind == "sqlite":
            sql = sql.replace("%s", "?")
            sql = re.sub(r"FOR UPDATE( SKIP LOCKED)?", "", sql, flags=re.I)
            sql = re.sub(r"\bnow\(\)", "CURRENT_TIMESTAMP", sql, flags=re.I)
            sql = re.sub(r"::jsonb", "", sql)
        return sql

    def _param(self, params):
        out = []
        for p in params or ():
            if isinstance(p, (dict, list)):
                p = json.dumps(p, ensure_ascii=False)
            elif isinstance(p, datetime) and self.kind == "sqlite":
                p = p.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            out.append(p)
        return out

    @staticmethod
    def _line(r):
        if r is None:
            return None
        d = dict(r)
        for k in JSON_COLUMNS & d.keys():
            if isinstance(d[k], str):
                d[k] = json.loads(d[k])
        return d

    def run(self, sql, params=()):
        cur = self.b.cursor()
        p = self._param(params)
        if self.kind == "sqlite":
            cur.execute(self._sql(sql), p)
        else:
            cur.execute(self._sql(sql), p or None)   # None: the driver doesn't interpret % signs in the SQL
        return cur

    def all(self, sql, params=()):
        return [self._line(r) for r in self.run(sql, params).fetchall()]

    def one(self, sql, params=()):
        return self._line(self.run(sql, params).fetchone())

    def value(self, sql, params=()):
        r = self.run(sql, params).fetchone()
        return None if r is None else list(dict(r).values())[0]


def _connect():
    if SETTING.db_kind == "sqlite":
        os.makedirs(os.path.dirname(SETTING.sqlite_path), exist_ok=True)
        b = sqlite3.connect(SETTING.sqlite_path, timeout=30)
        b.row_factory = sqlite3.Row
        b.execute("PRAGMA foreign_keys = ON")
        b.execute("PRAGMA journal_mode = WAL")
        return b
    import psycopg
    from psycopg.rows import dict_row
    return psycopg.connect(host=SETTING.db_host, port=SETTING.db_port, user=SETTING.db_user,
                           password=SETTING.db_password, dbname=SETTING.db_name, row_factory=dict_row,
                           connect_timeout=10)


@contextmanager
def transaction():
    """Opens a transaction: on error everything is rolled back, otherwise it is committed."""
    b = _connect()
    try:
        yield Cursor(SETTING.db_kind, b)
        b.commit()
    except Exception:
        b.rollback()
        raise
    finally:
        b.close()


# ---------------------------------------------------------------- setup and migrations
def _sqlite_ddl(sql):
    sql = re.sub(r"BIGSERIAL PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT", sql)
    sql = re.sub(r"\bJSONB\b", "TEXT", sql)
    sql = re.sub(r"\bTIMESTAMPTZ\b", "TIMESTAMP", sql)
    sql = re.sub(r"DEFAULT now\(\)", "DEFAULT CURRENT_TIMESTAMP", sql)
    return sql


def create_database():
    """Creates the database in PostgreSQL if it doesn't exist (SQLite creates its file automatically)."""
    if SETTING.db_kind == "sqlite":
        return False
    import psycopg
    from psycopg import sql as psql
    with psycopg.connect(host=SETTING.db_host, port=SETTING.db_port, user=SETTING.db_user,
                         password=SETTING.db_password, dbname="postgres", autocommit=True,
                         connect_timeout=10) as b:
        var = b.execute("SELECT 1 FROM pg_database WHERE datname = %s", (SETTING.db_name,)).fetchone()
        if var:
            return False
        b.execute(psql.SQL("CREATE DATABASE {} ENCODING 'UTF8'").format(psql.Identifier(SETTING.db_name)))
        return True


def apply_migrations(log=print):
    """Applies the numbered .sql files in the migrations/ folder in order, each only once."""
    with transaction() as c:
        c.run("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, "
                   "name TEXT NOT NULL, applied TIMESTAMPTZ NOT NULL DEFAULT now())"
                   if SETTING.db_kind != "sqlite" else
                   "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, "
                   "name TEXT NOT NULL, applied TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)")
        applied = {r["version"] for r in c.all("SELECT version FROM schema_migrations")}
    files = sorted(f for f in os.listdir(MIGRATION_FOLDER) if re.match(r"^\d{3}_.*\.sql$", f))
    fresh = 0
    for f in files:
        version = int(f[:3])
        if version in applied:
            continue
        sql = open(os.path.join(MIGRATION_FOLDER, f), encoding="utf-8").read()
        # "-- @postgres ... -- @end" and "-- @sqlite ... -- @end" blocks only run on that database
        other = "postgres" if SETTING.db_kind == "sqlite" else "sqlite"
        sql = re.sub(r"--\s*@" + other + r"\b.*?--\s*@end", "", sql, flags=re.S)
        if SETTING.db_kind == "sqlite":
            sql = _sqlite_ddl(sql)
        commands = [s.strip() for s in re.sub(r"--[^\n]*", "", sql).split(";") if s.strip()]
        with transaction() as c:
            for k in commands:
                c.run(k)
            c.run("INSERT INTO schema_migrations (version, name) VALUES (%s, %s)", (version, f))
        log(f"  migration applied: {f}")
        fresh += 1
    return fresh


def take_time(v):
    """Converts a time coming from the database to a timezone-aware datetime (PostgreSQL and SQLite)."""
    if v is None:
        return None
    if not isinstance(v, datetime):
        v = datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
    return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
