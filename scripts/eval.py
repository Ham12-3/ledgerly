"""Run the NeMo Guardrails eval CLI with Ledgerly's model provider registered.

    uv run python scripts/eval.py run -e tests/eval/config -g config -o reports/eval
    uv run python scripts/eval.py check-compliance --llm-judge <model> -e tests/eval/config -o reports/eval

Same arguments as `nemoguardrails eval ...`. The wrapper is needed because the judge model is
created outside the guardrails config, so config/config.py never registers our Anthropic
provider (which drops the sampling parameters current Claude models reject).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from app import rails  # noqa: E402,F401  (silences the LLMRails deprecation warning)
from app.settings import get_settings  # noqa: E402


def main() -> None:
    if get_settings().provider == "anthropic":
        from nemoguardrails.llm.frameworks import set_default_framework

        from app.llm_provider import register_providers

        set_default_framework("langchain")
        register_providers()
    from nemoguardrails.eval.cli import app

    app(prog_name="eval")


if __name__ == "__main__":
    main()
