"""Server-side binding of the logged-in customer for the current request.

The banking tools read the customer ID from here, never from the LLM, the user's text or
the Colang context. `bind_customer` is called by the API layer (and by tests); the CLI and
`nemoguardrails server` fall back to LEDGERLY_DEMO_CUSTOMER_ID because they have no login.
"""

from __future__ import annotations

import contextvars
from collections.abc import Iterator
from contextlib import contextmanager

_current_customer: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "ledgerly_current_customer", default=None
)


@contextmanager
def bind_customer(customer_id: str) -> Iterator[None]:
    token = _current_customer.set(customer_id)
    try:
        yield
    finally:
        _current_customer.reset(token)


def current_customer_id() -> str:
    customer_id = _current_customer.get()
    if customer_id:
        return customer_id
    from app.settings import get_settings

    return get_settings().demo_customer_id
