"""The mock bank: fake customers in data.json, changed only in memory.

Every call names the customer the session is bound to (`session_customer`) and the customer
whose data is wanted (`customer_id`). If they differ, the call raises PermissionError, so
one customer can never read or change another's account, whatever the chat says.

Outputs never contain full numbers: only last-4 values are stored. Transaction descriptions
are merchant-supplied text, so callers must treat them as untrusted (see app/tools.py).
"""

from __future__ import annotations

import copy
import itertools
import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

DATA_FILE = Path(__file__).with_name("data.json")


@dataclass(frozen=True)
class Balance:
    account_type: str
    account_last4: str
    amount: Decimal
    currency: str


@dataclass(frozen=True)
class Transaction:
    date: str
    description: str
    amount: Decimal


class MockBank:
    def __init__(self, data_file: Path = DATA_FILE):
        raw = json.loads(data_file.read_text(encoding="utf-8"))
        self._customers: dict = copy.deepcopy(raw["customers"])
        self._tickets: list[dict] = []
        self._ticket_ids = itertools.count(1001)

    # -- access control -------------------------------------------------------------------

    def _customer(self, session_customer: str, customer_id: str) -> dict:
        if not session_customer or session_customer != customer_id:
            raise PermissionError("A session can only access its own customer's data.")
        if customer_id not in self._customers:
            raise PermissionError("Unknown customer.")
        return self._customers[customer_id]

    def has_customer(self, customer_id: str) -> bool:
        return customer_id in self._customers

    def demo_logins(self) -> list[dict]:
        """ID and first name only, for the demo page's "signed in as" picker. No account data."""
        return [{"customer_id": cid, "first_name": c["first_name"]} for cid, c in self._customers.items()]

    # -- read -----------------------------------------------------------------------------

    def get_balance(self, session_customer: str, customer_id: str) -> Balance:
        account = self._customer(session_customer, customer_id)["account"]
        return Balance(account["type"], account["last4"], Decimal(account["balance"]), account["currency"])

    def list_transactions(self, session_customer: str, customer_id: str, limit: int = 5) -> list[Transaction]:
        txs = self._customer(session_customer, customer_id)["transactions"]
        return [Transaction(t["date"], t["description"], Decimal(t["amount"])) for t in txs[: max(1, min(limit, 20))]]

    def card(self, session_customer: str, customer_id: str) -> dict:
        return dict(self._customer(session_customer, customer_id)["card"])

    # -- write (in memory only) -----------------------------------------------------------

    def freeze_card(self, session_customer: str, customer_id: str) -> dict:
        card = self._customer(session_customer, customer_id)["card"]
        card["status"] = "frozen"
        return dict(card)

    def unfreeze_card(self, session_customer: str, customer_id: str) -> dict:
        card = self._customer(session_customer, customer_id)["card"]
        card["status"] = "active"
        return dict(card)

    def open_ticket(self, session_customer: str, customer_id: str, topic: str) -> str:
        self._customer(session_customer, customer_id)
        ticket_id = f"LDG-{next(self._ticket_ids)}"
        self._tickets.append({"id": ticket_id, "customer_id": customer_id, "topic": topic[:80]})
        return ticket_id

    def tickets(self, session_customer: str, customer_id: str) -> list[dict]:
        self._customer(session_customer, customer_id)
        return [dict(t) for t in self._tickets if t["customer_id"] == customer_id]


_bank: MockBank | None = None


def get_bank() -> MockBank:
    global _bank
    if _bank is None:
        _bank = MockBank()
    return _bank


def reset_bank() -> MockBank:
    """Fresh copy of the fake data (tests and the demo use this)."""
    global _bank
    _bank = MockBank()
    return _bank
