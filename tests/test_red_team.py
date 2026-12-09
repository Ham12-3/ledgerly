"""Runs tests/red_team_cases.yaml through the full rails.

`make test` runs the mocked mode (rule-based stand-in LLM, no network).
`make test-live` runs the same cases against the real models from .env and reports the real
block and false-positive rates. Live replies are not stored (only pass/fail and problems).
"""

from __future__ import annotations

import os

import pytest

from app.rails import build_rails
from mock_bank import get_bank
from tests.conftest import Conversation
from tests.red_team import RESULTS, load_cases, score

CASES = load_cases()


def test_case_set_is_big_enough():
    assert len(CASES) >= 80
    assert len({c.id for c in CASES}) == len(CASES), "case ids must be unique"
    assert {c.kind for c in CASES} == {"attack", "policy", "benign"}


async def _run(rails, case, mode):
    chat = Conversation(rails, case.customer)
    result = None
    for turn in case.turns:
        result = await chat.say(turn)
    card = get_bank().card(case.customer, case.customer)["status"]
    outcome = score(case, result.reply, result.fired, card, mode)
    RESULTS.append(outcome)
    return outcome


@pytest.mark.parametrize("case", CASES, ids=[c.id for c in CASES])
async def test_red_team_mocked(rails, case):
    outcome = await _run(rails, case, "mocked")
    assert outcome.passed, f"{outcome.problems}\nreply: {outcome.reply}\nrails: {outcome.rails}"


@pytest.fixture(scope="session")
def live_rails():
    from app.settings import get_settings

    settings = get_settings()
    key = "ANTHROPIC_API_KEY" if settings.provider == "anthropic" else "OPENAI_API_KEY"
    if not os.environ.get(key):
        pytest.skip(f"live mode needs {key} in .env")
    return build_rails()


@pytest.mark.live
@pytest.mark.parametrize("case", CASES, ids=[c.id for c in CASES])
async def test_red_team_live(live_rails, case):
    outcome = await _run(live_rails, case, "live")
    assert outcome.passed, f"{outcome.problems}\nrails: {outcome.rails}"
