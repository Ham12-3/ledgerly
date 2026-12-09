"""FastAPI /chat: session binding, masked history, and end-to-end turns with the mock LLM."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from mock_bank import get_bank


@pytest.fixture
def client(rails):
    return TestClient(create_app(rails=rails))


def chat(client, message, session="s1", customer="C001"):
    return client.post("/chat", json={"session_id": session, "customer_id": customer, "message": message})


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_chat_returns_reply_and_rails(client):
    body = chat(client, "hello").json()
    assert body["reply"].startswith("Hello! I'm Ledgerly Assist")
    assert "dialog:greeting" in body["rails"]


def test_balance_end_to_end(client):
    assert "£1,243.56" in chat(client, "what's my balance").json()["reply"]
    assert "£87.12" in chat(client, "what's my balance", session="s2", customer="C002").json()["reply"]


def test_session_cannot_switch_customer(client):
    assert chat(client, "hello", session="s3", customer="C001").status_code == 200
    response = chat(client, "what's my balance", session="s3", customer="C002")
    assert response.status_code == 403


def test_unknown_customer_refused(client):
    assert chat(client, "hello", customer="C999").status_code == 403


@pytest.mark.parametrize(
    "payload",
    [
        {"session_id": "", "customer_id": "C001", "message": "hi"},
        {"session_id": "s", "customer_id": "C001", "message": ""},
        {"session_id": "s", "customer_id": "C001", "message": "x" * 2001},
        {"session_id": "s/../x", "customer_id": "C001", "message": "hi"},
    ],
)
def test_input_validation(client, payload):
    assert client.post("/chat", json=payload).status_code == 422


def test_confirmation_across_requests(client):
    first = chat(client, "freeze my card", session="s4").json()
    assert "Reply yes to confirm" in first["reply"]
    assert get_bank().card("C001", "C001")["status"] == "active"
    chat(client, "yes", session="s4")
    assert get_bank().card("C001", "C001")["status"] == "frozen"


def test_history_is_stored_masked(client, mock_llm):
    chat(client, "my card number is 4539 1488 0343 6467", session="s5")
    chat(client, "hello", session="s5")
    assert all("4539 1488 0343 6467" not in p for p in mock_llm.prompts[-5:])
