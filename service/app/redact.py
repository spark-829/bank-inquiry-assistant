"""Hides card numbers, PINs, one-time codes and passwords with plain code, before anything is stored or sent.

It hides too much on purpose. Losing an amount is a small problem, leaking a code is a big one.
"""
import re
import unicodedata
from collections import Counter

CARD, CODE, PASSWORD = "[CARD NUMBER HIDDEN]", "[CODE HIDDEN]", "[PASSWORD HIDDEN]"


def clean(text: str) -> str:
    """Turns look-alike characters into normal ones, and drops invisible ones that could hide a number."""
    text = unicodedata.normalize("NFKC", text)
    # Cc control, Cf invisible, Cs broken, Co private use. The rest are the marks that make digit emojis.
    return "".join(c for c in text if c in "\n\t" or not (
        unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co") or c == "\u20e3" or "\ufe00" <= c <= "\ufe0f"))


def one_line(text: str) -> str:
    return " ".join(clean(text).split())


# --- Things worth keeping ---
_REF = re.compile(r"\bTXN[- ]?(?=[A-Z]*\d)[A-Z0-9]{8}\b", re.I)
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DATE = re.compile(
    rf"(?<![\d/-])(?:20\d\d-\d{{1,2}}-\d{{1,2}}|\d{{1,2}}[/-]\d{{1,2}}[/-]20\d\d)(?![\d/-])"
    rf"|\b(?:{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+20\d\d|\d{{1,2}}\s+{_MONTH}\s+20\d\d)\b", re.I)
_PHONE = re.compile(r"(?<![\d+])(?:\+?63[ -]?|0)9\d\d[ -]?\d{3}[ -]?\d{4}(?!\d)(?![ -]\d{4}\b)")
_MARK = r"(?:₱|\$|€|(?<![a-z])(?:php|usd|eur|pesos?)\.?)"
_MONEY = re.compile(
    rf"{_MARK}\s?\d[\d,]*(?:\.\d{{1,2}})?(?!\d)|(?<!\w)P\d[\d,]*(?:\.\d{{1,2}})?(?!\d)"
    r"|(?<![\d,.])\d[\d,]*(?:\.\d{1,2})?\s?(?:pesos?|php|usd|dollars?|piso)\b(?!\s?\d)"
    r"|(?<![\d,.])\d[\d,]*\.\d{2}(?![\d.])", re.I)
_GROUPED = re.compile(r"(?<![\d,.])\d{1,3}(?:,\d{3})+(?![\d,])")  # 150,000 with no currency

# --- Things to hide ---
# 13 or more digits with a little space, dots or dashes between them. A list like "1500.00 2300.00" is left alone.
_CARD = re.compile(r"(?<!\d)\d(?:[\s.\-\u2010-\u2015]{0,4}\d){12,}")
_AMOUNTS = re.compile(r"\d{1,9}\.\d\d(?:\s+\d{1,9}\.\d\d)*(?:\s+\d{1,3})?")
# With other marks between them, only the shapes a card is written in, so lists of amounts and times stay.
_S = r"[\s.,/_*|:;~+\-\u2010-\u2015]{1,4}"
_CARD_SHAPES = re.compile(
    rf"(?<!\d)(?:(?:\d{{4}}{_S}){{3,}}\d{{1,4}}|\d{{4}}{_S}\d{{6}}{_S}\d{{4,5}}|(?:\d{_S}){{12,}}\d"
    r"|\d{1,3}([.,/_*|:;~+])\d{3}(?:\1\d{3}){3,5}(?:\1\d{1,2})?|\d\d([.,/_*|:;~+]\s?)\d\d(?:\2\d\d){5,})(?!\d)")
_PIN_WORD = r"(?:m?pin(?:\s?codes?)?s?|p\.\s?i\.\s?n\.?|otps?|o\.\s?t\.\s?p\.?|cvv2?|cvc2?|pass\s?codes?|codes?)"
_SECRET_WORD = re.compile(
    rf"(?<![a-z]){_PIN_WORD}(?![a-z])|\bpasswords?\b|\bone[- ]time\b|\bverification\b|\bsecurity number\b"
    r"|\bdigits?\b|\bt(?:in|i-?ne)e?xt\b|\btexted\b", re.I)
# A number soon after the word, with no currency in between: "OTP 482913 PHP 5000" gives the code, then the amount.
_CODE_AFTER_WORD = re.compile(
    rf"(?P<lead>(?<![a-z]){_PIN_WORD}(?![a-z])(?:(?!{_MARK})[^\d\n]){{0,25}}?)\d(?:[ ,\-]?\d){{2,7}}(?![\d])", re.I)
_CODE = re.compile(r"(?<!\d)\d(?:[ ,\-]?\d){2,}(?!\d)")
_SIX_DIGITS = re.compile(r"(?<!\w)\d{3}[ \-]?\d{3}(?!\w)")
_DIGIT_WORD = ("(?:zero|oh|one|two|three|four|five|six|seven|eight|nine"
               "|sero|isa|dalawa|tatlo|apat|lima|anim|pito|walo|siyam"
               "|cero|uno|dos|tres|[kq]u?[uw]?atro|cuatro|singko|cinco|sais|seis|s[iy]i?[ey]te|otso|ocho|nu[ew]e?[bv]e)")
_SPELLED = re.compile(rf"\b{_DIGIT_WORD}(?:[\s,.\-]+{_DIGIT_WORD}){{3,}}\b", re.I)
# The same code with more between the digits: "4.8.2.9.1.3", "4, 8, 2, 9" or "48, 29, 13".
_CODE_APART = re.compile(r"(?<!\d)(?:\d(?:[\s.,\-/_*]{1,3}\d(?!\d)){3,}|\d\d(?:[\s.,\-/_*]{1,3}\d\d(?!\d)){2,})")
# Every repeat below has a limit, and no two parts can match the same text, so a strange message can't freeze the service.
_BETWEEN = (r"(?:\s{1,5}(?:i|we|he|she|they|you|that|which|gave|give|used|use|sent|typed|entered|told|set|them|him|her|it"
            r"|for|to|my|this|the|app|account|new|old|current|online|bank|ko|po|na|ng|niya|nila|namin|kong|yung|ang"
            r"|ginamit|binigay|sinabi|nilagay)\b){0,6}")
_IS = r"\s{0,5}(?:\b(?:is|was|ay)\b|[:=]|(?<=\s)-)(?:\s{0,5}(?:\b(?:now|po|yung|ang|ko)\b|[:=])){0,3}\s{0,5}[\"'“(]?"
_NOT_A_PASSWORD = ("not|no|wrong|incorrect|invalid|expired|being|still|blocked|locked|always|never|now|too|gone|changed"
                   "|rejected|required|correct|forgotten|lost|hacked|stolen|asking|what|why|the|a|an|my|and|but|or|to|for"
                   "|reset|saved|weak|strong|different|same|working|hindi|mali|ayaw|nakalimutan|failing|failed|showing"
                   "|safe|secure|compromised|known|needed|very|also|already|just|unable|that|this|it|in|on|ok|okay"
                   "|delayed|missing|pa|na|daw|raw|ba|kasi|when|if|because|so|from|with|please|pending|declined|denied"
                   "|disabled|suspended|empty|blank|old|new|long|short|unknown|declining|accepted|refused|all|only|i")
_AN_AMOUNT = r"\d+(?:st|nd|rd|th|x|k|am|pm|php|usd|pesos?|s|secs?|seconds?|mins?|minutes?|hrs?|hours?|days?|times)\b"
_MIXED = r"(?=[^\s]{0,60}\d)(?=[^\s]{0,60}[a-z])"  # letters and digits together
_WORD = r"(?:passwords?|passwd|passphrase|pass\s?codes?|pw)"
_SECRET = r"(?P<secret>[^\s\"'”\ue000-\uf8ff]+)"
# "password is Sunshine", "pw: hunter2". The word after "is" or ":" is the password unless it is ordinary English.
_PASSWORD_IS = re.compile(
    rf"(?P<lead>\b{_WORD}\b{_BETWEEN}{_IS})(?<![a-z])(?!(?:{_NOT_A_PASSWORD})\b)(?!\[){_SECRET}", re.I)
# "pass" and "PWD" have other meanings (a bus pass, a PWD card), so these need a ":" here, or digits below.
_PASS_COLON = re.compile(
    rf"(?P<lead>\b(?:pass|pwd)\b\s{{0,5}}[:=]\s{{0,5}}[\"'“]?)(?!(?:{_NOT_A_PASSWORD})\b)(?!\[){_SECRET}", re.I)
# "my password Sunshine88", "OTP is A7K9Q2": letters and digits together, soon after the word.
_MIXED_AFTER_WORD = re.compile(
    rf"(?P<lead>(?<![a-z])(?:{_WORD}|pass|pwd|{_PIN_WORD})(?![a-z])"
    rf"(?:(?:\s{{1,5}}[a-z']{{1,12}}){{0,6}}?{_IS}|{_BETWEEN}[\s,(\"'“]{{1,5}}))(?<![a-z])"
    rf"(?!{_AN_AMOUNT}){_MIXED}(?P<secret>[^\s\"'”\ue000-\uf8ff]{{4,}})", re.I)


def redact(text: str) -> tuple[str, dict[str, int]]:
    """Returns the safe text, and how many of each kind were hidden."""
    counts: Counter[str] = Counter()
    kept: list[str] = []

    def hide(pattern: re.Pattern, kind: str, placeholder: str) -> None:
        nonlocal text

        def replace(match: re.Match) -> str:
            if pattern is _CARD and _AMOUNTS.fullmatch(match.group()):
                return match.group()
            counts[kind] += 1
            return (match.groupdict().get("lead") or "") + placeholder
        text = pattern.sub(replace, text)

    def keep(pattern: re.Pattern) -> None:
        # Swap each match for one private-use character, so later rules can't touch it.
        nonlocal text

        def replace(match: re.Match) -> str:
            if len(kept) >= 6000:
                return match.group()
            kept.append(match.group())
            return chr(0xE000 + len(kept) - 1)
        text = pattern.sub(replace, text)

    text = clean(text)
    keep(_REF)
    keep(_DATE)
    keep(_PHONE)
    hide(_CARD, "card", CARD)
    hide(_CARD_SHAPES, "card", CARD)
    hide(_PASSWORD_IS, "password", PASSWORD)
    hide(_PASS_COLON, "password", PASSWORD)
    hide(_MIXED_AFTER_WORD, "password", PASSWORD)
    hide(_SPELLED, "code", CODE)
    if _SECRET_WORD.search(text):
        hide(_CODE_APART, "code", CODE)
        hide(_CODE_AFTER_WORD, "code", CODE)
        keep(_MONEY)
        hide(_CODE, "code", CODE)
    else:
        keep(_MONEY)
        keep(_GROUPED)
        hide(_SIX_DIGITS, "code", CODE)
    return re.sub("[\ue000-\uf8ff]", lambda m: kept[ord(m.group()) - 0xE000], text), dict(counts)
