"""The text Vic sees in Telegram, and the fields sent to HubSpot."""

MARK = {"urgent": "🔴 URGENT", "soon": "🟠 Soon", "normal": "🟢 Normal"}
PRIORITY = {"urgent": "HIGH", "soon": "MEDIUM", "normal": "LOW"}


# n8n turns a typed \\n or <br> into a line break, and quotes and & into codes like &amp;. Look-alikes stay as they are.
_LOOK_ALIKES = str.maketrans({"\\": "∖", "<": "‹", ">": "›", "&": "＆", "'": "’", '"': "”"})


def _plain(text: object) -> str:
    """Stops customer text from making its own lines or formatting on the card."""
    text = " ".join(str(text).translate(_LOOK_ALIKES).split())
    for symbol in "_*`[":
        text = text.replace(symbol, "\\" + symbol)
    return text


def html_safe(text: str) -> str:
    """For the plain notices, which Telegram reads as HTML."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit].rstrip() + " ... (cut)"


def transaction_note(ref: str | None, found: dict | None, sender_email: str) -> str:
    if not ref:
        return "no reference given"
    if not found:
        return f"{ref} was not found"
    owner = ("belongs to this email" if found["owner_email"].lower() == sender_email.lower()
             else "⚠️ belongs to a DIFFERENT email")
    return (f"{found['ref']}: {found['type'].replace('_', ' ')}, {found['currency']} {found['amount']:,.2f}, "
            f"{found['status'].upper()}, {found['created_at']:%d %b %Y}, {owner}")


def approval_text(row: dict, found: dict | None) -> str:
    """`row` is a message joined with its extraction."""
    lines = []
    if row["times_asked"]:
        lines += [f"⏰ REMINDER {row['times_asked']}: still waiting for you", ""]
    lines.append(f"{MARK[row['urgency']]} | {_plain(row['topic'])}")
    if row["needs_review"]:
        lines.append("⚠️ NEEDS MANUAL REVIEW: the AI could not sort this one, so read it yourself")
    hidden = ", ".join(f"{count} {kind}" for kind, count in row["hidden"].items())
    lines += [
        "",
        f"From: {_plain(_cut(row['sender_name'], 100))} ({_plain(row['sender_email'])})",
        f"Needs: {_plain(row['summary'])}",
        f"Transaction: {_plain(transaction_note(row['transaction_ref'], found, row['sender_email']))}",
        f"Still missing: {_plain(', '.join(row['missing_info']) or 'nothing')}",
        f"Hidden before the AI saw it: {hidden or 'nothing'}",
        "",
        "Customer wrote:",
    ]
    # The bar on each line shows where the customer's words start, so they can't pass as one of the lines above.
    body = _cut(row["body_redacted"], 1500).splitlines()
    lines += ["│ " + _plain(line) for line in body[:40]]
    if len(body) > 40:
        lines.append(f"⚠️ {len(body) - 40} more lines are not shown here")
    lines += ["", "Approve = save to HubSpot. Reject = save nothing there. No reply goes to the customer."]
    return "\n".join(lines)


def hubspot_fields(row: dict, known_contact: bool) -> dict:
    """Bodies for HubSpot's batch upsert calls. Sending them twice updates the same records."""
    contact = {"email": row["sender_email"].lower()}
    if not known_contact:
        # The form can't prove who is writing, so it never renames a contact we already saved.
        first, _, last = row["sender_name"].partition(" ")
        contact |= {"firstname": first, "lastname": last}
    ticket = {
        "subject": _cut(f"[{row['urgency']}] {row['summary']}", 200),
        "content": row["body_redacted"],
        "hs_pipeline": "0",
        "hs_pipeline_stage": "1",
        "hs_ticket_priority": PRIORITY[row["urgency"]],
        "inquiry_id": str(row["id"]),
        "topic": row["topic"],
        "urgency": row["urgency"],
        "transaction_ref": row["transaction_ref"] or "",
        "ai_summary": row["summary"],
        "source_channel": row["channel"],
    }
    return {
        "contact": {"inputs": [{"idProperty": "email", "id": contact["email"], "properties": contact}]},
        "ticket": {"inputs": [{"idProperty": "inquiry_id", "id": ticket["inquiry_id"], "properties": ticket}]},
    }
