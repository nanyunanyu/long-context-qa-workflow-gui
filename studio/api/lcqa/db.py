"""Shared PostgreSQL state. Only short transactions hold locks."""

import hashlib
import json
import os
import secrets
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb as J
from psycopg_pool import ConnectionPool

DATA = Path(os.getenv("DATA_DIR", "./.studio/data"))
DATA.mkdir(parents=True, exist_ok=True)
URL = os.environ["DATABASE_URL"]
pool = ConnectionPool(
    URL, min_size=1, max_size=16, kwargs={"row_factory": dict_row}, open=False
)


@contextmanager
def tx():
    pool.open()
    with pool.connection() as c:
        yield c


def query(sql, *args):
    with tx() as c:
        return c.execute(sql, args).fetchall()


def one(sql, *args):
    rows = query(sql, *args)
    return rows[0] if rows else None


def run(sql, *args):
    with tx() as c:
        return c.execute(sql, args).rowcount


def uid():
    return secrets.token_hex(10)


def digest(val):
    return hashlib.sha256(
        json.dumps(val, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


@lru_cache
def cipher():
    env = os.getenv("LCQA_SECRET")
    if env:
        import base64

        return Fernet(base64.urlsafe_b64encode(hashlib.sha256(env.encode()).digest()))
    key = DATA / ".vault"
    if not key.exists():
        try:
            with os.fdopen(
                os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
            ) as f:
                f.write(Fernet.generate_key())
        except FileExistsError:
            pass
    return Fernet(key.read_bytes())


def get(k, default=None):
    r = one("SELECT val FROM kv WHERE key=%s", k)
    return r["val"] if r else default


def put(k, v):
    run(
        "INSERT INTO kv VALUES(%s,%s) ON CONFLICT(key) DO UPDATE SET val=excluded.val",
        k,
        J(v),
    )


def event(b, text):
    run("INSERT INTO events(batch,note) VALUES(%s,%s)", b, text[:800])


def resources(ids):
    return query(
        "SELECT * FROM materials WHERE id=ANY(%s) ORDER BY array_position(%s::text[],id)",
        ids,
        ids,
    )


def migrate():
    cipher()
    with tx() as c:
        c.execute("SELECT pg_advisory_xact_lock(76324)")
        c.execute((Path(__file__).parent / "schema.sql").read_text())
