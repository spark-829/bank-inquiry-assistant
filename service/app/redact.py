"""Hides card numbers, PINs, one-time codes and passwords with plain code, before anything is stored or sent.

It hides too much on purpose. Losing an amount is a small problem, leaking a code is a big one.
"""
import re
import unicodedata
from collections import Counter
from collections.abc import Callable

CARD, CODE, PASSWORD = "[CARD NUMBER HIDDEN]", "[CODE HIDDEN]", "[PASSWORD HIDDEN]"

# Zero-width characters, and the private-use characters this module uses as markers.
_INVISIBLE = re.compile("[\u00ad\u200b-\u200f\u2060-\u2064\ufeff\ue000-\uf8ff]")
_REF = re.compile(r"\bTXN[- ]?(?=[A-Z]*\d)[A-Z0-9]{8}\b", re.I)
# 13 or more digits, with up to three spaces, dots or dashes between them.
_CARD = re.compile(r"(?<!\d)\d(?:[\s.\-\u2010-\u2015]{0,3}\d){12,}")
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DATE = re.compile(
    rf"\b(?:\d{{4}}-\d{{1,2}}-\d{{1,2}}|\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{4}}"
    rf"|{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+20\d\d|\d{{1,2}}\s+{_MONTH}\s+20\d\d)\b", re.I)
_MONEY = re.compile(
    r"(?:(?:₱|\$|€|(?<!\w)(?:php|usd|eur|peso|pesos)\.?)\s?\d[\d,]*(?:\.\d{1,2})?"
    r"|(?<!\w)P\d[\d,]*(?:\.\d{1,2})?"
    r"|(?<![\d,.])\d[\d,]*(?:\.\d{1,2})?\s?(?:pesos?|php|usd|dollars?|piso)\b"
    r"|(?<![\d,.])\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?(?!\d)|(?<![\d,.])\d+\.\d{2}(?!\d))", re.I)
_SECRET_WORD = re.compile(
    r"\b(?:m?pins?|otps?|cvv2?|cvc2?|codes?|pass\s?codes?|passwords?|one[- ]time|verification|security number)(?![a-z])"
    r"|(?:m?pin|otp|cvv|cvc|code)(?=\d)", re.I)
_CODE_NEAR_WORD = re.compile(r"(?<!\d)\d(?:[ \-]?\d){2,}(?!\d)")
_SIX_DIGITS = re.compile(r"(?<!\w)\d{3}[ \-]?\d{3}(?!\w)")
_WORD_DIGITS = ("zero|oh|one|two|three|four|five|six|seven|eight|nine"
                "|isa|dalawa|tatlo|apat|lima|anim|pito|walo|siyam")
_SPELLED = re.compile(rf"\b(?:{_WORD_DIGITS})(?:[\s,\-]+(?:{_WORD_DIGITS})){{3,}}\b", re.I)
_NOT_A_PASSWORD = ("not|no|wrong|incorrect|invalid|expired|being|still|blocked|locked|always|never|now|too|gone|changed"
                   "|rejected|required|correct|forgotten|lost|hacked|stolen|asking|what|why|the|a|an|my|and|but|or|to|for"
                   "|reset|saved|weak|strong|different|same|working|hindi|mali|ayaw|nakalimutan|failing|failed|showing"
                   "|safe|secure|compromised|known|needed|very|also|already|just|unable|that|this|it|in|on|ok|okay")
_PASSWORD = re.compile(
    r"(?P<lead>\b(?:password|passcode|passphrase|mpin|pin|otp)\b(?:\s+(?:ko|ko\s+po|po))?\s*(?:is|was|ay|=|:)\s*[\"'“]?)"
    rf"(?!(?:{_NOT_A_PASSWORD})\b)(?!\[)(?P<secret>[^\s\"'”]+)", re.I)


def redact(text: str) -> tuple[str, dict[str, int]]:
    """Returns the safe text, and how many of each kind were hidden."""
    counts: Counter[str] = Counter()
    kept: list[str] = []

    def hide(kind: str, placeholder: str) -> Callable[[re.Match], str]:
        def replace(match: re.Match) -> str:
            counts[kind] += 1
            return placeholder
        return replace

    def hide_after_is(match: re.Match) -> str:
        # "my OTP is 482913" holds a code, "my password is abc" holds a password.
        kind, placeholder = ("code", CODE) if match["secret"][0].isdigit() else ("password", PASSWORD)
        return match["lead"] + hide(kind, placeholder)(match)

    def keep(match: re.Match) -> str:
        # Swap the match for one marker character, so later rules can't touch it.
        if len(kept) >= 6000:
            return match.group()
        kept.append(match.group())
        return chr(0xE000 + len(kept) - 1)

    text = _INVISIBLE.sub("", unicodedata.normalize("NFKC", text))
    text = _REF.sub(keep, text)
    text = _CARD.sub(hide("card", CARD), text)
    text = _DATE.sub(keep, text)
    text = _MONEY.sub(keep, text)
    text = _PASSWORD.sub(hide_after_is, text)
    text = _SPELLED.sub(hide("code", CODE), text)
    text = (_CODE_NEAR_WORD if _SECRET_WORD.search(text) else _SIX_DIGITS).sub(hide("code", CODE), text)
    text = re.sub("[\ue000-\uf8ff]", lambda m: kept[ord(m.group()) - 0xE000], text)
    return text, dict(counts)
