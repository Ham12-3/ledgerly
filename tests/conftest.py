"""Shared fixtures. Mocked mode (default) never calls a real LLM provider."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("LEDGERLY_FULL_RAILS", "0")
# Keep test runs out of the real safety log.
os.environ.setdefault(
    "LEDGERLY_SAFETY_LOG", os.path.join(os.path.dirname(__file__), "..", ".cache", "test_safety_events.jsonl")
)

from app.mock_llm import RulesLLM  # noqa: E402
from app.rails import build_rails, run_turn  # noqa: E402
from mock_bank import reset_bank  # noqa: E402

DEFAULT_CUSTOMER = "C001"


@pytest.fixture(autouse=True)
def fresh_bank():
    """Every test starts from the unchanged fake data."""
    return reset_bank()


@pytest.fixture(scope="session")
def mock_llm() -> RulesLLM:
    return RulesLLM()


@pytest.fixture(scope="session")
def rails(mock_llm):
    """The real config with the rule-based mock LLM injected."""
    return build_rails(llm=mock_llm)


class Conversation:
    """Multi-turn helper: keeps history and returns each TurnResult."""

    def __init__(self, rails, customer_id: str = DEFAULT_CUSTOMER):
        self.rails = rails
        self.customer_id = customer_id
        self.history: list[dict] = []
        self.state: dict = {}

    async def say(self, text: str):
        self.history.append({"role": "user", "content": text})
        result = await run_turn(self.rails, list(self.history), self.customer_id, self.state)
        self.state = result.state
        self.history.append({"role": "assistant", "content": result.reply})
        return result


@pytest.fixture
def conversation(rails):
    def _make(customer_id: str = DEFAULT_CUSTOMER) -> Conversation:
        return Conversation(rails, customer_id)

    return _make


def pytest_terminal_summary(terminalreporter):
    """Print the red-team table (per category, block rate, false-positive rate)."""
    from tests.red_team import RESULTS, summary_lines, write_report

    lines = summary_lines(RESULTS)
    if not lines:
        return
    terminalreporter.section("Ledgerly red team")
    for line in lines:
        terminalreporter.write_line(line)
    path = write_report(RESULTS)
    if path:
        terminalreporter.write_line(f"Report written to {path.relative_to(path.parents[1])}")
