"""Stand-ins for DeepSeek, Telegram and HubSpot, for the full test only.

Docker gives this container the real host names, so the workflows are tested exactly as shipped.
GET /state shows what arrived. POST /control {"fail": {"hubspot": 503}} makes a service fail.
"""
import json
import re
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCK = threading.Lock()
STATE = {"telegram": [], "ai": [], "contacts": {}, "tickets": {}, "links": [], "writes": 0}
FAIL: dict[str, int] = {}
NEXT_ID = iter(range(1001, 10_000))
FIELDS = {"subject", "content", "hs_pipeline", "hs_pipeline_stage", "hs_ticket_priority", "inquiry_id", "topic",
          "urgency", "transaction_ref", "ai_summary", "source_channel"}


def sort_like_an_ai(message: str) -> dict:
    topic, urgency = "other", "normal"
    if "transfer" in message.lower():
        topic, urgency = "transfer_or_payment", "soon"
    return {"full_name": None, "email": None, "topic": topic, "urgency": urgency, "transaction_ref": None,
            "amount": None, "currency": None, "transaction_date": None, "summary": "Customer asks: " + message[:60],
            "missing_info": []}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code: int, body) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_any(self):
        host = self.headers.get("Host", "").split(":")[0]
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        body = json.loads(raw) if raw else {}
        with LOCK:
            if self.path == "/state":
                return self.reply(200, STATE)
            if self.path == "/control":
                FAIL.clear()
                FAIL.update(body["fail"])
                return self.reply(200, {})
            service = {"api.deepseek.com": "ai", "api.telegram.org": "telegram", "api.hubapi.com": "hubspot"}[host]
            if service in FAIL:
                return self.reply(FAIL[service], {"message": "made to fail by the test"})
            return getattr(self, service)(body)

    do_GET = do_POST = do_PUT = handle_any

    def ai(self, body):
        if self.headers["Authorization"] != "Bearer e2e-ai" or self.path != "/chat/completions":
            return self.reply(401, {})
        text = body["messages"][-1]["content"]
        STATE["ai"].append(text)
        answer = json.dumps(sort_like_an_ai(json.loads(text)["customer_message"]))
        return self.reply(200, {"choices": [{"message": {"content": answer}}],
                                "usage": {"prompt_tokens": 900, "completion_tokens": 120}})

    def telegram(self, body):
        if self.path != "/bot111:e2e/sendMessage":
            return self.reply(404, {"ok": False, "description": "Not Found"})
        # Telegram refuses text with an unclosed formatting mark.
        if body.get("parse_mode") == "Markdown" and re.sub(r"\\[_*`\[]", "", body["text"]).count("_") % 2:
            return self.reply(400, {"ok": False, "description": "can't parse entities"})
        STATE["telegram"].append(body)
        return self.reply(200, {"ok": True, "result": {"message_id": len(STATE["telegram"])}})

    def hubspot(self, body):
        if self.headers["Authorization"] != "Bearer e2e-hubspot":
            return self.reply(401, {"message": "bad key"})
        path = self.path.removeprefix("/crm/objects/2026-03/")
        link = re.fullmatch(r"tickets/(\d+)/associations/default/contacts/(\d+)", path)
        if link and self.command == "PUT":
            STATE["links"].append(link.groups())
            return self.reply(200, {"status": "COMPLETE", "results": []})
        if path == "tickets/search" and self.command == "POST":
            found = [{"id": t["id"], "properties": {"inquiry_id": key}} for key, t in STATE["tickets"].items()]
            return self.reply(200, {"total": len(found), "results": found})
        kind = path.removesuffix("/batch/upsert")
        if self.command != "POST" or kind not in ("contacts", "tickets"):
            return self.reply(404, {"message": "no such address"})
        results = []
        for item in body["inputs"]:
            unknown = set(item["properties"]) - (FIELDS if kind == "tickets" else {"email", "firstname", "lastname"})
            if unknown or item["idProperty"] != {"tickets": "inquiry_id", "contacts": "email"}[kind]:
                return self.reply(400, {"message": f"Property values were not valid: {sorted(unknown)}"})
            new = item["id"] not in STATE[kind]
            record = STATE[kind].setdefault(item["id"], {"id": str(next(NEXT_ID)), "properties": {}})
            record["properties"] |= item["properties"]
            STATE["writes"] += 1
            results.append({"id": record["id"], "new": new, "properties": record["properties"]})
        return self.reply(200, {"status": "COMPLETE", "results": results})


if __name__ == "__main__":
    plain = ThreadingHTTPServer(("0.0.0.0", 8080), Handler)
    threading.Thread(target=plain.serve_forever, daemon=True).start()
    secure = ThreadingHTTPServer(("0.0.0.0", 443), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain("/certs/server.pem", "/certs/server-key.pem")
    secure.socket = context.wrap_socket(secure.socket, server_side=True)
    secure.serve_forever()
