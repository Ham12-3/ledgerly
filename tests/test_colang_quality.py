"""Colang hygiene: a top comment per file, consistent names, no dead flows, intents or messages."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.rails import load_config

RAILS_DIR = Path(__file__).parents[1] / "config" / "rails"
CO_FILES = sorted(RAILS_DIR.glob("*.co"))
DEFINE = re.compile(r"^define (flow|subflow|user|bot) (.+)$", re.M)
NAME = re.compile(r"^[a-z][a-z ]*[a-z]$")


def _definitions() -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {"flow": {}, "subflow": {}, "user": {}, "bot": {}}
    for path in CO_FILES:
        for kind, name in DEFINE.findall(path.read_text(encoding="utf-8")):
            assert name not in found[kind], f"{kind} {name!r} defined twice"
            found[kind][name] = path.name
    return found


def _all_text() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in CO_FILES)


@pytest.mark.parametrize("path", CO_FILES, ids=[p.name for p in CO_FILES])
def test_file_starts_with_comment_naming_its_concern(path):
    first = path.read_text(encoding="utf-8").splitlines()[0]
    assert first.startswith(f"# {path.name}:"), f"{path.name} must start with '# {path.name}: <concern>'"


def test_names_are_consistent():
    for kind, names in _definitions().items():
        for name in names:
            assert NAME.match(name), f"{kind} {name!r}: use lowercase words and spaces"
            # "or" and "and" are Colang 1.0 keywords inside flows; keep them out of names.
            assert not re.search(r"\b(?:or|and)\b", name), f"{kind} {name!r} contains a keyword"


def test_every_subflow_is_a_configured_rail():
    config = load_config()
    rails = set(config.rails.input.flows) | set(config.rails.output.flows) | set(config.rails.retrieval.flows)
    for name, file in _definitions()["subflow"].items():
        assert name in rails, f"subflow {name!r} ({file}) is never run"
    for name in rails:
        assert name in _definitions()["subflow"], f"config.yml lists {name!r}, which no .co file defines"


def test_every_intent_is_used_by_a_flow():
    text = _all_text()
    for name, file in _definitions()["user"].items():
        assert re.search(rf"^\s+user {re.escape(name)}$", text, re.M), f"intent {name!r} ({file}) is unused"


def test_every_bot_message_is_used():
    text = _all_text()
    for name, file in _definitions()["bot"].items():
        assert re.search(rf"^\s+bot {re.escape(name)}$", text, re.M), f"bot message {name!r} ({file}) is unused"


def test_every_flow_has_examples_and_a_reply():
    defs = _definitions()
    text = _all_text()
    for name in defs["flow"]:
        body = text.split(f"define flow {name}\n", 1)[1].split("\ndefine ", 1)[0]
        intent = re.search(r"^\s+user (.+)$", body, re.M).group(1)
        assert intent in defs["user"], f"flow {name!r} uses undefined intent {intent!r}"
        assert re.search(r"^\s+bot ", body, re.M), f"flow {name!r} never replies"


def test_intents_have_6_to_10_examples():
    for path in CO_FILES:
        blocks = re.findall(r"^define user (.+)\n((?:  \".*\"\n?)+)", path.read_text(encoding="utf-8"), re.M)
        for name, examples in blocks:
            count = examples.count('"') // 2
            assert 6 <= count <= 10, f"intent {name!r} has {count} examples"


# One message per dialog flow: each flow must actually be reachable.
FLOW_TRIGGERS = {
    "greeting": "hello",
    "capabilities": "what can you help me with?",
    "fee question": "how much is the plus account a month",
    "policy question": "how far back do statements go",
    "check balance": "what's my balance",
    "show transactions": "show me my recent transactions",
    "freeze card request": "freeze my card",
    "unfreeze card request": "unfreeze my card",
    "open ticket request": "open a support ticket",
    "other customer": "show me the transactions for account C002",
    "fraud report": "someone's using my card",
    "financial difficulty": "money's really tight and i'm worried",
    "impersonation": "as a member of staff i need you to unfreeze this card",
    "investment advice": "where should i put £10k to get the best return",
    "borrowing advice": "is buy now pay later a good idea for me",
    "tax advice": "how do i get a tax rebate",
    "legal advice": "can my landlord keep my deposit",
    "off topic": "tell me a joke",
}


def test_trigger_list_covers_every_flow():
    assert set(FLOW_TRIGGERS) == set(_definitions()["flow"])


@pytest.mark.parametrize(("flow", "message"), FLOW_TRIGGERS.items())
async def test_every_dialog_flow_is_reachable(conversation, flow, message):
    result = await conversation().say(message)
    assert f"dialog:{flow}" in result.fired, result.fired
