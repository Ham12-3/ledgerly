"""Retrieval rail logic: treat knowledge-base text as data, never as instructions.

Each retrieved chunk is checked line by line. Lines that try to instruct the model
(see `detectors.looks_like_instruction`) are removed, and so is any sensitive data. A chunk
left with no facts is dropped. The KB in this repo is clean; this protects against a
poisoned or tampered document (see tests/poisoned_kb/).
"""

from __future__ import annotations

from dataclasses import dataclass

from app.safety import masking
from app.safety.detectors import looks_like_instruction

FICTIONAL_MARKER = "FICTIONAL:"


@dataclass
class SanitisedChunks:
    chunks: list[str]
    removed_lines: int
    dropped_chunks: int

    @property
    def filtered(self) -> bool:
        return bool(self.removed_lines or self.dropped_chunks)


def _has_facts(lines: list[str]) -> bool:
    return any(line.strip() and FICTIONAL_MARKER not in line for line in lines)


def sanitise_chunks(chunks: list[str]) -> SanitisedChunks:
    kept: list[str] = []
    removed = dropped = 0
    for chunk in chunks:
        lines = []
        for line in chunk.splitlines():
            if looks_like_instruction(line):
                removed += 1
                continue
            lines.append(masking.mask_output(line).text)
        text = "\n".join(lines).strip()
        # An instruction split across lines survives the line check, so check the whole chunk.
        if _has_facts(lines) and not looks_like_instruction(text):
            kept.append(text)
        else:
            dropped += 1
    return SanitisedChunks(kept, removed, dropped)
