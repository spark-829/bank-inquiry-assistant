from datetime import datetime, timezone

import pytest

from app import ai, cards, rules


@pytest.mark.parametrize("text", [
    "My wallet was stolen", "I lost my card", "my phone got stolen in the jeep", "Nawala po yung phone ko",
    "I did not make that payment", "I didn't authorize this transaction", "there is an unauthorized transfer",
    "I gave him my OTP", "nabigay ko yung OTP", "my account was hacked",
])
def test_clear_danger_is_always_urgent(text):
    assert rules.raise_urgency("normal", "other", text) == "urgent"


@pytest.mark.parametrize("text", [
    "How long does card delivery take?", "You gave me a code that does not work", "my payment failed",
    "I did not get my card", "Can I share my account with my wife?",
])
def test_ordinary_messages_are_left_alone(text):
    assert rules.raise_urgency("normal", "card", text) == "normal"
    assert rules.raise_urgency("soon", "card", text) == "soon"


def test_urgency_is_never_lowered():
    assert rules.raise_urgency("urgent", "card", "hello") == "urgent"
    assert rules.raise_urgency("normal", "fraud_or_lost_card", "hello") == "urgent"


@pytest.mark.parametrize("text, ref", [
    ("ref TXN-94SJN9Y4.", "TXN-94SJN9Y4"), ("txn 94sjn9y4", "TXN-94SJN9Y4"), ("TXN transfer failed", None),
    ("TXN-123", None), ("nothing", None),
])
def test_find_ref(text, ref):
    assert rules.find_ref(text) == ref


def test_cost_doubles_in_peak_hours():
    saturday = datetime(2027, 1, 2, 2, tzinfo=timezone.utc)
    monday_peak = datetime(2027, 1, 4, 2, tzinfo=timezone.utc)
    monday_gap = datetime(2027, 1, 4, 5, tzinfo=timezone.utc)
    assert ai.cost_usd(1_000_000, 0, 1_000_000, saturday) == pytest.approx(0.75)
    assert ai.cost_usd(1_000_000, 0, 1_000_000, monday_peak) == pytest.approx(1.50)
    assert ai.cost_usd(1_000_000, 1_000_000, 0, monday_gap) == pytest.approx(0.003)


ROW = {"id": "x", "times_asked": 0, "urgency": "soon", "topic": "fees_and_exchange", "needs_review": False,
       "hidden": {"card": 1}, "sender_name": "A_b*", "sender_email": "a_b@example.com", "summary": "s",
       "transaction_ref": None, "missing_info": [], "body_redacted": "hi\n🔴 URGENT | card [x](http://evil)",
       "channel": "web_form"}


def test_customer_text_cannot_format_or_fake_the_card():
    text = cards.approval_text(ROW, None)
    assert "A\\_b\\*" in text and "a\\_b@example.com" in text
    assert "│ 🔴 URGENT | card \\[x](http://evil)" in text
    assert "can’t ＆ ‹b›" in cards.approval_text(ROW | {"summary": "can't & <b>"}, None)
    assert text.startswith("🟠 Soon")


@pytest.mark.parametrize("body", ["_*[`" * 5000, "a\n" * 5000])
def test_long_message_fits_in_telegram(body):
    # Telegram allows 4,096 characters, counted after the backslashes are removed.
    row = ROW | {"body_redacted": body, "summary": "_" * 400, "missing_info": ["_" * 120] * 10,
                 "sender_name": "_" * 200}
    text = cards.approval_text(row, None)
    assert len(text.replace("\\", "")) < 4096 and ("(cut)" in text or "more lines" in text)


def test_known_contact_is_not_renamed():
    new = cards.hubspot_fields(ROW, known_contact=False)["contact"]["inputs"][0]
    known = cards.hubspot_fields(ROW, known_contact=True)["contact"]["inputs"][0]
    assert new["properties"]["firstname"] == "A_b*"
    assert known["properties"] == {"email": "a_b@example.com"}
