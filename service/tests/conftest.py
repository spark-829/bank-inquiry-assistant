import os
import sys
import time
from pathlib import Path

import psycopg
import pytest

ROOT = Path(__file__).resolve().parents[2]
ADMIN_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:55432/inquiry_test")
APP_PASSWORD = "test_only"
os.environ.update(
    DATABASE_URL=psycopg.conninfo.make_conninfo(ADMIN_URL, user="inquiry_app", password=APP_PASSWORD),
    SERVICE_TOKEN="test-token", AI_API_KEY="test", TELEGRAM_CHAT_ID="42", SEED_DIR=str(ROOT / "db/seed"),
    DATA_DIR=str(ROOT / "data"), MAX_MESSAGES_PER_HOUR="1000", N8N_WEBHOOK_URL="")
sys.path.insert(0, str(ROOT / "service"))

from fastapi.testclient import TestClient  # noqa: E402

from app import ai, seed  # noqa: E402
from app.main import app  # noqa: E402

TABLES = "messages, extractions, approvals, crm_links, step_log, audit_marks"


@pytest.fixture(scope="session")
def admin():
    """The database owner. The app itself signs in as inquiry_app, so the tests also prove its limits."""
    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        assert "test" in conn.info.dbname, "refusing to touch a database that is not a test database"
        for path in sorted((ROOT / "supabase/migrations").glob("*.sql")):
            conn.execute(path.read_text())
            conn.execute(path.read_text())  # every migration must be safe to run twice
        conn.execute(f"alter role inquiry_app login password '{APP_PASSWORD}'")
        seed.load(conn)
        conn.execute("set search_path = inquiry")
        yield conn


@pytest.fixture(scope="session")
def running_app(admin):
    with TestClient(app, headers={"X-Service-Token": "test-token"}) as c:
        yield c


@pytest.fixture
def client(admin, running_app):
    admin.execute(f"truncate {TABLES} cascade")
    return running_app


class FakeAi:
    """Stands in for DeepSeek, so tests cost nothing. Remembers everything it was sent."""

    def __init__(self):
        self.answers, self.seen = [], []
        self.default, self.delay = answer(), 0

    def __call__(self, system, user):
        self.seen.append(system + user)
        time.sleep(self.delay)
        reply = self.answers.pop(0) if self.answers else self.default
        if isinstance(reply, Exception):
            raise reply
        return reply, ai.Usage(1000, 100, 0.0002)


def answer(**changes) -> str:
    import json
    return json.dumps({"full_name": None, "email": None, "topic": "card", "urgency": "normal", "transaction_ref": None,
                       "amount": None, "currency": None, "transaction_date": None, "summary": "Card has not arrived.",
                       "missing_info": []} | changes)


@pytest.fixture
def fake_ai(monkeypatch):
    fake = FakeAi()
    monkeypatch.setattr(ai, "ask_json", fake)
    return fake
