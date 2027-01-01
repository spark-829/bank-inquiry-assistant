"""The customer form, and the API that n8n calls. n8n moves messages, this code decides what may happen to them."""
import hmac
import time
from contextlib import asynccontextmanager
from urllib.parse import parse_qs
from uuid import UUID

import httpx
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, EmailStr, Field
from starlette.concurrency import run_in_threadpool

from . import cards, config, db, pages, report
from .extract import Extraction, extract
from .redact import one_line, redact


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.pool.open()
    yield
    db.pool.close()


def check_token(x_service_token: str = Header("")) -> None:
    if not config.SERVICE_TOKEN or not hmac.compare_digest(x_service_token.encode(), config.SERVICE_TOKEN.encode()):
        raise HTTPException(401, "wrong or missing X-Service-Token")


app = FastAPI(title="Bank Inquiry Assistant", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
private = [Depends(check_token)]


@app.exception_handler(RequestValidationError)
async def hide_rejected_input(_: Request, error: RequestValidationError) -> JSONResponse:
    # FastAPI normally repeats the input in the error, which could put a card number in n8n's logs.
    return JSONResponse({"detail": [{"field": str(e["loc"][-1]), "problem": e["type"]} for e in error.errors()]}, 422)


@app.get("/health")
def health() -> dict:
    db.one("select 1 as ok")
    return {"ok": True}


# --- 1. Receive, hide, sort ---------------------------------------------------------------------

class Inquiry(BaseModel):
    full_name: str = Field(min_length=1, max_length=500)
    email: EmailStr
    message: str = Field(min_length=1, max_length=100_000)
    channel: str = Field("web_form", max_length=40)


MAX_SAVED_CHARS = 20_000


def receive(inquiry: Inquiry) -> str:
    """Hides secrets and saves the message. Nothing outside this function ever holds the original text."""
    start = time.monotonic()
    # Hide first, cut second. The other way round could cut a card number in half and leave it readable.
    body, hidden = redact(inquiry.message)
    name = one_line(redact(inquiry.full_name)[0])
    if "card" in redact(inquiry.email)[1]:
        raise HTTPException(422, "the email holds a card number")
    if not body.strip() or not name:
        raise HTTPException(422, "the message or name is empty")
    if db.one("select count(*) as n from messages where created_at > now() - interval '1 hour'"
              )["n"] >= config.MAX_MESSAGES_PER_HOUR:
        raise HTTPException(429, "too many messages this hour")
    message_id, new = db.save_message(inquiry.channel, name[:200], inquiry.email,
                                      body.strip()[:MAX_SAVED_CHARS], hidden)
    db.log_step(message_id, "hide_and_save" if new else "repeat_ignored", duration_ms=_ms(start))
    return message_id


@app.get("/form")
def show_form() -> HTMLResponse:
    return pages.form()


@app.post("/form")
async def send_form(request: Request, later: BackgroundTasks) -> HTMLResponse:
    """The customer's form. It answers as soon as the message is safely stored, then n8n takes over."""
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > 400_000:
            return pages.problem("That message is too long. Please shorten it.", 413)
    try:
        fields = {k: v[0] for k, v in parse_qs(raw.decode(), max_num_fields=10).items()}
        inquiry = Inquiry(full_name=fields.get("full_name", ""), email=fields.get("email", ""),
                          message=fields.get("message", ""))
        message_id = await run_in_threadpool(receive, inquiry)
    except HTTPException as e:
        if e.status_code == 429:
            return pages.problem("We are getting too many messages right now. Please try again in an hour.", 429)
        return pages.problem("Please fill in your name, email and message.", 422)
    except ValueError:  # includes pydantic's ValidationError
        return pages.problem("Please check your name, email and message.", 422)
    later.add_task(wake_n8n, message_id)
    return pages.thanks()


def wake_n8n(message_id: str) -> None:
    """Passes on only the id. If n8n is down the message is already saved, and the sweep picks it up later."""
    if not config.N8N_WEBHOOK_URL:
        return
    try:
        httpx.post(config.N8N_WEBHOOK_URL, json={"message_id": message_id}, timeout=10,
                   headers={"X-Service-Token": config.SERVICE_TOKEN}).raise_for_status()
    except httpx.HTTPError as e:
        db.log_step(message_id, "wake_n8n", "failed", error=type(e).__name__)


@app.post("/triage", dependencies=private)
def triage(inquiry: Inquiry) -> dict:
    """Receives and sorts in one call, for other channels and for tests."""
    return sort_now(UUID(receive(inquiry)))


@app.post("/messages/{message_id}/sort", dependencies=private)
def sort_now(message_id: UUID) -> dict:
    if not db.one("select 1 as found from messages where id = %s", message_id):
        raise HTTPException(404, "unknown message")
    sorted_now = sort_message(str(message_id))
    # Empty if another call is sorting this message right now.
    details = db.one("select topic, urgency, full_name, email, transaction_ref, amount, currency, transaction_date, "
                     "summary, missing_info, needs_review from extractions where message_id = %s", message_id)
    return {"message_id": str(message_id), "duplicate": not sorted_now, "details": details}


def sort_message(message_id: str) -> bool:
    """Runs the AI once per message. Returns False if it is already done, or being done right now."""
    row = db.one("update messages set sort_expires_at = now() + interval '3 minutes' where id = %s "
                 "and status = 'received' and (sort_expires_at is null or sort_expires_at < now()) "
                 "returning body_redacted", message_id)
    if not row:
        return False
    start = time.monotonic()
    result, usage, error = extract(row["body_redacted"])
    db.log_step(message_id, "extract", "failed" if error else "ok", _ms(start), usage.tokens_in, usage.tokens_out,
                usage.cost_usd, error)
    columns = list(Extraction.model_fields)
    db.one(f"insert into extractions (message_id, needs_review, model, {', '.join(columns)}) "
           f"values (%s, %s, %s, {', '.join(['%s'] * len(columns))}) on conflict (message_id) do nothing",
           message_id, error is not None, config.AI_MODEL, *[getattr(result, c) for c in columns])
    db.one("update messages set status = 'triaged' where id = %s and status = 'received'", message_id)
    return True


# --- 2. Ask a person ----------------------------------------------------------------------------

MESSAGE_WITH_DETAILS = """
    select m.*, e.needs_review, e.topic, e.urgency, e.transaction_ref, e.summary, e.missing_info
    from messages m join extractions e on e.message_id = m.id where m.id = %s"""


@app.post("/messages/{message_id}/ask", dependencies=private)
def ask(message_id: UUID) -> dict:
    """Gives n8n the Telegram text. Only one caller gets it, so Vic is never asked twice at the same time."""
    row = db.one(MESSAGE_WITH_DETAILS, message_id)
    if not row:
        return {"ask": False}  # not sorted yet, the sweep comes back for it
    if row["times_asked"] >= 3:
        wait = config.REMIND_LATER_MINUTES
    else:
        wait = config.REMIND_URGENT_MINUTES if row["urgency"] == "urgent" else config.REMIND_MINUTES
    claimed = db.one(
        "update messages set status = 'waiting', times_asked = times_asked + 1, "
        "ask_expires_at = now() + make_interval(mins => %s) "
        "where id = %s and status in ('triaged', 'waiting') and (ask_expires_at is null or ask_expires_at < now()) "
        "returning id", wait + 10, message_id)
    if not claimed:
        return {"ask": False}
    start = time.monotonic()
    found = db.find_transaction(row["transaction_ref"])
    db.log_step(message_id, "find_transaction", duration_ms=_ms(start))
    db.log_step(message_id, "ask_person")
    return {"ask": True, "message_id": str(message_id), "chat_id": config.TELEGRAM_CHAT_ID, "wait_minutes": wait,
            "ask_number": row["times_asked"] + 1,
            "text": cards.approval_text(row, found)}


class AskFailed(BaseModel):
    error: str = Field("", max_length=2000)


@app.post("/messages/{message_id}/ask-failed", dependencies=private)
def ask_failed(message_id: UUID, body: AskFailed) -> dict:
    """Telegram was down. Put the message back so the sweep tries again."""
    db.one("update messages set status = 'triaged', ask_expires_at = null, times_asked = greatest(times_asked - 1, 0) "
           "where id = %s and status = 'waiting'", message_id)
    db.log_step(message_id, "ask_person", "failed", error=body.error)
    return {"ok": True}


class Decision(BaseModel):
    approved: bool | None  # None means nobody answered in time
    ask_number: int | None = None


@app.post("/messages/{message_id}/decision", dependencies=private)
def decide(message_id: UUID, body: Decision) -> dict:
    if body.approved is None:
        # Never decide for the person. Clear the timer, and the sweep sends a reminder.
        # If a newer question is already out, leave its timer alone.
        db.one("update messages set ask_expires_at = null where id = %s and status = 'waiting' "
               "and times_asked = coalesce(%s, times_asked)", message_id, body.ask_number)
        return {"save": False, "decision": None}
    wanted = "approved" if body.approved else "rejected"
    with db.pool.connection() as conn, conn.transaction():
        row = conn.execute("select status from messages where id = %s for update", [message_id]).fetchone()
        if not row:
            raise HTTPException(404, "unknown message")
        if row["status"] == "waiting":
            conn.execute("insert into approvals (message_id, decision, decided_by) values (%s, %s, 'telegram')",
                         [message_id, wanted])
            conn.execute("update messages set status = %s, next_save_at = now() + interval '5 minutes' where id = %s",
                         [wanted, message_id])
    saved = db.one("select decision from approvals where message_id = %s", message_id)
    if not saved:
        raise HTTPException(409, "nobody was asked about this message yet")
    # The first answer wins. A second tap on an old message changes nothing.
    decision = saved["decision"]
    if row["status"] == "waiting":
        waited = db.one("select extract(epoch from now() - min(created_at)) * 1000 as ms from step_log "
                        "where message_id = %s and step = 'ask_person' and status = 'ok'", message_id)["ms"]
        db.log_step(message_id, f"person_{decision}", duration_ms=min(int(waited or 0), 2_000_000_000))
    return {"save": decision == "approved", "decision": decision}


# --- 3. Save to HubSpot -------------------------------------------------------------------------

@app.get("/messages/{message_id}/hubspot", dependencies=private)
def hubspot(message_id: UUID) -> dict:
    """n8n can only get the HubSpot fields from here, and only when a person approved."""
    approval = db.one("select decision from approvals where message_id = %s", message_id)
    if not approval or approval["decision"] != "approved":
        raise HTTPException(403, "not approved")
    if db.one("select 1 as done from crm_links where message_id = %s", message_id):
        return {"save": False}
    row = db.one(MESSAGE_WITH_DETAILS, message_id)
    known = db.one("select 1 as known from crm_links l join messages m on m.id = l.message_id "
                   "where lower(m.sender_email) = lower(%s) limit 1", row["sender_email"])
    db.log_step(message_id, "hubspot_start")
    return {"save": True, "message_id": str(message_id), **cards.hubspot_fields(row, known is not None)}


class Saved(BaseModel):
    contact_id: str = Field(pattern=r"^\d+$")
    ticket_id: str = Field(pattern=r"^\d+$")


@app.post("/messages/{message_id}/saved", dependencies=private)
def saved(message_id: UUID, body: Saved) -> dict:
    approval = db.one("select decision from approvals where message_id = %s", message_id)
    if not approval or approval["decision"] != "approved":
        raise HTTPException(403, "not approved")
    db.one("insert into crm_links (message_id, hubspot_contact_id, hubspot_ticket_id) values (%s, %s, %s) "
           "on conflict (message_id) do nothing", message_id, body.contact_id, body.ticket_id)
    db.one("update messages set status = 'saved' where id = %s and status = 'approved'", message_id)
    took = db.one("select extract(epoch from now() - max(created_at)) * 1000 as ms from step_log "
                  "where message_id = %s and step = 'hubspot_start'", message_id)["ms"]
    db.log_step(message_id, "hubspot_save", duration_ms=min(int(took or 0), 2_000_000_000))
    return {"ok": True}


class SaveFailed(BaseModel):
    error: str = Field("", max_length=2000)


@app.post("/messages/{message_id}/save-failed", dependencies=private)
def save_failed(message_id: UUID, body: SaveFailed) -> dict:
    db.log_step(message_id, "hubspot_save", "failed", error=body.error)
    # After each failure wait twice as long before the next try, up to about five hours.
    row = db.one("update messages set save_failures = save_failures + 1, "
                 "next_save_at = now() + make_interval(mins => 5 * (2 ^ least(save_failures, 6))::int) "
                 "where id = %s returning save_failures", message_id)
    if not row:
        raise HTTPException(404, "unknown message")
    return {"tell": row["save_failures"] == 1, "chat_id": config.TELEGRAM_CHAT_ID,
            "text": cards.html_safe(f"HubSpot did not save inquiry {message_id}. Your approval is kept and it will be "
                                    f"tried again by itself. Error: {body.error[:300]}")}


# --- 4. Pick up anything that got stuck ---------------------------------------------------------

@app.post("/sweep", dependencies=private)
def sweep() -> list[dict]:
    """n8n calls this every five minutes. Returns the messages that need a next step."""
    unsorted = [r["id"] for r in db.many("select id from messages where status = 'received' "
                                         "and created_at < now() - interval '3 minutes' order by created_at limit 3")]
    for message_id in unsorted:
        try:
            sort_message(str(message_id))
        except Exception as e:  # one bad message must not hold up the others
            db.log_step(str(message_id), "extract", "failed", error=type(e).__name__)
    # Urgent first. Only messages whose first ask never went out, or whose wait ran out.
    to_ask = db.many("""
        select m.id from messages m join extractions e on e.message_id = m.id
        where (m.status = 'triaged' and (e.created_at < now() - interval '1 minute' or m.id = any(%s)))
           or (m.status = 'waiting' and (m.ask_expires_at is null or m.ask_expires_at < now()))
        order by array_position(array['urgent', 'soon', 'normal'], e.urgency), m.created_at limit 20""",
                     unsorted)
    to_save = db.many("select id from messages where status = 'approved' and next_save_at < now() "
                      "order by next_save_at limit 20")
    return ([{"message_id": str(r["id"]), "next": "ask"} for r in to_ask]
            + [{"message_id": str(r["id"]), "next": "save"} for r in to_save])


# --- 5. Daily check -----------------------------------------------------------------------------

@app.get("/daily-check", dependencies=private)
def daily_check_search() -> dict:
    """The HubSpot search that n8n should run."""
    return report.hubspot_search()


class HubSpotTickets(BaseModel):
    total: int | None = None
    results: list[dict] = []
    error: str | None = Field(None, max_length=2000)


@app.post("/daily-check", dependencies=private)
def daily_check(found: HubSpotTickets) -> dict:
    ok, text = report.write(found.total, found.results, found.error)
    return {"ok": ok, "chat_id": config.TELEGRAM_CHAT_ID, "text": text}


def _ms(start: float) -> int:
    return round((time.monotonic() - start) * 1000)
