"""MinIO client for the Orders API (ticket attachments)."""
from __future__ import annotations

import io
import logging
from datetime import timedelta
from functools import lru_cache

from minio import Minio
from minio.error import S3Error

from ..config import settings

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_minio_client() -> Minio:
    logger.info(
        "Connecting Orders API to MinIO at %s (secure=%s)",
        settings.minio_endpoint,
        settings.minio_secure,
    )
    return Minio(
        settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=settings.minio_secure,
    )


def ensure_bucket(bucket: str) -> None:
    client = get_minio_client()
    try:
        if not client.bucket_exists(bucket):
            logger.info("Creating missing bucket: %s", bucket)
            client.make_bucket(bucket)
    except S3Error as e:
        logger.error("Failed to ensure bucket %s: %s", bucket, e)
        raise


def put_object(
    bucket: str,
    object_key: str,
    data: bytes,
    content_type: str,
) -> int:
    client = get_minio_client()
    stream = io.BytesIO(data)
    client.put_object(
        bucket_name=bucket,
        object_name=object_key,
        data=stream,
        length=len(data),
        content_type=content_type,
    )
    return len(data)


def presigned_get_url(
    bucket: str,
    object_key: str,
    expiry_seconds: int | None = None,
) -> str:
    client = get_minio_client()
    url = client.presigned_get_object(
        bucket_name=bucket,
        object_name=object_key,
        expires=timedelta(seconds=expiry_seconds or settings.presigned_url_expiry_seconds),
    )

    # The SDK generates URLs using the internal endpoint (``minio:9000``), which
    # is unreachable from the user's browser. Rewrite the host to the public
    # endpoint advertised to clients so presigned links actually work.
    internal = f"http://{settings.minio_endpoint}" if not settings.minio_secure else f"https://{settings.minio_endpoint}"
    public = settings.minio_public_endpoint.rstrip("/")
    if url.startswith(internal):
        url = public + url[len(internal):]
    return url
