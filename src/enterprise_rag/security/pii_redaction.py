"""PII redaction applied on both ingested content and generated answers.

Ingestion-time redaction reduces the blast radius of an ACL bug or a
downstream export by never storing raw PII in the index. Answer-time
redaction is a second, independent pass over synthesized text, since an
LLM can reconstruct PII-shaped text (e.g. a plausible-looking SSN) even
when none was present in the retrieved chunks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_PATTERNS: dict[str, re.Pattern[str]] = {
    "SSN": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "EMAIL": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "PHONE": re.compile(r"\b(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}\b"),
    "CREDIT_CARD": re.compile(r"\b(?:\d[ -]*?){13,16}\b"),
}


@dataclass(frozen=True)
class RedactionResult:
    text: str
    redacted_types: tuple[str, ...]

    @property
    def had_redactions(self) -> bool:
        return len(self.redacted_types) > 0


def redact(text: str) -> RedactionResult:
    redacted_types: list[str] = []
    out = text
    for label, pattern in _PATTERNS.items():
        if pattern.search(out):
            redacted_types.append(label)
            out = pattern.sub(f"[REDACTED-{label}]", out)
    return RedactionResult(text=out, redacted_types=tuple(redacted_types))
