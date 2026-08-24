"""Minimal BM25 scorer used by the fake OpenSearch client.

Computed strictly over the caller-visible candidate set that is passed in
(the ACL-filtered set), never over the full corpus, so term/document
frequency statistics themselves cannot leak information about documents the
caller is not authorized to see.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

_TOKEN_RE = re.compile(r"[a-z0-9]+")

# A minimal stopword list. Without this, high-frequency function words
# ("the", "is", "what", "how") contribute nonzero BM25 score to every
# document for every query, which compresses the score gap between truly
# relevant and irrelevant documents and undermines confidence-based
# out-of-scope detection (see docs/adr and evaluation/golden_scenarios.yaml
# escalation-01/acl-01, which specifically probe this).
_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "can", "did", "do", "does",
        "for", "from", "has", "have", "he", "her", "his", "how", "i", "in", "into",
        "is", "it", "its", "may", "of", "on", "or", "our", "she", "so", "that", "the",
        "their", "there", "they", "this", "to", "up", "us", "was", "we", "were",
        "what", "when", "where", "which", "who", "will", "with", "you", "your",
    }
)


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS and len(t) > 1]


@dataclass
class Bm25Index:
    k1: float = 1.5
    b: float = 0.75

    def __post_init__(self) -> None:
        self._doc_tokens: dict[str, list[str]] = {}
        self._doc_freqs: dict[str, dict[str, int]] = {}
        self._df: dict[str, int] = {}
        self._avgdl: float = 0.0

    def index(self, doc_id_to_text: dict[str, str]) -> None:
        self._doc_tokens = {doc_id: tokenize(text) for doc_id, text in doc_id_to_text.items()}
        self._df = {}
        self._doc_freqs = {}
        total_len = 0
        for doc_id, tokens in self._doc_tokens.items():
            freqs: dict[str, int] = {}
            for tok in tokens:
                freqs[tok] = freqs.get(tok, 0) + 1
            self._doc_freqs[doc_id] = freqs
            total_len += len(tokens)
            for tok in freqs:
                self._df[tok] = self._df.get(tok, 0) + 1
        n_docs = max(len(self._doc_tokens), 1)
        self._avgdl = (total_len / n_docs) if n_docs else 0.0

    def score(self, query: str, doc_id: str) -> float:
        if doc_id not in self._doc_tokens:
            return 0.0
        n_docs = len(self._doc_tokens)
        doc_len = len(self._doc_tokens[doc_id])
        freqs = self._doc_freqs[doc_id]
        score = 0.0
        for term in tokenize(query):
            df = self._df.get(term, 0)
            if df == 0:
                continue
            idf = math.log((n_docs - df + 0.5) / (df + 0.5) + 1)
            f = freqs.get(term, 0)
            if f == 0:
                continue
            denom = f + self.k1 * (1 - self.b + self.b * doc_len / (self._avgdl or 1.0))
            score += idf * (f * (self.k1 + 1)) / denom
        return score
