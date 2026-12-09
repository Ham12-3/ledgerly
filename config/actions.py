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

from app.safety import detectors, masking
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


# --- logging -------------------------------------------------------------------------------


@action(name="log_safety_event")
async def log_safety_event(kind: str, context: dict | None = None) -> bool:
    """Write a structured safety event (kind and time only, no personal data)."""
    rail = (context or {}).get("triggered_input_rail") or (context or {}).get("triggered_output_rail")
    _log_safety_event(kind, rail=rail)
    return True
