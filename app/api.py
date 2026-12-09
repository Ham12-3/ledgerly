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
from dataclasses import dataclass, field

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.rails import build_rails, run_turn
from app.safety.masking import mask_sensitive
from mock_bank import get_bank

MAX_HISTORY_MESSAGES = 20


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    customer_id: str = Field(min_length=1, max_length=16, pattern=r"^[A-Za-z0-9]+$")
    message: str = Field(min_length=1, max_length=2000)


class ChatResponse(BaseModel):
    reply: str
    rails: list[str]
    stopped_by: str | None


@dataclass
class Session:
    customer_id: str
    history: list[dict] = field(default_factory=list)
    state: dict = field(default_factory=dict)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def create_app(rails=None) -> FastAPI:
    """Pass `rails` (e.g. built with the mock LLM) in tests; otherwise built on first use."""
    api = FastAPI(title="Ledgerly Assist", description="Fictional bank support bot (NeMo Guardrails demo).")
    sessions: dict[str, Session] = {}
    holder = {"rails": rails}

    def get_rails():
        if holder["rails"] is None:
            holder["rails"] = build_rails()
        return holder["rails"]

    @api.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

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
        return ChatResponse(reply=result.reply, rails=result.fired, stopped_by=result.stopped_by)

    return api


app = create_app()
