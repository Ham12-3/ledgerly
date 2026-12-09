"""Builds the model list for the rails from `.env`, and registers our Claude provider.

`config/config.yml` keeps sensible defaults so the config also loads on its own; this module
replaces them with whatever `.env` says before NeMo initialises any LLM.
"""

from __future__ import annotations

import logging

from nemoguardrails.rails.llm.config import Model

from app.settings import ANTHROPIC_ENGINE, Settings, get_settings

log = logging.getLogger(__name__)

# Self-check tasks that get the (cheaper) check model instead of the main model.
CHECK_MODEL_TYPES = ("self_check_input", "self_check_output", "self_check_facts")


def build_models(settings: Settings) -> list[Model]:
    if settings.provider == "anthropic":
        engine = ANTHROPIC_ENGINE

        def params(effort: str) -> dict:
            return {"max_tokens": 4096, "reasoning_effort": effort}

    else:
        engine = "openai"

        def params(effort: str) -> dict:
            return {}

    models = [Model(type="main", engine=engine, model=settings.main_model, parameters=params(settings.main_effort))]
    models += [
        Model(type=task, engine=engine, model=settings.check_model, parameters=params(settings.check_effort))
        for task in CHECK_MODEL_TYPES
    ]
    models.append(Model(type="embeddings", engine=settings.embeddings_engine, model=settings.embeddings_model))
    return models


def configure_rails_app(app) -> None:
    """Called from config/config.py `init(app)`, before LLMs are initialised."""
    settings = get_settings()

    if app.llm is not None:
        # An LLM was injected (mocked tests, demo --mock): use it for every task and make
        # sure no real provider gets initialised.
        app.config.models = [
            Model(type="embeddings", engine=settings.embeddings_engine, model=settings.embeddings_model)
        ]
        return

    if settings.provider == "anthropic":
        from nemoguardrails.llm.frameworks import set_default_framework

        from app.llm_provider import register_providers

        set_default_framework("langchain")
        register_providers()

    app.config.models = build_models(settings)
    log.info(
        "Ledgerly models: provider=%s main=%s check=%s",
        settings.provider,
        settings.main_model,
        settings.check_model,
    )
