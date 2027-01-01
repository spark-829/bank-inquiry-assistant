"""The customer's web form. Plain HTML, no scripts, nothing loaded from other sites."""
from html import escape

from fastapi.responses import HTMLResponse

HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
                               "frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}
STYLE = """
body{font:16px/1.5 system-ui,sans-serif;margin:0;background:#eef3f8;color:#14283c}
main{max-width:30rem;margin:2rem auto;padding:1.5rem;background:#fff;border-radius:12px}
h1{font-size:1.4rem;margin:0 0 .5rem}label{display:block;font-weight:600;margin-top:1rem}
input,textarea{box-sizing:border-box;width:100%;font:inherit;padding:.6rem;border:1px solid #71869b;border-radius:8px}
button{margin-top:1.25rem;width:100%;padding:.75rem;font:inherit;font-weight:600;color:#fff;background:#0b5cad;
border:0;border-radius:8px;cursor:pointer}:focus-visible{outline:3px solid #f2a900;outline-offset:2px}
.note{background:#fff6dd;padding:.6rem .75rem;border-radius:8px}footer{font-size:.875rem;color:#4b6075;margin-top:1rem}
"""
FORM = """<h1>Contact Bughaw Bank</h1>
<p class="note">We never ask for your PIN, password, one-time code or full card number. Please don't send them.</p>
<form method="post" action="/form">
<label for="n">Full name</label><input id="n" name="full_name" required maxlength="200" autocomplete="name">
<label for="e">Email</label><input id="e" name="email" type="email" required maxlength="200" autocomplete="email">
<label for="m">How can we help?</label><textarea id="m" name="message" rows="7" required maxlength="5000"></textarea>
<button>Send</button></form>"""


def _page(title: str, body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
        f'content="width=device-width,initial-scale=1"><title>{escape(title)}</title><style>{STYLE}</style></head>'
        f"<body><main>{body}<footer>Bughaw Bank is made up, for a portfolio project. Use made-up details only."
        f"</footer></main></body></html>", status, HEADERS)


def form() -> HTMLResponse:
    return _page("Contact Bughaw Bank", FORM)


def thanks() -> HTMLResponse:
    return _page("Message received", "<h1>We got your message</h1><p>A person will read it.</p>"
                                     '<p><a href="/form">Send another message</a></p>')


def problem(text: str, status: int) -> HTMLResponse:
    return _page("Not sent", f"<h1>Your message was not sent</h1><p>{escape(text)}</p>"
                             "<p>Use your browser's back button to return to what you wrote.</p>", status)
