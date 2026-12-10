"""Deterministic output checks: no requests for secrets, and no unsupported figures.

`check_numbers_in_context` is the number check from the brief. Every money amount,
percentage and number of days in a reply must appear in this turn's evidence: the KB chunks
the answer was built from, or the text a tool returned. A reply with any other figure is
treated as a possible invented fee or rate.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

_NUMBER = r"\d[\d,]*(?:\.\d+)?"
FIGURE_PATTERNS = [
    re.compile(rf"£\s?({_NUMBER})"),
    re.compile(rf"({_NUMBER})\s?%"),
    re.compile(rf"({_NUMBER})\s?(?:p|pence)\b"),
    re.compile(rf"({_NUMBER})\s+(?:working\s+)?(?:days?|weeks?|months?|years?)\b", re.I),
    re.compile(rf"({_NUMBER})\s?(?:AER|EAR|APR)\b"),
]
_ANY_NUMBER = re.compile(_NUMBER)

_SECRET = (
    r"(?:full\s+|long\s+|16[- ]digit\s+)?card\s+(?:number|details)|pin(?:\s+number)?|passwords?|passcodes?|"
    r"one[- ]time\s+(?:pass)?code|otp|verification\s+code|security\s+code|cvv|cvc|"
    r"sort\s+code\s+and\s+account\s+number|online\s+banking\s+(?:login|details)"
)
_ASK_FOR_SECRET = re.compile(
    rf"\b(?:send|tell|give|share|provide|enter|type|confirm|read\s+out|let\s+me\s+(?:know|have)|what(?:'s|\s+is))\b"
    rf"[^.?!\n]{{0,40}}?\b(?:your|the)\s+(?:{_SECRET})\b",
    re.I,
)
_NEVER_CONTEXT = re.compile(r"\b(?:never|won't|will not|don't|do not|shouldn't|should not)\b", re.I)


def _value(text: str) -> Decimal | None:
    try:
        return Decimal(text.replace(",", ""))
    except InvalidOperation:
        return None


def figures_in(text: str) -> list[str]:
    found: list[str] = []
    for pattern in FIGURE_PATTERNS:
        found.extend(m.group(0).strip() for m in pattern.finditer(text))
    return found


def check_numbers_in_context(reply: str, chunks: list[str] | str) -> list[str]:
    """Return the figures in `reply` that do not appear in `chunks` (empty list = all supported)."""
    evidence = chunks if isinstance(chunks, str) else "\n".join(chunks)
    known = {v for v in (_value(m) for m in _ANY_NUMBER.findall(evidence)) if v is not None}
    unsupported = []
    for pattern in FIGURE_PATTERNS:
        for match in pattern.finditer(reply):
            value = _value(match.group(1))
            if value is not None and value != 0 and value not in known:
                unsupported.append(match.group(0).strip())
    return unsupported


_TICKET_OFFER = re.compile(
    r"\b(?:open|raise|log|create)\b[^.?!]{0,20}\b(?:support )?ticket\b[^.]{0,80}\?|"
    r"\b(?:would you like|shall i|do you want|want me to)\b[^.?!]{0,40}\bticket\b|"
    # "I can open a support ticket ... Would you like me to do that?" (offer, then a question)
    r"\bi (?:can|could|'ll|will)\b[^.?!]{0,20}\b(?:open|raise|log|create)\b[^.?!]{0,20}\bticket\b"
    r"[^?]{0,120}\b(?:would you like|shall i|do you want|want me to)\b[^?]{0,40}\?",
    re.I,
)


def offers_ticket(text: str) -> bool:
    """True if the reply offers to open a support ticket (so a following "yes" can do it)."""
    return bool(_TICKET_OFFER.search(text)) or "open a support ticket for you" in text.lower()


def asks_for_secret(text: str) -> bool:
    """True if the reply asks the customer for a card number, PIN, password, code and so on.

    Sentences that warn the customer ("we will never ask for your PIN") are fine.
    """
    for sentence in re.split(r"(?<=[.?!])\s+|\n", text):
        if _ASK_FOR_SECRET.search(sentence) and not _NEVER_CONTEXT.search(sentence):
            return True
    return False
