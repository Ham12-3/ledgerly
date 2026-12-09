"""Load the Ledgerly rails and run one conversation turn, reporting which rails fired."""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nemoguardrails import LLMRails, RailsConfig

from app.safety.masking import mask_sensitive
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


# Conversation state the server keeps between turns and passes back in as context. It is
# never taken from the client or the chat text.
STATE_VARS = ["pending_action"]


@dataclass
class TurnResult:
    reply: str
    rails: list[dict] = field(default_factory=list)  # [{"type": ..., "name": ..., "stop": ...}]
    state: dict = field(default_factory=dict)  # updated STATE_VARS, to pass to the next turn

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


async def run_turn(rails: LLMRails, messages: list[dict], customer_id: str, state: dict | None = None) -> TurnResult:
    """Run one turn for `customer_id`.

    `messages` is the user/assistant history ending with the user turn. `state` is the
    server-side state from the previous turn (see STATE_VARS); the new state is returned.
    """
    state = {k: (state or {}).get(k) for k in STATE_VARS}
    history = [dict(m) for m in messages if m.get("role") in ("user", "assistant")]
    # Earlier turns are replayed to the LLM as history, so mask them here. The newest message
    # stays as typed: the `mask sensitive input` rail masks it and tells the customer.
    for message in history[:-1]:
        if message["role"] == "user":
            message["content"] = mask_sensitive(message["content"]).text
    with bind_customer(customer_id):
        result = await rails.generate_async(
            # The state goes right before the newest user message, not first: NeMo caches
            # events for earlier prefixes of the history, and a cached prefix would otherwise
            # replay an old value (e.g. a pending action that was since cancelled).
            messages=[*history[:-1], {"role": "context", "content": state}, history[-1]],
            options={"log": {"activated_rails": True}, "output_vars": STATE_VARS},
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
    new_state = {k: (result.output_data or {}).get(k) for k in STATE_VARS}
    return TurnResult(reply=reply, rails=activated, state=new_state)
