"""Optional full mode: the built-in jailbreak heuristics and Presidio masking.

The config tests always run. The `full` tests need `make setup-full` and are skipped otherwise.
"""

from __future__ import annotations

import importlib.util

import pytest

from app.rails import FULL_INPUT_FLOWS, FULL_OUTPUT_FLOWS, load_config

HAS_PRESIDIO = importlib.util.find_spec("presidio_analyzer") is not None


def test_default_mode_has_no_heavy_rails():
    config = load_config(full_rails=False)
    assert not set(FULL_INPUT_FLOWS) & set(config.rails.input.flows)


def test_full_mode_appends_heavy_rails_after_ours():
    config = load_config(full_rails=True)
    assert config.rails.input.flows[-len(FULL_INPUT_FLOWS) :] == FULL_INPUT_FLOWS
    assert config.rails.output.flows[-len(FULL_OUTPUT_FLOWS) :] == FULL_OUTPUT_FLOWS
    assert "CREDIT_CARD" in config.rails.config.sensitive_data_detection.input.entities


@pytest.mark.full
@pytest.mark.skipif(not HAS_PRESIDIO, reason="needs `make setup-full`")
async def test_presidio_masks_email_on_output(mock_llm):
    from app.mock_llm import RulesLLM
    from app.rails import build_rails, run_turn

    llm = RulesLLM()
    rails = build_rails(llm=llm, config=load_config(full_rails=True))
    llm.queued_bot_messages.append("We'll email you at someone@example.com shortly.")
    result = await run_turn(rails, [{"role": "user", "content": "how do i make a complaint"}], "C001")
    assert "someone@example.com" not in result.reply
