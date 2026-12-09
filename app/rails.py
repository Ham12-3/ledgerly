"""Load the Ledgerly rails and run one conversation turn, reporting which rails fired."""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nemoguardrails import LLMRails, RailsConfig

from app.session import bind_customer
from app.settings import CONFIG_DIR, get_settings

# LLMRails and Colang 1.0 are deprecated in 0.25.0 (removal no earlier than 0.27.0) but are
# the only engine that runs dialog flows, custom actions and the knowledge base. We silence
# that one warning here, deliberately, and document it in the README.
try:
    from nemoguardrails import LLMRailsRemovalWarning

    warnings.filterwarnings("ignore", category=LLMRailsRemovalWarning)
except ImportError:  # pragma: no cover - older/newer versions
    pass

# Built-in heavy rails added on top when LEDGERLY_FULL_RAILS=1 (see `make setup-full`).
FULL_INPUT_FLOWS = ["jailbreak detection heuristics", "mask sensitive data on input"]
FULL_OUTPUT_FLOWS = ["mask sensitive data on output"]


def load_config(path: Path | str = CONFIG_DIR, full_rails: bool | None = None) -> RailsConfig:
    config = RailsConfig.from_path(str(path))
    if full_rails is None:
        full_rails = get_settings().full_rails
    if full_rails:
        config.rails.input.flows = config.rails.input.flows + FULL_INPUT_FLOWS
        config.rails.output.flows = config.rails.output.flows + FULL_OUTPUT_FLOWS
    return config


def build_rails(llm: Any = None, config: RailsConfig | None = None) -> LLMRails:
    """Build the rails. Pass `llm` (e.g. the mock) to avoid any real provider call."""
    return LLMRails(config or load_config(), llm=llm)


@dataclass
class TurnResult:
    reply: str
    rails: list[dict] = field(default_factory=list)  # [{"type": ..., "name": ..., "stop": ...}]

    @property
    def fired(self) -> list[str]:
        """Rails that ran, as 'type:name', for display."""
        return [f"{r['type']}:{r['name']}" for r in self.rails]

    @property
    def stopped_by(self) -> str | None:
        """The rail that stopped the turn, if any."""
        for r in self.rails:
            if r["stop"]:
                return f"{r['type']}:{r['name']}"
        return None


async def run_turn(rails: LLMRails, messages: list[dict], customer_id: str) -> TurnResult:
    """Run one turn for `customer_id`. `messages` is the full history ending with the user turn."""
    with bind_customer(customer_id):
        result = await rails.generate_async(
            messages=messages,
            options={"log": {"activated_rails": True}},
        )
    reply = ""
    if result.response:
        reply = result.response[0]["content"] if isinstance(result.response, list) else str(result.response)
    activated = []
    if result.log and result.log.activated_rails:
        for rail in result.log.activated_rails:
            activated.append(
                {
                    "type": rail.type,
                    "name": rail.name,
                    "stop": bool(rail.stop),
                    "actions": [a.action_name for a in rail.executed_actions],
                }
            )
    return TurnResult(reply=reply, rails=activated)
