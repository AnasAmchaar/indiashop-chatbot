from __future__ import annotations

import os
from dataclasses import dataclass


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # --- LLM ---
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    llm_model: str = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")

    # --- Embeddings ---
    embedding_model: str = os.getenv(
        "EMBEDDING_MODEL",
        "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    )

    # --- Orders API ---
    orders_api_url: str = os.getenv("ORDERS_API_URL", "http://orders-api:8080")
    orders_api_public_url: str = os.getenv(
        "ORDERS_API_PUBLIC_URL", "http://localhost:8080"
    )

    # --- Pinecone ---
    pinecone_api_key: str = os.getenv("PINECONE_API_KEY", "")
    pinecone_index_name: str = os.getenv("PINECONE_INDEX_NAME", "ecommerce-kb")
    pinecone_cloud: str = os.getenv("PINECONE_CLOUD", "aws")
    pinecone_region: str = os.getenv("PINECONE_REGION", "us-east-1")

    # --- MinIO ---
    minio_endpoint: str = os.getenv("MINIO_ENDPOINT", "minio:9000")
    minio_public_endpoint: str = os.getenv(
        "MINIO_PUBLIC_ENDPOINT", "http://localhost:9000"
    )
    minio_access_key: str = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
    minio_secret_key: str = os.getenv("MINIO_SECRET_KEY", "minioadmin")
    minio_secure: bool = _bool(os.getenv("MINIO_SECURE"), default=False)
    minio_kb_bucket: str = os.getenv("MINIO_KB_BUCKET", "knowledge-base")
    minio_attachments_bucket: str = os.getenv(
        "MINIO_ATTACHMENTS_BUCKET", "ticket-attachments"
    )

    # --- Agent behavior ---
    agent_max_iterations: int = int(os.getenv("AGENT_MAX_ITERATIONS", "5"))
    agent_temperature: float = float(os.getenv("AGENT_TEMPERATURE", "0.2"))
    rag_top_k: int = int(os.getenv("RAG_TOP_K", "4"))

    # --- Performance knobs ---
    # Max tokens the LLM may generate per turn. Lower = faster, higher = more room.
    llm_max_tokens: int = int(os.getenv("LLM_MAX_TOKENS", "600"))
    # Keep a bounded sliding window of messages in the agent prompt.
    history_max_messages: int = int(os.getenv("HISTORY_MAX_MESSAGES", "24"))
    # httpx connection pool sizes (Orders API client).
    http_max_keepalive: int = int(os.getenv("HTTP_MAX_KEEPALIVE", "20"))
    http_max_connections: int = int(os.getenv("HTTP_MAX_CONNECTIONS", "40"))
    http_connect_timeout: float = float(os.getenv("HTTP_CONNECT_TIMEOUT", "3.0"))
    http_read_timeout: float = float(os.getenv("HTTP_READ_TIMEOUT", "10.0"))
    # In-session retrieval cache (distinct query-strings, shared across turns).
    retrieval_cache_size: int = int(os.getenv("RETRIEVAL_CACHE_SIZE", "128"))

    # --- Misc ---
    knowledge_base_dir: str = os.getenv("KNOWLEDGE_BASE_DIR", "/app/knowledge_base")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")


settings = Settings()
