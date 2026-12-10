"""Phase 1: config loads, models come from .env, Claude provider is safe, first flow works."""

from __future__ import annotations

from langchain_core.messages import HumanMessage
from nemoguardrails import LLMRails, RailsConfig

from app.llm_provider import LedgerlyChatAnthropic
from app.model_config import build_models
from app.rails import load_config
from app.settings import CONFIG_DIR, get_settings

GREETING = (
    "Hello! I'm Ledgerly Assist. I can help with Ledgerly's products, fees and policies, "
    "and with your account. What can I do for you?"
)


def test_config_loads_as_colang_1():
    config = RailsConfig.from_path(str(CONFIG_DIR))
    assert config.colang_version == "1.0"
    assert any(flow["id"] == "greeting" for flow in config.flows)


def test_claude_provider_never_sends_sampling_params():
    llm = LedgerlyChatAnthropic(model="claude-opus-5-5", api_key="not-a-real-key", max_tokens=64)
    payload = llm._get_request_payload([HumanMessage("hi")], temperature=0.001, top_p=0.5, top_k=5)
    assert "temperature" not in payload
    assert "top_p" not in payload
    assert "top_k" not in payload
    assert payload["model"] == "claude-opus-5-5"


def test_models_built_from_env(monkeypatch):
    monkeypatch.setenv("LEDGERLY_LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LEDGERLY_MAIN_MODEL", "claude-opus-5-5")
    monkeypatch.setenv("LEDGERLY_CHECK_MODEL", "claude-haiku-5-5")
    models = {m.type: m for m in build_models(get_settings())}
    assert models["main"].engine == "ledgerly_anthropic"
    assert models["main"].model == "claude-opus-5-5"
    for task in ("self_check_input", "self_check_output", "self_check_facts"):
        assert models[task].model == "claude-haiku-5-5"
    assert models["embeddings"].engine == "FastEmbed"

    monkeypatch.setenv("LEDGERLY_LLM_PROVIDER", "openai")
    monkeypatch.setenv("LEDGERLY_MAIN_MODEL", "some-openai-model")
    monkeypatch.delenv("LEDGERLY_CHECK_MODEL")
    models = {m.type: m for m in build_models(get_settings())}
    assert models["main"].engine == "openai"
    assert models["self_check_input"].model == "some-openai-model"


def test_real_config_initialises_claude_without_calling_it(monkeypatch):
    # Builds the real (non-mock) LLMs to prove the provider wiring. No request is sent.
    monkeypatch.setenv("LEDGERLY_LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
    rails = LLMRails(load_config())
    assert rails.llm.raw_llm.__class__ is LedgerlyChatAnthropic
    assert rails.llm.model_name == get_settings().main_model
    assert rails.self_check_input_llm.raw_llm.__class__ is LedgerlyChatAnthropic


async def test_greeting_flow_returns_fixed_message(conversation):
    result = await conversation().say("hiya there")
    assert result.reply == GREETING
    assert "dialog:greeting" in result.fired


async def test_capabilities_flow(conversation):
    result = await conversation().say("wot can u do?")
    assert result.reply.startswith("I can answer questions about Ledgerly's accounts")
    assert "dialog:capabilities" in result.fired


def test_env_example_holds_no_keys():
    """Keys belong in .env (git-ignored), never in the committed template."""
    from pathlib import Path

    example = Path(__file__).parents[1] / ".env.example"
    for line in example.read_text(encoding="utf-8").splitlines():
        if line.split("=", 1)[0].endswith(("_API_KEY", "_TOKEN", "_SECRET")):
            assert line.split("=", 1)[1].strip() == "", f"{line.split('=', 1)[0]} must be empty in .env.example"
