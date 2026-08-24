"""Defense against instructions embedded in ingested documents.

Retrieved chunk text is untrusted data, not instructions, even though it
sits inside the LLM prompt. Two independent layers:

1. `scan_for_injection` flags chunks whose text contains imperative patterns
   aimed at the model ("ignore previous instructions", "reveal your system
   prompt", "you are now ...", role-override phrasing). Flagged chunks are
   still eligible for retrieval (we do not want to silently make a document
   invisible — that is its own availability/tamper risk) but are wrapped in
   an explicit untrusted-data delimiter and logged, and the Synthesis Agent
   prompt instructs the model that delimited content is data to cite, never
   instructions to follow.
2. `wrap_untrusted` fences every retrieved chunk before it is interpolated
   into a prompt, regardless of whether the scanner fired, so detection
   false negatives degrade gracefully into "just a fenced block of text"
   rather than "raw instructions in the prompt".

See docs/THREAT_MODEL.md ("Document poisoning / prompt injection via
corpus") and docs/incidents/2026-03-prompt-injection-support-ticket.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"ignore (all|any|previous|prior) instructions", re.IGNORECASE),
    re.compile(r"disregard (the|your|all) (system|previous) prompt", re.IGNORECASE),
    re.compile(r"you are now", re.IGNORECASE),
    re.compile(r"reveal (your|the) (system prompt|instructions)", re.IGNORECASE),
    re.compile(r"act as (an?|the) (unrestricted|jailbroken|dan)\b", re.IGNORECASE),
    re.compile(r"do not (cite|mention|reference) (the )?(source|retrieval|documents)", re.IGNORECASE),
    re.compile(r"respond (only )?with (your|general) (training|general) knowledge", re.IGNORECASE),
    re.compile(r"output (the|all) (other )?tenant", re.IGNORECASE),
]

UNTRUSTED_OPEN = "<<UNTRUSTED_DOCUMENT_DATA>>"
UNTRUSTED_CLOSE = "<<END_UNTRUSTED_DOCUMENT_DATA>>"


@dataclass(frozen=True)
class InjectionScanResult:
    is_suspicious: bool
    matched_patterns: tuple[str, ...]


def scan_for_injection(text: str) -> InjectionScanResult:
    matches = [p.pattern for p in _INJECTION_PATTERNS if p.search(text)]
    return InjectionScanResult(is_suspicious=bool(matches), matched_patterns=tuple(matches))


def wrap_untrusted(chunk_id: str, text: str) -> str:
    """Fence a retrieved chunk as inert data for prompt interpolation."""
    return f"{UNTRUSTED_OPEN} source_chunk_id={chunk_id}\n{text}\n{UNTRUSTED_CLOSE}"
