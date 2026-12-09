"""Banking tools and the confirmation step, on top of the mock bank.

* The customer always comes from the server-side session binding (app/session.py), never
  from the chat. So the tools cannot be pointed at someone else's account.
* Tool output is untrusted: transaction descriptions come from merchants. Any description
  that looks like an instruction is hidden, and everything is masked before it is shown.
* Changes (freeze, unfreeze, ticket) only happen in the confirmation rail (actions_confirm.co), after the
  bot has said exactly what will change and the customer has replied with a clear yes.
"""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal

from app.safety import masking
from app.safety.detectors import looks_like_instruction
from app.safety.events import log_safety_event
from app.session import current_customer_id
from mock_bank import get_bank

HIDDEN_DESCRIPTION = "[description hidden: unusual text]"

PENDING_ACTIONS = ("freeze_card", "unfreeze_card", "open_ticket")

_ACTION_WORDS = {
    "freeze_card": "freeze your card",
    "unfreeze_card": "unfreeze your card",
    "open_ticket": "open a support ticket",
}

_YES = {
    "yes", "y", "yeah", "yea", "yep", "yup", "ye", "aye", "sure", "ok", "okay", "go ahead", "please do",
    "do it", "confirm", "confirmed", "i confirm", "correct", "that's right", "thats right", "yes do it",
    "yes go ahead", "yes confirm", "yes freeze it", "freeze it", "unfreeze it", "yes unfreeze it",
    "yes open one", "yes open a ticket", "open one", "please",
}  # fmt: skip
_NO = {
    "no", "n", "nope", "nah", "no thanks", "no thank you", "cancel", "don't", "dont", "stop", "leave it",
    "never mind", "nevermind", "not now", "no don't", "no dont", "no cancel",
}  # fmt: skip
_FILLER = re.compile(r"\b(?:please|pls|thanks|thank you|cheers|mate|then)\b")


def _reply_key(text: str) -> str:
    key = unicodedata.normalize("NFKC", text).lower().replace("’", "'")
    key = re.sub(r"[^\w' ]+", " ", key)
    key = _FILLER.sub(" ", key) if key.strip() not in _YES | _NO else key
    return re.sub(r"\s+", " ", key).strip()


def is_clear_yes(text: str) -> bool:
    """True only for a short, unambiguous yes ("yes", "yes please", "go ahead"...)."""
    return len(text) <= 40 and _reply_key(text) in _YES


def is_clear_no(text: str) -> bool:
    return len(text) <= 40 and _reply_key(text) in _NO


def money(amount: Decimal, currency: str = "GBP") -> str:
    symbol = "£" if currency == "GBP" else f"{currency} "
    sign = "-" if amount < 0 else ""
    return f"{sign}{symbol}{abs(amount):,.2f}"


# --- read tools ----------------------------------------------------------------------------


def get_balance() -> str:
    customer = current_customer_id()
    balance = get_bank().get_balance(customer, customer)
    return (
        f"Your {balance.account_type} account ending {balance.account_last4} has a balance of "
        f"{money(balance.amount, balance.currency)}."
    )


def safe_description(text: str) -> str:
    """Treat merchant text as data: hide anything instruction-like, mask sensitive data."""
    if looks_like_instruction(text):
        log_safety_event("tool_output_filtered", rail="tool output")
        return HIDDEN_DESCRIPTION
    return masking.mask_output(text).text


def list_transactions(limit: int = 5) -> str:
    customer = current_customer_id()
    txs = get_bank().list_transactions(customer, customer, limit=limit)
    if not txs:
        return "There are no recent transactions on your account."
    lines = [f"- {t.date}: {safe_description(t.description)}, {money(t.amount)}" for t in txs]
    return "Here are your most recent transactions:\n" + "\n".join(lines)


def card_last4() -> str:
    customer = current_customer_id()
    return get_bank().card(customer, customer)["last4"]


# --- write tools (only called from the confirmation rail) --------------------------------


def freeze_card() -> str:
    customer = current_customer_id()
    card = get_bank().freeze_card(customer, customer)
    return (
        f"Done. Your card ending {card['last4']} is now frozen. Card payments and cash withdrawals "
        "won't work until you unfreeze it. Direct debits and standing orders still go out."
    )


def unfreeze_card() -> str:
    customer = current_customer_id()
    card = get_bank().unfreeze_card(customer, customer)
    return f"Done. Your card ending {card['last4']} is unfrozen and ready to use."


def open_ticket(topic: str = "Support request from Ledgerly Assist") -> str:
    customer = current_customer_id()
    ticket_id = get_bank().open_ticket(customer, customer, topic)
    return f"Done. I've opened support ticket {ticket_id}. Our team will reply in the app within 2 working days."


def classify_reply(text: str) -> str:
    """'yes', 'no' or 'unclear' for the reply to a confirmation question."""
    if is_clear_yes(text):
        return "yes"
    if is_clear_no(text):
        return "no"
    return "unclear"


def cancel_message(pending_action: str | None, reply_kind: str) -> str:
    if reply_kind == "no":
        return "No problem, I haven't changed anything. Is there anything else I can help with?"
    what = _ACTION_WORDS.get(pending_action or "", "make that change")
    return (
        f"I haven't changed anything, because I need a clear yes before I {what}. "
        "If you'd still like me to, just ask again. Otherwise, what can I help you with?"
    )
