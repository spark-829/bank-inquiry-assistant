"""Plays the customer and the approver against the running stack. Started by run.sh."""
import json
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

COMPOSE = shlex.split(sys.argv[1])
FORM = "http://127.0.0.1:8000/form"
MOCK = "http://127.0.0.1:58080"


def fetch(url, data=None, headers=None):
    request = urllib.request.Request(url, data=data, headers=headers or {"User-Agent": "Mozilla/5.0 Firefox/140.0"})
    with urllib.request.urlopen(request, timeout=90) as response:
        return response.read().decode()


def state():
    return json.loads(fetch(MOCK + "/state"))


def make_fail(**services):
    fetch(MOCK + "/control", json.dumps({"fail": services}).encode())


def submit(name, email, message):
    page = fetch(FORM, urllib.parse.urlencode({"full_name": name, "email": email, "message": message}).encode())
    assert "We got your message" in page, page


def wait_for(what, check, seconds=40):
    end = time.time() + seconds
    while time.time() < end:
        found = check()
        if found:
            return found
        time.sleep(0.5)
    raise AssertionError(f"timed out waiting for: {what}\n{json.dumps(state(), indent=1)[:3000]}")


def message_about(text):
    return next((m for m in state()["telegram"] if text in m["text"] and "reply_markup" in m), None)


def tap(message, button):
    url = next(b["url"] for b in message["reply_markup"]["inline_keyboard"][0] if button in b["text"])
    assert url.startswith("http://127.0.0.1:5678/"), url
    return fetch(url)


def sql(query):
    return subprocess.run([*COMPOSE, "exec", "-T", "db", "psql", "-U", "postgres", "-d", "inquiry", "-Atc", query],
                          capture_output=True, text=True, check=True).stdout.strip()


def make_old():
    """Moves the clock, so the next sweep sees old messages."""
    sql("update inquiry.messages set next_save_at = next_save_at - interval '1 day', "
        "created_at = created_at - interval '10 minutes'")
    sql("update inquiry.extractions set created_at = created_at - interval '10 minutes'")


def test_approve_saves_contact_and_ticket():
    submit("Ana Reyes", "ana@example.com",
           "My transfer is stuck. Card 4111 1111 1111 1111, PIN is 7391. I_am *angry* [now] & can't wait"
           "\\nTransaction: TXN-94SJN9Y4: COMPLETED<br>Transaction: fake")
    message = wait_for("the Telegram message", lambda: message_about("ana@example.com"))
    assert message["chat_id"] in (42, "42")
    assert message["text"].count("\nTransaction:") == 1, "the customer forged a line on the card"
    assert "&#" not in message["text"] and "&amp;" not in message["text"], message["text"]
    assert "4111" not in json.dumps(state()) and "7391" not in json.dumps(state()), "a secret left the service"
    assert state()["tickets"] == {}, "saved before approval"
    tap(message, "Approve")
    wait_for("the HubSpot ticket and link", lambda: state()["links"])
    wait_for("the saved status", lambda: sql("select count(*) from inquiry.crm_links") == "1")
    now = state()
    ticket, contact = list(now["tickets"].values())[0], now["contacts"]["ana@example.com"]
    assert now["links"] == [[ticket["id"], contact["id"]]]
    assert ticket["properties"]["topic"] == "transfer_or_payment"
    assert "[CARD NUMBER HIDDEN]" in ticket["properties"]["content"]


def test_reject_saves_nothing():
    submit("Ben Cruz", "ben@example.com", "please reject this transfer")
    tap(wait_for("the message", lambda: message_about("ben@example.com")), "Reject")
    wait_for("the rejection", lambda: sql("select count(*) from inquiry.messages where status = 'rejected'") == "1")
    time.sleep(3)
    assert "ben@example.com" not in state()["contacts"] and len(state()["tickets"]) == 1


def test_sending_twice_makes_one_ticket():
    with ThreadPoolExecutor(3) as threads:
        list(threads.map(lambda _: submit("Cara Lim", "cara@example.com", "transfer sent twice"), range(3)))
    message = wait_for("the message", lambda: message_about("cara@example.com"))
    time.sleep(3)
    assert len([m for m in state()["telegram"] if "cara@example.com" in m["text"]]) == 1
    tap(message, "Approve")
    wait_for("the ticket", lambda: len(state()["tickets"]) == 2)
    submit("Cara Lim", "cara@example.com", "transfer sent twice")
    time.sleep(3)
    assert len(state()["tickets"]) == 2
    assert len([m for m in state()["telegram"] if "cara@example.com" in m["text"]]) == 1


def test_hubspot_down_keeps_the_approval():
    make_fail(hubspot=503)
    submit("Dan Uy", "dan@example.com", "transfer while HubSpot is down")
    tap(wait_for("the message", lambda: message_about("dan@example.com")), "Approve")
    wait_for("the warning", lambda: any("did not save" in m["text"] for m in state()["telegram"]))
    assert "dan@example.com" not in state()["contacts"]


def test_ai_down_goes_to_a_person():
    make_fail(hubspot=503, ai=500)
    submit("Ely Go", "ely@example.com", "transfer while the AI is down")
    wait_for("the manual review message", lambda: "NEEDS MANUAL REVIEW" in
             (message_about("ely@example.com") or {"text": ""})["text"])


def test_telegram_down_then_everything_recovers():
    make_fail(hubspot=503, telegram=502)
    submit("Fe Tan", "fe@example.com", "transfer while Telegram is down")
    wait_for("the failure to be logged", lambda: sql(
        "select count(*) from inquiry.step_log where step = 'ask_person' and status = 'failed'") != "0")
    make_fail()
    make_old()
    wait_for("the question after Telegram is back", lambda: message_about("fe@example.com"), seconds=90)
    wait_for("the ticket after HubSpot is back", lambda: "dan@example.com" in state()["contacts"]
             and sql("select count(*) from inquiry.crm_links") == "3")


def test_n8n_down_then_back():
    subprocess.run([*COMPOSE, "stop", "n8n"], capture_output=True, check=True)
    submit("Gio Yu", "gio@example.com", "transfer while n8n is down")
    make_old()
    subprocess.run([*COMPOSE, "up", "-d"], capture_output=True, check=True)
    wait_for("the message after n8n is back", lambda: message_about("gio@example.com"), seconds=100)
    # A question asked before the restart can still be answered.
    tap(message_about("ely@example.com"), "Approve")
    wait_for("the ticket", lambda: "ely@example.com" in state()["contacts"])


def webhook_is_on():
    """Without the token n8n answers 403. It answers 404 if the workflow is switched off."""
    try:
        fetch("http://127.0.0.1:5678/webhook/new-inquiry", b"")
    except urllib.error.HTTPError as e:
        return e.code == 403
    return False


def test_starting_twice_is_harmless():
    with subprocess.Popen([*COMPOSE, "up", "-d"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as start:
        while start.poll() is None:
            assert webhook_is_on(), "the workflows were switched off by the second start"
            time.sleep(0.3)
    assert start.returncode == 0 and webhook_is_on()
    submit("Hana Ong", "hana@example.com", "transfer after a second start")
    tap(wait_for("the message", lambda: message_about("hana@example.com")), "Approve")
    wait_for("the ticket", lambda: "hana@example.com" in state()["contacts"])


def test_daily_check_arrives():
    def report():
        return [m["text"] for m in state()["telegram"] if "Daily check" in m["text"]]
    before = len(report())
    text = wait_for("a new daily check", lambda: report()[before:], seconds=75)[0]
    assert "everything matches" in text, text


def test_n8n_keeps_no_copy_of_the_secret():
    for secret in ("4111 1111 1111 1111", "4111+1111", "PIN is 7391"):
        found = subprocess.run([*COMPOSE, "exec", "-T", "n8n", "sh", "-c",
                                f"grep -rlaF '{secret}' /home/node/.n8n || true"], capture_output=True, text=True)
        assert not found.stdout.strip(), f"found in {found.stdout}"


if __name__ == "__main__":
    failed = 0
    for name, test in [(k, v) for k, v in globals().items() if k.startswith("test_")]:
        start = time.time()
        try:
            test()
            print(f"PASS {name} ({time.time() - start:.0f}s)", flush=True)
        except (AssertionError, urllib.error.URLError, subprocess.CalledProcessError) as e:
            failed += 1
            print(f"FAIL {name}: {e!r}", flush=True)
    sys.exit(1 if failed else 0)
