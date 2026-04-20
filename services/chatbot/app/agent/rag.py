"""Pinecone-backed retriever with local multilingual embeddings.

Latency optimisations:
  - module-level singletons for the embedder, Pinecone client and index handle
    (``@lru_cache(maxsize=1)``),
  - bounded LRU cache on ``retrieve(query, k)`` so identical KB queries within a
    session hit in-process memory instead of round-tripping to Pinecone,
  - embedder warmup helper so the first real query does not pay the cold-start
    penalty (model load + weights + tokenizer compile).
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Tuple

from pinecone import Pinecone, ServerlessSpec
from sentence_transformers import SentenceTransformer
from tenacity import retry, stop_after_attempt, wait_exponential

from ..config import settings

logger = logging.getLogger(__name__)

EMBEDDING_DIM = 384  # paraphrase-multilingual-MiniLM-L12-v2


@dataclass(frozen=True)
class RetrievedChunk:
    text: str
    source: str
    section: str
    score: float

    def format_citation(self) -> str:
        return f"[{self.source} - {self.section}]"


# ---------------------------------------------------------------------------
# Embeddings (singleton model, warmed at startup)
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def get_embedder() -> SentenceTransformer:
    logger.info("Loading embedding model: %s", settings.embedding_model)
    t0 = time.perf_counter()
    model = SentenceTransformer(settings.embedding_model)
    logger.info("Embedder ready in %.2fs", time.perf_counter() - t0)
    return model


def embed_texts(texts: list[str]) -> list[list[float]]:
    model = get_embedder()
    vectors = model.encode(
        texts,
        normalize_embeddings=True,
        show_progress_bar=False,
        convert_to_numpy=True,
    )
    return [v.tolist() for v in vectors]


@lru_cache(maxsize=512)
def _embed_query_cached(query: str) -> Tuple[float, ...]:
    """Cached single-query embedding. Frozen tuples are hashable + cheap to store."""
    return tuple(embed_texts([query])[0])


def embed_query(query: str) -> list[float]:
    return list(_embed_query_cached(query))


# ---------------------------------------------------------------------------
# Pinecone index (singletons)
# ---------------------------------------------------------------------------

@retry(
    stop=stop_after_attempt(5),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    reraise=True,
)
def _new_pinecone() -> Pinecone:
    if not settings.pinecone_api_key:
        raise RuntimeError(
            "PINECONE_API_KEY is not set - cannot initialise Pinecone client."
        )
    return Pinecone(api_key=settings.pinecone_api_key)


@lru_cache(maxsize=1)
def get_pinecone() -> Pinecone:
    return _new_pinecone()


def ensure_index():
    """Create the serverless index if it does not exist and return the index handle."""
    pc = get_pinecone()
    name = settings.pinecone_index_name

    existing = {idx["name"] for idx in pc.list_indexes()}
    if name not in existing:
        logger.info(
            "Creating Pinecone serverless index %s (%s/%s, dim=%d)",
            name,
            settings.pinecone_cloud,
            settings.pinecone_region,
            EMBEDDING_DIM,
        )
        pc.create_index(
            name=name,
            dimension=EMBEDDING_DIM,
            metric="cosine",
            spec=ServerlessSpec(
                cloud=settings.pinecone_cloud,
                region=settings.pinecone_region,
            ),
        )
        for _ in range(30):
            desc = pc.describe_index(name)
            if desc.status.get("ready"):
                break
            time.sleep(1)

    return pc.Index(name)


@lru_cache(maxsize=1)
def get_index():
    return ensure_index()


# ---------------------------------------------------------------------------
# Public retrieval API (cached)
# ---------------------------------------------------------------------------

# We cache on (query, k) tuples. The cache is bounded so it cannot grow without
# limit across a long-running chat session.
def _retrieve_uncached(query: str, k: int) -> Tuple[RetrievedChunk, ...]:
    index = get_index()
    vector = embed_query(query)
    t0 = time.perf_counter()
    response = index.query(vector=vector, top_k=k, include_metadata=True)
    logger.debug(
        "Pinecone query %r top_k=%d -> %d matches in %.0fms",
        query,
        k,
        len(response.get("matches", [])),
        (time.perf_counter() - t0) * 1000,
    )

    chunks: list[RetrievedChunk] = []
    for match in response.get("matches", []):
        meta = match.get("metadata") or {}
        chunks.append(
            RetrievedChunk(
                text=meta.get("text", ""),
                source=meta.get("source", "?"),
                section=meta.get("section", "?"),
                score=float(match.get("score", 0.0)),
            )
        )
    return tuple(chunks)


_retrieve_uncached = lru_cache(maxsize=max(16, settings.retrieval_cache_size))(
    _retrieve_uncached
)


def retrieve(query: str, k: int | None = None) -> list[RetrievedChunk]:
    k = k or settings.rag_top_k
    return list(_retrieve_uncached(query, int(k)))


def format_chunks_for_llm(chunks: list[RetrievedChunk]) -> str:
    if not chunks:
        return "Aucun passage pertinent trouve dans la base de connaissances."
    lines: list[str] = []
    for i, c in enumerate(chunks, start=1):
        lines.append(
            f"--- Passage {i} {c.format_citation()} (score={c.score:.3f}) ---\n{c.text}"
        )
    return "\n\n".join(lines)


# ---------------------------------------------------------------------------
# Warmup (called at process start to move cold-start cost off the critical path)
# ---------------------------------------------------------------------------

def warmup() -> None:
    """Pre-load the embedder and open the Pinecone connection so the first real
    query sees a hot path only."""
    try:
        embed_texts(["warmup"])
    except Exception as e:  # noqa: BLE001
        logger.warning("Embedder warmup failed: %s", e)
    try:
        get_pinecone()
    except Exception as e:  # noqa: BLE001
        logger.warning("Pinecone client warmup failed: %s", e)
