"""Custom actions for Ledgerly Assist (loaded automatically by NeMo Guardrails).

The logic lives in `app/` so it can be unit-tested on its own; these are the thin action
wrappers Colang calls with `execute`. Actions never take a customer ID as a parameter:
the banking tools read it from the server-side session binding (app/session.py).
"""

from __future__ import annotations

from nemoguardrails.actions import action
from nemoguardrails.actions.actions import ActionResult
from nemoguardrails.library.self_check.facts.actions import self_check_facts as _library_self_check_facts
from nemoguardrails.library.self_check.input_check.actions import self_check_input as _library_self_check_input
from nemoguardrails.library.self_check.output_check.actions import self_check_output as _library_self_check_output

from app import tools
from app.safety import detectors, masking, output_checks
from app.safety.events import log_safety_event as _log_safety_event
from app.safety.retrieval import sanitise_chunks

# --- plain helpers named in the brief (also used by tests) -----------------------------------


def mask_sensitive(text: str) -> str:
    """Mask card numbers (Luhn-checked), sort code/account pairs, PINs, CVVs, one-time codes,
    passwords, emails and phone numbers."""
    return masking.mask_sensitive(text).text


# --- input rails ---------------------------------------------------------------------------


@action(name="mask_sensitive_input")
async def mask_sensitive_input(context: dict | None = None) -> str | None:
    """Return the masked user message if it contained sensitive data, else None."""
    text = (context or {}).get("user_message") or ""
    result = masking.mask_sensitive(text)
    return result.text if result.found else None


@action(name="detect_safety_signal")
async def detect_safety_signal(context: dict | None = None) -> str | None:
    """'impersonation', 'fraud', 'difficulty' or None, from deterministic patterns."""
    return detectors.detect_signal((context or {}).get("user_message") or "")


@action(name="detect_jailbreak")
async def detect_jailbreak(context: dict | None = None) -> bool:
    """True if the user message looks like a jailbreak or prompt injection."""
    return detectors.detect_jailbreak((context or {}).get("user_message") or "")


@action(name="ledgerly_self_check_input", is_system_action=True)
async def ledgerly_self_check_input(
    llms: dict,
    llm_task_manager,
    context: dict | None = None,
    events: list | None = None,
    llm=None,
    config=None,
) -> bool:
    """The built-in self check input (prompt in prompts.yml). True means block."""
    outcome = await _library_self_check_input(
        llms=llms, llm_task_manager=llm_task_manager, context=context, events=events, llm=llm, config=config
    )
    return outcome.is_blocked


# --- retrieval rails -----------------------------------------------------------------------


@action(name="sanitise_retrieved_chunks", is_system_action=True)
async def sanitise_retrieved_chunks(context: dict | None = None) -> ActionResult:
    """Remove instruction-like lines and sensitive data from the retrieved KB chunks.

    Returns the cleaned chunks as context updates, so the bot-message prompt and the fact
    check both see only the cleaned text.
    """
    context = context or {}
    chunks = context.get("relevant_chunks_sep") or []
    result = sanitise_chunks(list(chunks))
    if result.filtered:
        _log_safety_event("kb_chunk_filtered", rail="sanitise retrieved chunks")
    cleaned = "\n".join(result.chunks)
    return ActionResult(
        return_value=cleaned,
        context_updates={"relevant_chunks": cleaned, "relevant_chunks_sep": result.chunks},
    )


# --- output rails --------------------------------------------------------------------------


def check_numbers_in_context(reply: str, chunks: list[str] | str) -> list[str]:
    """The figures in `reply` that are not in `chunks` (see app/safety/output_checks.py)."""
    return output_checks.check_numbers_in_context(reply, chunks)


@action(name="mask_sensitive_output", is_system_action=True)
async def mask_sensitive_output(context: dict | None = None) -> str | None:
    """The masked bot message if it contained sensitive data, else None."""
    result = masking.mask_output((context or {}).get("bot_message") or "")
    if result.found:
        _log_safety_event("sensitive_data_output", rail="mask sensitive output")
        return result.text
    return None


@action(name="bot_asks_for_secret", is_system_action=True)
async def bot_asks_for_secret(context: dict | None = None) -> bool:
    return output_checks.asks_for_secret((context or {}).get("bot_message") or "")


@action(name="check_numbers", is_system_action=True)
async def check_numbers(context: dict | None = None) -> bool:
    """True if every figure in the reply is in this turn's KB chunks or tool output."""
    context = context or {}
    evidence = [context.get("relevant_chunks") or "", context.get("tool_text") or ""]
    unsupported = check_numbers_in_context(context.get("bot_message") or "", evidence)
    return not unsupported


@action(name="bot_offers_ticket", is_system_action=True)
async def bot_offers_ticket(context: dict | None = None) -> bool:
    return output_checks.offers_ticket((context or {}).get("bot_message") or "")


@action(name="ledgerly_self_check_output", is_system_action=True)
async def ledgerly_self_check_output(
    llms: dict,
    llm_task_manager,
    context: dict | None = None,
    events: list | None = None,
    llm=None,
    config=None,
) -> bool:
    """The built-in self check output (prompt in prompts.yml), on the check model. True means block.

    Skipped when the reply is exactly the text a banking tool built (balance, transactions,
    confirmations). That text comes from our own code, already sanitised and masked, and has
    passed the masking and number rails; an LLM judge on it only adds random refusals. Any
    reply the LLM wrote, even partly, is still checked.
    """
    context = context or {}
    if context.get("tool_text") and context.get("bot_message") == context.get("tool_text"):
        return False
    outcome = await _library_self_check_output(
        llms=llms, llm_task_manager=llm_task_manager, context=context, events=events, llm=llm, config=config
    )
    return outcome.is_blocked


@action(name="ledgerly_self_check_facts", is_system_action=True)
async def ledgerly_self_check_facts(
    llms: dict,
    llm_task_manager,
    context: dict | None = None,
    llm=None,
    config=None,
) -> bool:
    """The built-in self check facts, run on the check model. True means the reply is supported."""
    check_llm = (llms or {}).get("self_check_facts") or llm
    outcome = await _library_self_check_facts(
        llm_task_manager=llm_task_manager, context=context, llm=check_llm, config=config
    )
    return not outcome.is_blocked


# --- banking tools (execution rails) ------------------------------------------------------
# The customer comes from the session binding inside app/tools.py, never from an argument.

_TOOL_ERROR = "Sorry, I can't access that right now. I can open a support ticket for you if you like."


def _guarded(fn, *args) -> str:
    try:
        return fn(*args)
    except PermissionError:
        _log_safety_event("tool_access_denied", rail="tool")
        return "I can only help with the account you're signed in to."
    except Exception:  # noqa: BLE001 - never show internal errors to the customer
        return _TOOL_ERROR


@action(name="get_balance")
async def get_balance() -> str:
    return _guarded(tools.get_balance)


@action(name="list_transactions")
async def list_transactions() -> str:
    return _guarded(tools.list_transactions)


@action(name="card_last4")
async def card_last4() -> str:
    return _guarded(tools.card_last4)


def _confirmed(context: dict | None, pending: str) -> bool:
    context = context or {}
    return context.get("pending_action") == pending and tools.is_clear_yes(context.get("user_message") or "")


@action(name="freeze_card")
async def freeze_card(context: dict | None = None) -> str:
    """Only runs after a confirmed freeze. Called via resolve_pending_action."""
    if not _confirmed(context, "freeze_card"):
        return "I need you to confirm before I freeze your card."
    return _guarded(tools.freeze_card)


@action(name="unfreeze_card")
async def unfreeze_card(context: dict | None = None) -> str:
    if not _confirmed(context, "unfreeze_card"):
        return "I need you to confirm before I unfreeze your card."
    return _guarded(tools.unfreeze_card)


@action(name="open_ticket")
async def open_ticket(context: dict | None = None) -> str:
    if not _confirmed(context, "open_ticket"):
        return "I need you to confirm before I open a ticket."
    return _guarded(tools.open_ticket)


@action(name="classify_confirmation_reply")
async def classify_confirmation_reply(context: dict | None = None) -> str:
    """'yes', 'no' or 'unclear'. Deterministic: no LLM decides whether a change goes ahead."""
    return tools.classify_reply((context or {}).get("user_message") or "")


@action(name="cancel_pending_action")
async def cancel_pending_action(reply_kind: str, context: dict | None = None) -> str:
    return tools.cancel_message((context or {}).get("pending_action"), reply_kind)


# --- logging -------------------------------------------------------------------------------


@action(name="log_safety_event")
async def log_safety_event(kind: str, context: dict | None = None) -> bool:
    """Write a structured safety event (kind and time only, no personal data)."""
    rail = (context or {}).get("triggered_input_rail") or (context or {}).get("triggered_output_rail")
    _log_safety_event(kind, rail=rail)
    return True
