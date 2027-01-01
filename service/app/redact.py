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
# 13 or more digits with a little space or punctuation between them.
_CARD = re.compile(r"(?<!\d)\d(?:[\s.\-\u2010-\u2015]{0,4}\d){12,}|(?<!\d)\d(?:[\s.,/_*|:;~+\-\u2010-\u2015]{0,4}\d){12,18}(?!\d)")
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
# (?>...) means no second guessing: the linking words can't be taken for the password itself.
_LINK = r"(?>(?:\s*(?:\b(?:ko|po|is|was|ay|now|yung|ang)\b|[:=\-]))*\s*[\"'“]?)"
_NOT_A_PASSWORD = ("not|no|wrong|incorrect|invalid|expired|being|still|blocked|locked|always|never|now|too|gone|changed"
                   "|rejected|required|correct|forgotten|lost|hacked|stolen|asking|what|why|the|a|an|my|and|but|or|to|for"
                   "|reset|saved|weak|strong|different|same|working|hindi|mali|ayaw|nakalimutan|failing|failed|showing"
                   "|safe|secure|compromised|known|needed|very|also|already|just|unable|that|this|it|in|on|ok|okay"
                   "|delayed|missing|pa|na|daw|raw|ba|kasi|when|if|because|so|from|with|please")
# "password is Sunshine", "pw: hunter2". The word after "is" or ":" is the password unless it is ordinary English.
_PASSWORD_IS = re.compile(
    rf"(?P<lead>\b(?:passwords?|passphrase|pass|pw|pwd)\b(?=[^\n]{{0,15}}(?:\bis\b|\bwas\b|\bay\b|[:=])){_LINK})"
    rf"(?<=[\s:=\"'“\-])(?!(?:{_NOT_A_PASSWORD})\b)(?!\[)(?P<secret>[^\s\"'”]+)", re.I)
# "my password Sunshine88", "the password I gave was Sunshine88": letters and digits together, soon after the word.
_PASSWORD_NEAR = re.compile(
    r"(?P<lead>\b(?:passwords?|passphrase|pw|pwd)\b(?:[^\w\n\ue000-\uf8ff]+[a-z']+){0,4}[^\w\n\ue000-\uf8ff]+)"
    r"(?P<secret>(?=[^\s]*\d)(?=[^\s]*[a-z])[^\s\ue000-\uf8ff]{5,})", re.I)


def redact(text: str) -> tuple[str, dict[str, int]]:
    """Returns the safe text, and how many of each kind were hidden."""
    counts: Counter[str] = Counter()
    kept: list[str] = []

    def hide(pattern: re.Pattern, kind: str, placeholder: str) -> None:
        nonlocal text

        def replace(match: re.Match) -> str:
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
    hide(_PASSWORD_IS, "password", PASSWORD)
    hide(_PASSWORD_NEAR, "password", PASSWORD)
    hide(_SPELLED, "code", CODE)
    if _SECRET_WORD.search(text):
        hide(_CODE_AFTER_WORD, "code", CODE)
        keep(_MONEY)
        hide(_CODE, "code", CODE)
    else:
        keep(_MONEY)
        keep(_GROUPED)
        hide(_SIX_DIGITS, "code", CODE)
    return re.sub("[\ue000-\uf8ff]", lambda m: kept[ord(m.group()) - 0xE000], text), dict(counts)
