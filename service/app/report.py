"""The daily check. Compares our records with HubSpot, and proves the audit log was not changed.

Banks call the first part reconciliation: two systems should agree, and a person is told when they don't.
"""
from datetime import datetime, timedelta, timezone

from . import db
from .cards import html_safe

DAYS = 7
MAX_TICKETS = 200  # the most HubSpot returns in one search


def hubspot_search() -> dict:
    since = datetime.now(timezone.utc) - timedelta(days=DAYS)
    return {"limit": MAX_TICKETS, "properties": ["inquiry_id"],
            "sorts": [{"propertyName": "createdate", "direction": "DESCENDING"}],
            "filterGroups": [{"filters": [
                {"propertyName": "inquiry_id", "operator": "HAS_PROPERTY"},
                {"propertyName": "createdate", "operator": "GTE", "value": str(int(since.timestamp() * 1000))}]}]}


def _compare(total: int | None, tickets: list[dict]) -> list[str]:
    if total is None or total > len(tickets):
        return [f"HubSpot has {total} tickets but sent {len(tickets)}, so they were not all checked"]
    ours = {str(r["message_id"]): r["hubspot_ticket_id"]
            for r in db.many("select message_id, hubspot_ticket_id from crm_links")}
    theirs = {str((t.get("properties") or {}).get("inquiry_id")): str(t.get("id")) for t in tickets}
    unknown = [ticket for inquiry, ticket in theirs.items() if ours.get(inquiry) != ticket]
    # Leave out the last 15 minutes, because new tickets take a moment to show up in HubSpot's search.
    recent = db.many("select message_id from crm_links where saved_at < now() - interval '15 minutes' "
                     "and saved_at > now() - make_interval(days => %s)", DAYS - 1)
    gone = [str(r["message_id"]) for r in recent if str(r["message_id"]) not in theirs]
    problems = []
    if unknown:
        problems.append(f"{len(unknown)} HubSpot tickets have no approval on record: {', '.join(unknown[:5])}")
    if gone:
        problems.append(f"{len(gone)} saved tickets are missing from HubSpot: {', '.join(gone[:5])}")
    return problems


def _missing_log_rows() -> list[str]:
    """The chain alone can't show that the newest rows were deleted. These two checks can."""
    problems = []
    # Every mark is compared each time, so the alarm stays on until the database owner has looked into it.
    gone = db.many("""select k.step_id from audit_marks k where not exists (
        select 1 from step_log s where s.id = k.step_id and s.hash = k.hash) order by k.id""")
    if gone:
        problems.append(f"Audit log entry {gone[0]['step_id']} was there at an earlier check and is now gone or different")
    unlogged = db.one("""
        select count(*) as n from messages m where not exists (
            select 1 from step_log s where s.message_id = m.id and s.step = 'hide_and_save')
          or exists (select 1 from approvals a where a.message_id = m.id and not exists (
            select 1 from step_log s where s.message_id = m.id and s.step = 'person_' || a.decision))""")["n"]
    if unlogged:
        problems.append(f"{unlogged} messages have no log entry for being received or decided")
    return problems


def write(total: int | None, tickets: list[dict], error: str | None) -> tuple[bool, str]:
    problems = [f"HubSpot could not be checked: {error[:200]}"] if error else _compare(total, tickets)
    breaks = db.many("select id, problem from audit_breaks() order by id limit 5")
    problems += [f"Audit log entry {b['id']}: {b['problem']}" for b in breaks]
    problems += _missing_log_rows()
    open_work = db.one("""
        select count(*) filter (where m.status = 'approved' and a.decided_at < now() - interval '1 hour') as stuck,
               count(*) filter (where m.status in ('received', 'triaged', 'waiting')
                                and m.created_at < now() - interval '1 day') as waiting
        from messages m left join approvals a on a.message_id = m.id""")
    if open_work["stuck"]:
        problems.append(f"{open_work['stuck']} approved messages are still not in HubSpot")
    if open_work["waiting"]:
        problems.append(f"{open_work['waiting']} messages have waited more than a day for a person")
    day = db.one("""
        select (select count(*) from messages where created_at > now() - interval '1 day') as received,
               (select count(*) from crm_links where saved_at > now() - interval '1 day') as saved,
               (select count(*) from step_log where status = 'failed' and created_at > now() - interval '1 day') as failed,
               (select coalesce(sum(cost_usd), 0) from step_log where created_at > now() - interval '1 day') as cost""")
    db.log_step(None, "daily_check", "failed" if problems else "ok", error="; ".join(problems) or None)
    last = db.one("select id, hash from step_log order by id desc limit 1")
    db.one("insert into audit_marks (step_id, hash) values (%s, %s)", last["id"], last["hash"])
    lines = ["✅ Daily check: everything matches" if not problems else f"🔴 Daily check: {len(problems)} to look at"]
    lines += [f"- {p}" for p in problems]
    lines += ["", f"Last 24 hours: {day['received']} received, {day['saved']} saved to HubSpot, "
                  f"{day['failed']} failed steps, AI cost ${day['cost']:.4f}"]
    # Kept in Telegram, outside the database, so even rewriting the whole log could be noticed.
    lines.append(f"Audit log: {last['id']} entries, fingerprint {last['hash'][:16]}")
    return not problems, html_safe("\n".join(lines))
