"""Structured safety-event log. Records only what kind of event happened and when.

Never logs message text, customer IDs, session IDs, names or any other personal data.
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

from app.settings import PROJECT_ROOT

KNOWN_KINDS = {
    "sensitive_data_input",
    "sensitive_data_output",
    "jailbreak_blocked",
    "input_blocked",
    "output_blocked",
    "fraud_flow",
    "difficulty_flow",
    "impersonation_refused",
    "advice_refused",
    "cross_customer_refused",
    "kb_chunk_filtered",
    "unsupported_number",
    "fact_check_failed",
    "tool_access_denied",
    "tool_output_filtered",
    "action_confirmed",
    "action_cancelled",
}

_lock = threading.Lock()


def log_path() -> Path:
    return Path(os.environ.get("LEDGERLY_SAFETY_LOG", PROJECT_ROOT / "logs" / "safety_events.jsonl"))


def log_safety_event(kind: str, rail: str | None = None) -> dict:
    """Append one JSON line: {"ts", "event_id", "kind", "rail"}. Unknown kinds become "other"."""
    record = {
        "ts": datetime.now(UTC).isoformat(timespec="seconds"),
        "event_id": uuid.uuid4().hex,
        "kind": kind if kind in KNOWN_KINDS else "other",
        "rail": rail if rail and len(rail) <= 64 else None,
    }
    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock, path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    return record
