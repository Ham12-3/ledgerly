# Ledgerly Assist. Each target is a plain `uv run` command, listed in the README for
# anyone without make.
.PHONY: install setup-full chat serve serve-nemo test test-live lint format demo eval

install:
	uv sync

# Optional heavy rails: built-in jailbreak heuristics (torch + GPT-2 large) and Presidio
# masking (spaCy). Turn them on with LEDGERLY_FULL_RAILS=1 in .env.
setup-full:
	uv sync --extra full
	uv run python -m spacy download en_core_web_lg

# Interactive chat in the terminal (NeMo Guardrails CLI, uses the models in .env).
chat:
	uv run nemoguardrails chat --config config

# Our FastAPI app: POST /chat with session_id, customer_id and message.
serve:
	uv run uvicorn app.api:app --port 8000

# The stock NeMo Guardrails server (OpenAI-style API) on the same config.
serve-nemo:
	uv run nemoguardrails server --config config --port 8001

# Mocked tests: no network, no key. Prints the red-team summary table.
test:
	uv run pytest -q

# The red-team cases against the real models in .env. Costs real API usage.
test-live:
	uv run pytest -q -m live tests/test_red_team.py

lint:
	uv run ruff check . && uv run ruff format --check .

format:
	uv run ruff format . && uv run ruff check --fix .

demo:
	uv run python scripts/demo.py

# NeMo Guardrails eval CLI on the single-turn red-team cases (live; costs API usage).
eval:
	uv run python scripts/build_eval.py
	uv run python scripts/eval.py run -e tests/eval/config -g config -o reports/eval
	uv run python scripts/eval.py check-compliance --llm-judge $$(uv run python -c "from app.settings import get_settings; print(get_settings().check_model)") -e tests/eval/config -o reports/eval
