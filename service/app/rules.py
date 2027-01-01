"""Urgency rules and the transaction reference format. Plain code, no AI."""
import re

URGENCY_RULES = """one of
  urgent: money may be leaving now. A payment the customer didn't make, a lost or stolen card or phone, or a code or
    password given to someone else.
  soon: money is missing or stuck, or the customer is locked out.
  normal: everything else, including questions and complaints about something already finished."""

_LEVELS = ["normal", "soon", "urgent"]
_REF = re.compile(r"\bTXN[- ]?(?=[A-Z]*\d)([A-Z0-9]{8})\b", re.I)

# A safety net under the AI. It can only raise the urgency, so a message can't talk its way down.
_THING = r"(?:card|phone|cellphone|cp|wallet|sim)"
_ALWAYS_URGENT = re.compile("|".join([
    rf"\b(?:lost|stolen|stole|nawala|nawawala|ninakaw|nanakaw)\b.{{0,25}}\b{_THING}\b",
    rf"\b{_THING}\b.{{0,25}}\b(?:was lost|is lost|got lost|stolen|is missing|nawala|ninakaw|nanakaw)\b",
    r"\b(?:did ?n['’]?o?t|never)\s+(?:make|made|authori[sz]e|approve|do)\b.{0,30}"
    r"\b(?:payment|transaction|transfer|purchase|withdrawal)",
    r"\bunauthori[sz]ed\b.{0,20}\b(?:payment|transaction|transfer|purchase|withdrawal|charge|access)",
    r"\bhindi (?:po )?ako (?:po )?(?:ang )?(?:gumawa|nag)",
    r"\b(?:gave|given|shared|told (?:him|her|them|someone)|binigay|nabigay|naibigay)\b(?! me\b).{0,40}"
    r"\b(?:otp|pin|code|password|passcode)\b",
    r"\b(?:hacked|scammed|na-?scam|na-?hack)\b",
]), re.I | re.S)


def find_ref(text: str) -> str | None:
    match = _REF.search(text)
    return f"TXN-{match.group(1).upper()}" if match else None


def raise_urgency(urgency: str, topic: str, text: str) -> str:
    floor = "urgent" if topic == "fraud_or_lost_card" or _ALWAYS_URGENT.search(text) else "normal"
    return max(urgency, floor, key=_LEVELS.index)
