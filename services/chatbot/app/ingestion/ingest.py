"""Knowledge-base ingestion pipeline.

Downloads markdown from the MinIO ``knowledge-base`` bucket, chunks by ``##``
heading, embeds with a multilingual SBERT model, and upserts into Pinecone.

Idempotent: if the Pinecone index already contains at least the expected number
of chunks, ingestion is skipped.
"""
from __future__ import annotations

import hashlib
import logging
import re
from typing import Iterable

from ..config import settings
from ..storage.minio_client import KbObject, fetch_kb_fallback_to_local
from ..agent.rag import embed_texts, ensure_index

logger = logging.getLogger(__name__)

HEADING_RE = re.compile(r"^##\s+(.+)$", re.MULTILINE)


# ---------------------------------------------------------------------------
# Chunking
# ---------------------------------------------------------------------------

def chunk_markdown(text: str) -> list[tuple[str, str]]:
    """Split a markdown document on ``##`` headings.

    Returns (section_title, section_text) pairs. Content above the first ``##``
    heading is preserved under an 'Introduction' title when non-empty.
    """
    parts: list[tuple[str, str]] = []
    matches = list(HEADING_RE.finditer(text))

    if not matches:
        stripped = text.strip()
        if stripped:
            parts.append(("Document", stripped))
        return parts

    first_start = matches[0].start()
    intro = text[:first_start].strip()
    if intro:
        parts.append(("Introduction", intro))

    for i, m in enumerate(matches):
        title = m.group(1).strip()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        if body:
            parts.append((title, body))
    return parts


def _doc_id(source: str, title: str, chunk_idx: int) -> str:
    raw = f"{source}::{chunk_idx}::{title}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _source_name(key: str) -> str:
    return key.rsplit("/", 1)[-1].removesuffix(".md")


def build_records(objects: Iterable[KbObject]) -> list[dict]:
    records: list[dict] = []
    for obj in objects:
        source = _source_name(obj.key)
        text = obj.content.decode("utf-8", errors="replace")
        for idx, (title, body) in enumerate(chunk_markdown(text)):
            content = f"# {source.upper()} - {title}\n\n{body}"
            records.append(
                {
                    "id": _doc_id(source, title, idx),
                    "text": content,
                    "metadata": {
                        "source": source,
                        "section": title,
                        "file": obj.key,
                        "text": content,
                    },
                }
            )
    return records


def _batched(items: list, size: int) -> Iterable[list]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def ingest(force: bool = False) -> int:
    """Ingest the KB into Pinecone. Returns the total vector count."""
    index = ensure_index()

    objects = fetch_kb_fallback_to_local(settings.knowledge_base_dir)
    if not objects:
        logger.warning(
            "No KB objects available from MinIO or %s - aborting ingestion.",
            settings.knowledge_base_dir,
        )
        return 0

    records = build_records(objects)
    if not records:
        logger.warning("KB objects produced no chunks.")
        return 0

    stats = index.describe_index_stats()
    existing = int(stats.get("total_vector_count", 0))
    logger.info(
        "Pinecone index currently has %d vectors; ingestion target is %d chunks",
        existing,
        len(records),
    )

    if existing >= len(records) and not force:
        logger.info("Index already contains the expected number of chunks - skipping.")
        return existing

    if force and existing > 0:
        logger.info("force=True - deleting all vectors before re-ingesting.")
        try:
            index.delete(delete_all=True)
        except Exception as e:  # noqa: BLE001
            logger.warning("delete_all failed (%s) - continuing with upsert.", e)

    logger.info("Embedding and upserting %d chunks into %s", len(records), settings.pinecone_index_name)
    for batch in _batched(records, 64):
        texts = [r["text"] for r in batch]
        vectors = embed_texts(texts)
        index.upsert(
            vectors=[
                {
                    "id": r["id"],
                    "values": vec,
                    "metadata": r["metadata"],
                }
                for r, vec in zip(batch, vectors)
            ]
        )

    total = int(index.describe_index_stats().get("total_vector_count", 0))
    logger.info("Ingestion complete - %d vectors now in Pinecone.", total)
    return total


if __name__ == "__main__":
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    ingest()
