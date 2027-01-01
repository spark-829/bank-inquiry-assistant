"""Checks each key in .env, and adds the HubSpot fields the project needs. Safe to run again.

docker compose run --rm check               test everything
docker compose run --rm check telegram-id   find your Telegram chat id
"""
import os
import sys

import httpx

from . import ai

HUB = "https://api.hubapi.com/crm"
VERSION = "2026-03"
FIELDS = [("inquiry_id", "Inquiry ID"), ("topic", "Topic"), ("urgency", "Urgency"),
          ("transaction_ref", "Transaction reference"), ("ai_summary", "AI summary"), ("source_channel", "Source channel")]


class CheckFailed(Exception):
    pass


def _env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise CheckFailed(f"{name} is empty in .env")
    return value


def _call(method: str, url: str, allow: tuple[int, ...] = (), **kwargs) -> httpx.Response:
    try:
        response = httpx.request(method, url, timeout=20, **kwargs)
    except httpx.HTTPError as e:
        # The Telegram address holds the bot token, so never print the address.
        raise CheckFailed(f"could not connect ({type(e).__name__})") from None
    if response.is_success or response.status_code in allow:
        return response
    try:
        body = response.json()
        reason = body.get("description") or body.get("message") or ""
    except ValueError:
        reason = ""
    raise CheckFailed(f"HTTP {response.status_code} {reason}".strip())


def _telegram(method: str, **body) -> dict:
    return _call("POST", f"https://api.telegram.org/bot{_env('TELEGRAM_BOT_TOKEN')}/{method}", json=body).json()


def telegram_id() -> None:
    chats = {}
    for update in _telegram("getUpdates")["result"]:
        chat = (update.get("message") or {}).get("chat")
        if chat:
            chats[chat["id"]] = chat.get("first_name") or chat.get("title") or ""
    if not chats:
        raise CheckFailed("no messages found. Open your bot in Telegram, send it any message, then run this again")
    for chat_id, name in chats.items():
        print(f"TELEGRAM_CHAT_ID={chat_id}   ({name})")


def check_ai() -> str:
    _env("AI_API_KEY")
    try:
        answer, usage = ai.ask_json('Answer with the JSON object {"ok": true} and nothing else.', "{}")
    except ai.AiError as e:
        raise CheckFailed(str(e)) from None
    return f"answered {answer.strip()} using {usage.tokens_in + usage.tokens_out} tokens"


def check_telegram() -> str:
    _telegram("sendMessage", chat_id=_env("TELEGRAM_CHAT_ID"),
              text="Test from the Bank Inquiry Assistant. The button should open n8n, on your PC only.",
              reply_markup={"inline_keyboard": [[{"text": "Open n8n", "url": "http://127.0.0.1:5678/"}]]})
    return "sent you a test message with a button"


def check_hubspot() -> str:
    headers = {"Authorization": f"Bearer {_env('HUBSPOT_SERVICE_KEY')}"}
    added = 0
    for name, label in FIELDS:
        # 409 means the field is already there.
        made = _call("POST", f"{HUB}/properties/{VERSION}/tickets", allow=(409,), headers=headers, json={
            "name": name, "label": label, "groupName": "ticketinformation", "type": "string",
            "fieldType": "textarea" if name == "ai_summary" else "text", "hasUniqueValue": name == "inquiry_id"})
        added += made.status_code == 201
    unique = _call("GET", f"{HUB}/properties/{VERSION}/tickets/inquiry_id", headers=headers).json()
    if not unique.get("hasUniqueValue"):
        raise CheckFailed("the ticket field inquiry_id exists but is not set to unique values. Delete it in HubSpot "
                          "and run this again, because duplicates can't be stopped without it")
    # Make one of each record, then move it to HubSpot's recycle bin.
    made = {"contacts": {"email": "setup.check@example.com"},
            "tickets": {"subject": "Setup check, safe to delete", "hs_pipeline": "0", "hs_pipeline_stage": "1"},
            "deals": {"dealname": "Setup check, safe to delete", "pipeline": "default",
                      "dealstage": "appointmentscheduled"}}
    for kind, properties in made.items():
        path = f"{HUB}/objects/{VERSION}/{kind}"
        try:
            record = _call("POST", path, allow=(409,) if kind == "contacts" else (), headers=headers,
                           json={"properties": properties})
            if record.status_code != 409:
                _call("DELETE", f"{path}/{record.json()['id']}", headers=headers)
        except CheckFailed as e:
            raise CheckFailed(f"{kind}: {e}") from None
    return f"{added} fields added, {len(FIELDS) - added} already there. Can create contacts, tickets and deals"


def main() -> int:
    if sys.argv[1:] == ["telegram-id"]:
        try:
            telegram_id()
        except CheckFailed as e:
            print(f"Telegram: {e}")
            return 1
        return 0
    failed = 0
    for name, check in [("DeepSeek", check_ai), ("Telegram", check_telegram), ("HubSpot", check_hubspot)]:
        try:
            print(f"OK      {name}: {check()}")
        except CheckFailed as e:
            failed += 1
            print(f"FAILED  {name}: {e}")
    print("\nAll keys work." if not failed else f"\n{failed} to fix in .env, then run this again.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
