"""Loaded by NeMo Guardrails before it builds the LLMs (LLMRails.__init__ -> init()).

This one hook makes `.env` model settings apply everywhere: the Python API, the FastAPI
app, `nemoguardrails chat` and `nemoguardrails server`.
"""

from app.model_config import configure_rails_app


def init(app):
    configure_rails_app(app)
