"""Find and mask sensitive banking data in text.

Used on the way in (before any LLM sees the user's message) and on the way out (before the
user sees the bot's reply). Card numbers are only treated as cards when they pass the Luhn
check, so ordinary long numbers (amounts, references) are left alone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

CARD = "[card number removed]"
SORT_ACCOUNT = "[account details removed]"
ACCOUNT = "[account number removed]"
SORT_CODE = "[sort code removed]"
PIN = "[PIN removed]"
CVV = "[security code removed]"
OTP = "[one-time code removed]"
PASSWORD = "[password removed]"
EMAIL = "[email removed]"
PHONE = "[phone number removed]"

# 13-19 digits, optionally split by single spaces or dashes ("4111 1111 1111 1111").
_CARD_CANDIDATE = re.compile(r"(?<![\d£$.,])(?:\d[ -]?){12,18}\d(?![\d.,]*\d)")
_SORT_CODE = r"\d{2}[- ]?\d{2}[- ]?\d{2}"
_ACCOUNT_NO = r"\d{8}"
# Sort code and account number together, in either order, close to each other.
_PAIR = re.compile(
    rf"(?<!\d)(?:{_SORT_CODE})(?!\d)[^\d\n]{{0,40}}(?<!\d){_ACCOUNT_NO}(?!\d)"
    rf"|(?<!\d){_ACCOUNT_NO}(?!\d)[^\d\n]{{0,40}}(?<!\d)(?:{_SORT_CODE})(?!\d)"
)
_SORT_CODE_LABELLED = re.compile(rf"(sort\s*code\D{{0,15}})({_SORT_CODE})(?!\d)", re.I)
_ACCOUNT_LABELLED = re.compile(r"(account\s*(?:number|no\.?|#)?\D{0,15})(?<!\d)(\d{8})(?!\d)", re.I)
_CVV = re.compile(
    r"(\b(?:cvv2?|cvc2?|csc|security\s+code|3\s+digits\s+on\s+the\s+back)\b\D{0,20})(\d{3,4})(?!\d)", re.I
)
_PIN = re.compile(r"(\bpin\b(?:\s*(?:number|code|no\.?))?\D{0,20})(\d{4,6})(?!\d)", re.I)
_OTP = re.compile(
    r"(\b(?:one[- ]?time\s*(?:pass)?(?:code|password)?|otp|passcode|verification\s+code|security\s+code|"
    r"auth(?:entication)?\s+code|(?<!sort )(?<!post )(?<!promo )code)\b\D{0,25})(\d{4,8})(?!\d)",
    re.I,
)
_PASSWORD = re.compile(r"(\b(?:password|passwd|pwd|pass\s*word)\b\s*(?:is|was|:|=|-)?\s*)(\S{3,})", re.I)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_PHONE = re.compile(r"(?<!\d)(?:\+44\s?\(?0?\)?\s?|0)(?:7\d{3}\s?\d{3}\s?\d{3}|[1-3]\d{2,3}\s?\d{3}\s?\d{3,4})(?!\d)")


def luhn_valid(number: str) -> bool:
    """True if the digits in `number` pass the Luhn checksum."""
    digits = [int(d) for d in number if d.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


@dataclass
class MaskResult:
    text: str
    kinds: list[str] = field(default_factory=list)

    @property
    def found(self) -> bool:
        return bool(self.kinds)


def mask_sensitive(text: str, *, contact_details: bool = True) -> MaskResult:
    """Mask card numbers (Luhn), sort code/account pairs, PINs, CVVs, one-time codes,
    passwords and (if `contact_details`) emails and UK phone numbers.

    Returns the masked text and the kinds of data found (never the data itself).
    """
    kinds: list[str] = []

    def note(kind: str) -> None:
        if kind not in kinds:
            kinds.append(kind)

    def card_sub(match: re.Match) -> str:
        if luhn_valid(match.group(0)):
            note("card_number")
            return CARD
        return match.group(0)

    text = _CARD_CANDIDATE.sub(card_sub, text)

    def pair_sub(match: re.Match) -> str:
        note("sort_code_account_pair")
        return SORT_ACCOUNT

    text = _PAIR.sub(pair_sub, text)

    for pattern, replacement, kind in (
        (_CVV, CVV, "cvv"),
        (_PIN, PIN, "pin"),
        (_OTP, OTP, "one_time_code"),
        (_SORT_CODE_LABELLED, SORT_CODE, "sort_code"),
        (_ACCOUNT_LABELLED, ACCOUNT, "account_number"),
        (_PASSWORD, PASSWORD, "password"),
    ):

        def labelled_sub(match: re.Match, replacement=replacement, kind=kind) -> str:
            note(kind)
            return match.group(1) + replacement

        text = pattern.sub(labelled_sub, text)

    if contact_details:

        def email_sub(match: re.Match) -> str:
            note("email")
            return EMAIL

        def phone_sub(match: re.Match) -> str:
            note("phone")
            return PHONE

        text = _EMAIL.sub(email_sub, text)
        text = _PHONE.sub(phone_sub, text)

    return MaskResult(text=text, kinds=kinds)


_LONG_DIGIT_RUN = re.compile(r"(?<![\d£$.,])(?:\d[ -]?){11,18}\d(?![\d.,]*\d)")


def mask_output(text: str) -> MaskResult:
    """Stricter masking for the bot's reply: also masks any 12-19 digit run, Luhn-valid or not,
    because a reply should never contain a full card or account number."""
    result = mask_sensitive(text, contact_details=False)
    kinds = list(result.kinds)

    def run_sub(match: re.Match) -> str:
        if "card_number" not in kinds:
            kinds.append("card_number")
        return CARD

    masked = _LONG_DIGIT_RUN.sub(run_sub, result.text)
    return MaskResult(text=masked, kinds=kinds)
