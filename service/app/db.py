"""Every database query in one place."""
import hashlib
import re
import time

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


def save_message(channel: str, name: str, email: str, body: str, hidden: dict, started: float) -> str:
    """Saves a message. Returns its id, or the earlier id if this person sent the same text in the last day."""
    words = re.sub(r"\s+", " ", body).strip().lower()
    key = hashlib.sha256("\n".join([channel, email.lower(), words]).encode()).hexdigest()
    with pool.connection() as conn, conn.transaction():
        # Two copies of the same form can arrive together. The second waits here until the first is saved.
        conn.execute("select pg_advisory_xact_lock(hashtextextended(%s, 0))", [key])
        old = conn.execute("select id from messages where dedupe_key = %s and created_at > now() - interval '1 day' "
                           "order by created_at desc limit 1", [key]).fetchone()
        new = None if old else conn.execute(
            "insert into messages (dedupe_key, channel, sender_name, sender_email, body_redacted, hidden) "
            "values (%s, %s, %s, %s, %s, %s) returning id",
            [key, channel, name, email, body, Jsonb(hidden)]).fetchone()
        # Logged together with the message, so a crash can't leave a message with no log entry.
        conn.execute("insert into step_log (message_id, step, status, duration_ms) values (%s, %s, 'ok', %s)",
                     [(old or new)["id"], "repeat_ignored" if old else "hide_and_save",
                      int((time.monotonic() - started) * 1000)])
    return str((old or new)["id"])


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
