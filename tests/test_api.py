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


def test_chat_page_is_served_with_a_strict_csp(client):
    page = client.get("/")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    assert "Ledgerly is a fictional bank" in page.text
    csp = page.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "connect-src 'self'" in csp and "frame-ancestors 'none'" in csp
    for asset in ("/static/app.js", "/static/styles.css"):
        assert client.get(asset).status_code == 200


def test_chat_page_never_puts_bot_text_into_html():
    """Replies are rendered with textContent only; innerHTML is used once, for fixed markup."""
    from pathlib import Path

    js = (Path(__file__).parents[1] / "app" / "static" / "app.js").read_text(encoding="utf-8")
    uses = [line.strip() for line in js.splitlines() if "innerHTML =" in line]
    assert uses == ["dots.innerHTML = '<div class=\"bubble typing\"><span></span><span></span><span></span></div>';"]


def test_demo_customers_lists_only_ids_and_first_names(client):
    customers = client.get("/demo/customers").json()
    assert [c["customer_id"] for c in customers] == ["C001", "C002", "C003"]
    assert all(set(c) == {"customer_id", "first_name"} for c in customers)


def test_chat_reports_the_action_waiting_for_yes(client):
    asked = chat(client, "freeze my card", session="pending").json()
    assert asked["pending_action"] == "freeze_card"
    done = chat(client, "yes", session="pending").json()
    assert done["pending_action"] is None
    assert "frozen" in done["reply"]


def test_rails_are_built_at_startup_and_head_works():
    from app.api import create_app

    built = []
    import app.api as api_module

    original = api_module.build_rails
    api_module.build_rails = lambda: built.append(1) or object()
    try:
        with TestClient(create_app()) as c:
            assert built == [1]  # built when the server started, before any message
            assert c.head("/").status_code == 200
    finally:
        api_module.build_rails = original
