"""MinIO client helpers used by the chatbot (KB download)."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterable

from minio import Minio
from minio.error import S3Error
from tenacity import retry, stop_after_attempt, wait_exponential

from ..config import settings

logger = logging.getLogger(__name__)


@dataclass
class KbObject:
    key: str
    content: bytes


@retry(
    stop=stop_after_attempt(10),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    reraise=True,
)
def _connect() -> Minio:
    logger.info("Connecting to MinIO at %s (secure=%s)", settings.minio_endpoint, settings.minio_secure)
    client = Minio(
        settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=settings.minio_secure,
    )
    # Trigger a list to validate the connection at first use.
    list(client.list_buckets())
    return client


@lru_cache(maxsize=1)
def get_minio_client() -> Minio:
    return _connect()


def ensure_bucket(bucket: str) -> None:
    client = get_minio_client()
    if not client.bucket_exists(bucket):
        logger.info("Creating missing bucket: %s", bucket)
        client.make_bucket(bucket)


def list_kb_objects(bucket: str | None = None, suffix: str = ".md") -> list[str]:
    bucket = bucket or settings.minio_kb_bucket
    client = get_minio_client()
    try:
        return sorted(
            obj.object_name
            for obj in client.list_objects(bucket, recursive=True)
            if obj.object_name and obj.object_name.endswith(suffix)
        )
    except S3Error as e:
        logger.error("S3 error listing bucket %s: %s", bucket, e)
        return []


def fetch_kb_objects(bucket: str | None = None) -> Iterable[KbObject]:
    bucket = bucket or settings.minio_kb_bucket
    client = get_minio_client()
    for key in list_kb_objects(bucket):
        resp = client.get_object(bucket, key)
        try:
            content = resp.read()
        finally:
            resp.close()
            resp.release_conn()
        yield KbObject(key=key, content=content)


def fetch_kb_fallback_to_local(local_dir: str) -> list[KbObject]:
    """Try MinIO first; on failure, fall back to reading the mounted folder."""
    try:
        objects = list(fetch_kb_objects())
        if objects:
            logger.info("Loaded %d KB objects from MinIO", len(objects))
            return objects
        logger.warning("MinIO bucket is empty — falling back to local folder %s", local_dir)
    except Exception as e:  # noqa: BLE001
        logger.warning("MinIO unreachable (%s) — falling back to local folder %s", e, local_dir)

    base = Path(local_dir)
    if not base.exists():
        return []
    return [
        KbObject(key=str(p.relative_to(base)), content=p.read_bytes())
        for p in sorted(base.rglob("*.md"))
    ]
