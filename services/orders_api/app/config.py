from __future__ import annotations

import os


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    """Runtime configuration sourced from environment variables."""

    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./orders.db")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    seed_file: str = os.getenv("SEED_FILE", "/app/seed_orders.json")
    products_seed_file: str = os.getenv("PRODUCTS_SEED_FILE", "/app/seed_products.json")

    # --- Auth ---
    jwt_secret: str = os.getenv("JWT_SECRET", "dev-secret-change-me")
    jwt_algorithm: str = os.getenv("JWT_ALGORITHM", "HS256")
    jwt_expires_min: int = int(os.getenv("JWT_EXPIRES_MIN", "10080"))  # 7 days
    otp_expires_seconds: int = int(os.getenv("OTP_EXPIRES_SECONDS", "600"))
    otp_dev_mode: bool = _bool(os.getenv("OTP_DEV_MODE"), default=True)

    # --- Rate limiting ---
    rate_limit_default: str = os.getenv("RATE_LIMIT_DEFAULT", "60/minute")
    rate_limit_auth: str = os.getenv("RATE_LIMIT_AUTH", "10/minute")

    # --- MinIO ---
    minio_endpoint: str = os.getenv("MINIO_ENDPOINT", "minio:9000")
    minio_public_endpoint: str = os.getenv(
        "MINIO_PUBLIC_ENDPOINT", "http://localhost:9000"
    )
    minio_access_key: str = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
    minio_secret_key: str = os.getenv("MINIO_SECRET_KEY", "minioadmin")
    minio_secure: bool = _bool(os.getenv("MINIO_SECURE"), default=False)
    minio_attachments_bucket: str = os.getenv(
        "MINIO_ATTACHMENTS_BUCKET", "ticket-attachments"
    )
    minio_invoices_bucket: str = os.getenv(
        "MINIO_INVOICES_BUCKET", "invoices"
    )
    minio_returns_bucket: str = os.getenv(
        "MINIO_RETURNS_BUCKET", "return-labels"
    )
    presigned_url_expiry_seconds: int = int(
        os.getenv("PRESIGNED_URL_EXPIRY_SECONDS", "3600")
    )


settings = Settings()
