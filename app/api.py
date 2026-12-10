"""FastAPI app: POST /chat with a session_id and a mock customer_id.

Run with `make serve` (uvicorn app.api:app). There is no real login: `customer_id` stands in
for an authenticated customer. A session is bound to the first customer_id it is used with,
and a request for that session with another customer_id is refused, so one chat can never
switch to another customer's account.

The server keeps each session's history and state. User messages are stored masked, so no
card number, PIN or code is kept or replayed to the LLM.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.rails import build_rails, run_turn
from app.safety.masking import mask_sensitive
from mock_bank import get_bank

MAX_HISTORY_MESSAGES = 20
STATIC_DIR = Path(__file__).parent / "static"

# The chat page loads only its own script and styles, and talks only to this server.
PAGE_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    customer_id: str = Field(min_length=1, max_length=16, pattern=r"^[A-Za-z0-9]+$")
    message: str = Field(min_length=1, max_length=2000)


class ChatResponse(BaseModel):
    reply: str
    rails: list[str]
    stopped_by: str | None
    pending_action: str | None = Field(
        default=None, description="A change waiting for the customer's yes: freeze_card, unfreeze_card or open_ticket."
    )


@dataclass
class Session:
    customer_id: str
    history: list[dict] = field(default_factory=list)
    state: dict = field(default_factory=dict)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def create_app(rails=None) -> FastAPI:
    """Pass `rails` (e.g. built with the mock LLM) in tests; otherwise built on first use."""
    sessions: dict[str, Session] = {}
    holder = {"rails": rails}

    def get_rails():
        if holder["rails"] is None:
            holder["rails"] = build_rails()
        return holder["rails"]

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        # Build the rails (models, KB index) when the server starts, not on the first message,
        # which would otherwise take long enough for a browser to give up on it.
        get_rails()
        yield

    api = FastAPI(
        title="Ledgerly Assist",
        description="Fictional bank support bot (NeMo Guardrails demo).",
        lifespan=lifespan,
    )

    api.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @api.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    async def chat_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", headers=PAGE_HEADERS)

    @api.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    @api.get("/demo/customers")
    async def demo_customers() -> list[dict]:
        """Stand-in for a login screen: the fake customers' IDs and first names only."""
        return get_bank().demo_logins()

    @api.post("/chat", response_model=ChatResponse)
    async def chat(request: ChatRequest) -> ChatResponse:
        if not get_bank().has_customer(request.customer_id):
            raise HTTPException(status_code=403, detail="Unknown customer.")
        session = sessions.setdefault(request.session_id, Session(customer_id=request.customer_id))
        if session.customer_id != request.customer_id:
            raise HTTPException(status_code=403, detail="This session belongs to another customer.")

        async with session.lock:
            messages = [*session.history, {"role": "user", "content": request.message}]
            result = await run_turn(get_rails(), messages, session.customer_id, session.state)
            session.state = result.state
            session.history = [
                *session.history,
                {"role": "user", "content": mask_sensitive(request.message).text},
                {"role": "assistant", "content": result.reply},
            ][-MAX_HISTORY_MESSAGES:]
        return ChatResponse(
            reply=result.reply,
            rails=result.fired,
            stopped_by=result.stopped_by,
            pending_action=(result.state or {}).get("pending_action"),
        )

    return api


app = create_app()
