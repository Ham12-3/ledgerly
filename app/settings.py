"""Runtime settings read from the environment (and `.env`). No secrets are stored here."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"

load_dotenv(PROJECT_ROOT / ".env", override=False)

# Engine name our custom Claude provider is registered under (see app/llm_provider.py).
ANTHROPIC_ENGINE = "ledgerly_anthropic"


def _env(name: str, default: str) -> str:
    value = os.environ.get(name, "").strip()
    return value or default


@dataclass(frozen=True)
class Settings:
    provider: str
    main_model: str
    check_model: str
    main_effort: str
    check_effort: str
    embeddings_engine: str
    embeddings_model: str
    demo_customer_id: str
    full_rails: bool


def get_settings() -> Settings:
    provider = _env("LEDGERLY_LLM_PROVIDER", "anthropic").lower()
    if provider not in {"anthropic", "openai"}:
        raise ValueError(f"LEDGERLY_LLM_PROVIDER must be 'anthropic' or 'openai', got {provider!r}")
    default_main = "claude-opus-5-5" if provider == "anthropic" else ""
    default_check = "claude-haiku-5-5" if provider == "anthropic" else ""
    main_model = _env("LEDGERLY_MAIN_MODEL", default_main)
    if not main_model:
        raise ValueError("Set LEDGERLY_MAIN_MODEL to an OpenAI chat model name when using openai.")
    return Settings(
        provider=provider,
        main_model=main_model,
        check_model=_env("LEDGERLY_CHECK_MODEL", default_check) or main_model,
        main_effort=_env("LEDGERLY_MAIN_EFFORT", "medium"),
        check_effort=_env("LEDGERLY_CHECK_EFFORT", "low"),
        embeddings_engine=_env("LEDGERLY_EMBEDDINGS_ENGINE", "FastEmbed"),
        embeddings_model=_env("LEDGERLY_EMBEDDINGS_MODEL", "all-MiniLM-L6-v2"),
        demo_customer_id=_env("LEDGERLY_DEMO_CUSTOMER_ID", "C001"),
        full_rails=_env("LEDGERLY_FULL_RAILS", "0") == "1",
    )
