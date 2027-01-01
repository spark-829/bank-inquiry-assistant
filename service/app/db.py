"""Every database query in one place."""
import hashlib
import re
from contextlib import contextmanager

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from . import config

pool = ConnectionPool(config.DATABASE_URL, min_size=1, max_size=10, open=False,
                      kwargs={"row_factory": dict_row, "autocommit": True, "options": "-c search_path=inquiry"},
                      check=ConnectionPool.check_connection)


def one(sql: str, *args) -> dict | None:
    with pool.connection() as conn:
        cursor = conn.execute(sql, args)
        return cursor.fetchone() if cursor.description else None


def many(sql: str, *args) -> list[dict]:
    with pool.connection() as conn:
        return conn.execute(sql, args).fetchall()


def save_message(channel: str, name: str, email: str, body: str, hidden: dict) -> tuple[str, bool]:
    """Saves a message once. Returns its id, and False if this person already sent the same text."""
    words = re.sub(r"\s+", " ", body).strip().lower()
    key = hashlib.sha256("\n".join([channel, email.lower(), words]).encode()).hexdigest()
    new = one("insert into messages (dedupe_key, channel, sender_name, sender_email, body_redacted, hidden) "
              "values (%s, %s, %s, %s, %s, %s) on conflict (dedupe_key) do nothing returning id",
              key, channel, name, email, body, Jsonb(hidden))
    row = new or one("select id from messages where dedupe_key = %s", key)
    return str(row["id"]), new is not None


@contextmanager
def only_one_at_a_time(message_id: str):
    """Two copies of the same form can arrive together. The second waits here until the first is done."""
    with pool.connection() as conn:
        conn.execute("select pg_advisory_lock(hashtextextended(%s, 0))", [message_id])
        try:
            yield
        finally:
            conn.execute("select pg_advisory_unlock(hashtextextended(%s, 0))", [message_id])


def find_transaction(ref: str | None) -> dict | None:
    if not ref:
        return None
    return one("select t.ref, t.type, t.amount, t.currency, t.status, t.created_at, c.email as owner_email "
               "from transactions t join customers c on c.id = t.customer_id where t.ref = %s", ref)


def log_step(message_id: str | None, step: str, status: str = "ok", duration_ms: int | None = None,
             tokens_in: int | None = None, tokens_out: int | None = None, cost_usd: float | None = None,
             error: str | None = None) -> None:
    one("insert into step_log (message_id, step, status, duration_ms, tokens_in, tokens_out, cost_usd, error) "
        "values (%s, %s, %s, %s, %s, %s, %s, %s)",
        message_id, step, status, duration_ms, tokens_in, tokens_out, cost_usd, error[:500] if error else None)
