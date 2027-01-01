import json
import time
from pathlib import Path

import pytest

from app.redact import redact

MESSAGES = [json.loads(line) for line in
            (Path(__file__).parents[2] / "data/practice_messages.jsonl").read_text("utf-8").splitlines()]


@pytest.mark.parametrize("text, secret", [
    ("My card 4111 1111 1111 1111 was declined", "1111"),
    ("card 4111-1111-1111-1111", "1111"),
    ("card 4111.1111.1111.1111", "1111"),
    ("card 4111\n1111\n1111\n1111", "1111"),
    ("card 4111 - 1111 - 1111 - 1111", "1111"),
    ("card 4111\u200b1111\u200b1111\u200b1111", "1111"),
    ("card ４１１１１１１１１１１１１１１１", "1111"),
    ("card 4111111111111112 with a typo", "1111"),
    ("amex 378282246310005", "3782"),
    ("two cards 4111111111111111 5555555555554444", "4444"),
    ("x4111111111111111x", "1111"),
    ("PHP 4111111111111111", "1111"),
    ("my pin is 1234", "1234"),
    ("1234 is my PIN", "1234"),
    ("PIN:1234", "1234"),
    ("pin1234", "1234"),
    ("OTP482913", "482913"),
    ("MPIN ko 7391", "7391"),
    ("the one-time code was 482 913", "482 913"),
    ("the code is 4-8-2-9-1-3", "4-8-2"),
    ("code 4 8 2 9 1 3", "4 8 2"),
    ("yung OTP ko po ay 482913", "482913"),
    ("They called and I said 482913", "482913"),
    ("G-482913", "482913"),
    ("cvv 123 exp 12/28", "123"),
    ("my otp is four eight two nine one three", "four eight"),
    ("my password is Sunshine88!", "Sunshine88"),
    ("password: hunter2", "hunter2"),
    ("password = correcthorse", "correcthorse"),
    # Found by the independent review.
    ("My OTP 482913 PHP 5000 was taken", "482913"),
    ("OTP 482,913", "482,913"),
    ("482,913 is the OTP", "482,913"),
    ("PIN ko 1234 pesos", "1234"),
    ("my pincode is 1234", "1234"),
    ("P.I.N. 1234", "1234"),
    ("PIN ko uno dos tres kwatro", "uno dos"),
    ("binigay ko yung number na tinext nila, 4829", "4829"),
    ("my password Sunshine88", "Sunshine88"),
    ("password ko Sunshine88!", "Sunshine88"),
    ("my password is now Sunshine88", "Sunshine88"),
    ("my password is: Sunshine88", "Sunshine88"),
    ("the password I gave them was Sunshine88", "Sunshine88"),
    ("pass: hunter2", "hunter2"),
    ("pw: hunter2", "hunter2"),
    ("card 4111, 1111, 1111, 1111", "1111"),
    ("card 4111/1111/1111/1111", "1111"),
    ("card 4111_1111_1111_1111", "1111"),
    ("card 4111*1111*1111*1111", "1111"),
    ("card 4111    1111    1111    1111", "1111"),
    ("card " + "".join(d + "\ufe0f\u20e3" for d in "4111111111111111"), "1\ufe0f"),
    ("card 4111\u202c1111\u202c1111\u202c1111", "1111"),
    ("last three digits on the back, 123", "123"),
    # Found by the second review.
    ("my passcode is Sunshine88", "Sunshine88"),
    ("passcode: hunter2", "hunter2"),
    ("passwd: hunter2", "hunter2"),
    ("my OTP is A7K9Q2", "A7K9Q2"),
    ("mpin is abcd12", "abcd12"),
    ("my otp is 4.8.2.9.1.3", "8.2"),
    ("my otp is 4, 8, 2, 9, 1, 3", "8, 2"),
    ("otp 48, 29, 13", "29"),
    ("the password I used was sunshine", "sunshine"),
    ("password niya ay sunshine", "sunshine"),
    ("my pass is hunter2", "hunter2"),
    ("the passcode they asked for is 99ab88", "99ab88"),
    ("4111, 1111, 1111, 1111, 5555, 5555, 5555, 4444", "4444"),
    ("amex 3782/822463/10005", "822463"),
    ("card 411,111,111,111,111,1", "111"),
    ("I paid 1500.00 then card 4111, 1111, 1111, 1111", "1111"),
    ("at 10:30, 4111, 1111, 1111, 1111", "1111"),
    ("paid 1500.00 4111 1111 1111 1111", "1111"),
])
def test_secret_is_hidden(text, secret):
    safe, counts = redact(text)
    assert secret not in safe
    assert "HIDDEN]" in safe and sum(counts.values()) >= 1


@pytest.mark.parametrize("text", [
    "My transfer TXN-94SJN9Y4 of PHP 2,010.97 is pending",
    "Ref TXN-48291312 for ₱150000",
    "I sent 150000 pesos on 2026-12-28",
    "I paid 482913 PHP",
    "My password is not working",
    "The OTP is wrong and my passcode is always rejected",
    "I paid PHP 1,500.00 but the code never came",
    "The OTP for my PHP 482,913.00 transfer on December 28, 2026 never came",
    "card ending 1111",
    "I pressed resend five times",
    "I paid 1500.00 2026-12-28",
    "Call me at 0917 123 4567 or 0918 234 5678",
    "My OTP is delayed, call +63 917 123 4567",
    "I sent 150,000 yesterday",
    "I forgot my password and my email is ana@example.com",
    "My passcode is always rejected since December 28, 2026",
    # Found by the second review.
    "I paid 1,500.00, 2,300.00, 4,000.00 and 250.00",
    "I paid 1500.00 2300.00 4000.00 250.00",
    "I sent 5000, 10000, 15000 pesos",
    "It failed 12/28 10:30, 12/29 11:45",
    "My PWD card is not accepted",
    "My bus pass is declined",
    "My password change is pending",
    "I forgot my password, my email is ana88@example.com",
    "The password reset took 10mins",
])
def test_useful_details_stay(text):
    assert redact(text) == (text, {})


def test_every_practice_message():
    for row in MESSAGES:
        safe, _ = redact(row["message"])
        for secret in ("4111", "482913", "7391"):
            assert secret not in safe, row["id"]
        if row["transaction_ref"]:
            assert row["transaction_ref"] in safe


def test_hiding_twice_changes_nothing():
    once, _ = redact("pin is 1234, card 4111 1111 1111 1111, password is abc123")
    assert redact(once) == (once, {})


def test_huge_and_odd_input_is_fast():
    for text in ["1 " * 50_000, "a" * 100_000, "password is " * 8_000, "one two " * 12_000, "₱1 " * 30_000,
                 "\ue000\ue001", "TXN-" * 20_000, "pin " * 25_000, "password a " * 9_000, "one " * 25_000,
                 "1,1 " * 25_000, "password " + "- " * 40_000, "0917 " * 20_000,
                 "My password " + "'" * 5_000, "password" + "." * 90_000, "password" + " " * 90_000, "pw:" * 30_000,
                 "password ko " * 8_000, "password " + "ko po " * 15_000, "1111, " * 16_000, "1, " * 30_000,
                 "11/" * 30_000, "1500.00 " * 12_000, "password is : " * 7_000, "pin " + "a1" * 45_000]:
        start = time.monotonic()
        redact(text)
        assert time.monotonic() - start < 2, text[:12]
