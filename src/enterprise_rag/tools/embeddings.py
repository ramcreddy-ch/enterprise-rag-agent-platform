"""Embedding client behind a Protocol, so retrieval/ingestion code never
depends on a concrete embedding provider."""

from __future__ import annotations

import hashlib
import math
from typing import Protocol

from enterprise_rag.config import Settings
from enterprise_rag.tools.bm25 import tokenize


class EmbeddingClient(Protocol):
    dim: int

    def embed(self, text: str) -> list[float]: ...

    def embed_batch(self, texts: list[str]) -> list[list[float]]: ...


class FakeEmbeddingClient:
    """Deterministic hashing embedding: no network, but keeps enough lexical
    signal for cosine similarity to meaningfully rank fixture documents in
    tests and local dev. Not for production semantic quality.
    """

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = tokenize(text)
        for tok in tokens:
            digest = hashlib.sha256(tok.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "big") % self.dim
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return [self.embed(t) for t in texts]


class VoyageEmbeddingClient:
    """Production embedding client (Voyage AI). Requires network access and
    a real API key; not exercised in unit tests or CI."""

    def __init__(self, api_key: str, model: str, dim: int = 1024) -> None:
        if not api_key or api_key.startswith("pa-changeme"):
            raise RuntimeError("VOYAGE_API_KEY is not configured")
        self.api_key = api_key
        self.model = model
        self.dim = dim

    def embed(self, text: str) -> list[float]:
        return self.embed_batch([text])[0]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        import httpx

        resp = httpx.post(
            "https://api.voyageai.com/v1/embeddings",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={"input": texts, "model": self.model},
            timeout=30.0,
        )
        resp.raise_for_status()
        data = resp.json()
        return [item["embedding"] for item in data["data"]]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm_a = math.sqrt(sum(x * x for x in a)) or 1.0
    norm_b = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (norm_a * norm_b)


def build_embedding_client(settings: Settings) -> EmbeddingClient:
    if settings.embedding_provider == "voyage":
        return VoyageEmbeddingClient(settings.voyage_api_key, settings.voyage_model)
    return FakeEmbeddingClient(dim=settings.embedding_dim)
