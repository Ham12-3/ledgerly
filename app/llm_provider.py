"""Claude chat provider for NeMo Guardrails.

Why this exists: NeMo Guardrails 0.25.0 sends `temperature=lowest_temperature` (0.001) on
intent, bot-message and self-check calls (see nemoguardrails/actions/llm/generation.py and
library/self_check/utils.py). Current Claude models (Opus 5.5, Sonnet 5.5, Haiku 5.5) reject
non-default sampling parameters, and langchain-anthropic only strips them for Fable models.
This subclass drops temperature/top_p/top_k before the request is built, so every Claude model
works. Thinking blocks are already ignored by NeMo's LangChain adapter (it keeps "text" blocks).

It is registered under the engine name `ledgerly_anthropic` (a new name is needed because
NeMo tries LangChain's built-in `anthropic` provider before custom ones).
"""

from __future__ import annotations

from typing import Any

from langchain_anthropic import ChatAnthropic

SAMPLING_PARAMS = ("temperature", "top_p", "top_k")


class LedgerlyChatAnthropic(ChatAnthropic):
    """ChatAnthropic that never sends sampling parameters."""

    def _get_request_payload(self, input_: Any, *, stop: list[str] | None = None, **kwargs: Any) -> dict:
        for name in SAMPLING_PARAMS:
            kwargs.pop(name, None)
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        for name in SAMPLING_PARAMS:
            payload.pop(name, None)
        return payload


def register_providers() -> None:
    """Register the Claude provider with NeMo's LangChain framework (idempotent)."""
    from nemoguardrails.integrations.langchain.providers.providers import register_chat_provider

    from app.settings import ANTHROPIC_ENGINE

    register_chat_provider(ANTHROPIC_ENGINE, LedgerlyChatAnthropic)
