"""Citation formatting and extraction.

The Synthesis Agent is instructed to inline-cite as `[chunk_id]`. This
module extracts those markers, maps them back to source documents, and
detects citation spoofing: a citation referencing a chunk_id that was never
part of the authorized retrieved set for this query (see
docs/THREAT_MODEL.md, "citation spoofing").
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from enterprise_rag.tools.models import SearchHit

_CITATION_RE = re.compile(r"\[([\w:\-\.]+::chunk-\d+::[0-9a-f]{8})\]")


@dataclass(frozen=True)
class Citation:
    chunk_id: str
    doc_id: str
    title: str
    source_path: str


@dataclass(frozen=True)
class CitationCheckResult:
    citations: tuple[Citation, ...]
    spoofed_chunk_ids: tuple[str, ...]

    @property
    def has_spoofed_citations(self) -> bool:
        return len(self.spoofed_chunk_ids) > 0


def extract_cited_chunk_ids(answer_text: str) -> list[str]:
    return _CITATION_RE.findall(answer_text)


def build_citations(answer_text: str, authorized_hits: list[SearchHit]) -> CitationCheckResult:
    hits_by_id = {h.chunk.chunk_id: h.chunk for h in authorized_hits}
    cited_ids = extract_cited_chunk_ids(answer_text)

    citations: list[Citation] = []
    spoofed: list[str] = []
    seen: set[str] = set()
    for chunk_id in cited_ids:
        if chunk_id in seen:
            continue
        seen.add(chunk_id)
        chunk = hits_by_id.get(chunk_id)
        if chunk is None:
            spoofed.append(chunk_id)
            continue
        citations.append(
            Citation(
                chunk_id=chunk.chunk_id,
                doc_id=chunk.metadata.doc_id,
                title=chunk.metadata.title,
                source_path=chunk.metadata.source_path,
            )
        )
    return CitationCheckResult(citations=tuple(citations), spoofed_chunk_ids=tuple(spoofed))


def format_citations_markdown(citations: tuple[Citation, ...]) -> str:
    if not citations:
        return "No sources cited."
    lines = [f"- {c.title} ({c.source_path}) [{c.chunk_id}]" for c in citations]
    return "\n".join(lines)
