"""Shared pytest fixtures for the Orders API test suite.

* Uses a fresh SQLite database per test to keep tests independent.
* Stubs MinIO so PDF-producing endpoints don't need an object store.
* Reloads every module that captured ``settings`` at import time so the new
  ``DATABASE_URL`` and seed paths actually take effect.
"""
from __future__ import annotations

import importlib
import os
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SERVICE_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = SERVICE_ROOT.parent.parent
ORDERS_SEED = SERVICE_ROOT / "seed_orders.json"
PRODUCTS_SEED = REPO_ROOT / "data" / "seed" / "products.json"

if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))


class _FakeMinio:
    """In-memory MinIO replacement used in tests.

    We only need ``ensure_bucket``, ``put_object`` and ``presigned_get_url``
    in the routes under test, so we keep the surface tiny.
    """

    def __init__(self) -> None:
        self.buckets: set[str] = set()
        self.objects: dict[tuple[str, str], bytes] = {}

    def ensure_bucket(self, bucket: str) -> None:
        self.buckets.add(bucket)

    def put_object(self, bucket: str, key: str, data: bytes, content_type: str) -> int:
        self.buckets.add(bucket)
        self.objects[(bucket, key)] = data
        return len(data)

    def presigned_get_url(self, bucket: str, key: str, expiry_seconds: int | None = None) -> str:
        return f"http://minio.test/{bucket}/{key}"


@pytest.fixture
def minio_stub(monkeypatch) -> _FakeMinio:
    stub = _FakeMinio()

    def _patch(mod_name: str) -> None:
        if mod_name not in sys.modules:
            return
        mod = sys.modules[mod_name]
        if hasattr(mod, "ensure_bucket"):
            monkeypatch.setattr(mod, "ensure_bucket", stub.ensure_bucket, raising=False)
        if hasattr(mod, "put_object"):
            monkeypatch.setattr(mod, "put_object", stub.put_object, raising=False)
        if hasattr(mod, "presigned_get_url"):
            monkeypatch.setattr(mod, "presigned_get_url", stub.presigned_get_url, raising=False)

    _patch("app.storage.minio_client")
    _patch("app.main")
    _patch("app.routers.returns")
    _patch("app.routers.invoices")
    return stub


@pytest.fixture
def client(monkeypatch, minio_stub):
    """Build a TestClient against a clean SQLite DB with both seeds loaded."""
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp.name}")
    monkeypatch.setenv("SEED_FILE", str(ORDERS_SEED))
    monkeypatch.setenv("PRODUCTS_SEED_FILE", str(PRODUCTS_SEED))
    monkeypatch.setenv("JWT_SECRET", "test-secret")
    monkeypatch.setenv("OTP_DEV_MODE", "true")
    monkeypatch.setenv("RATE_LIMIT_AUTH", "1000/minute")
    monkeypatch.setenv("RATE_LIMIT_DEFAULT", "1000/minute")

    for mod_name in (
        "app.config",
        "app.database",
        "app.models",
        "app.seed",
        "app.auth",
        "app.rate_limit",
        "app.routers.products",
        "app.routers.returns",
        "app.routers.invoices",
        "app.routers.addresses",
        "app.routers.customers",
        "app.routers.conversations",
        "app.routers.auth",
        "app.main",
    ):
        if mod_name in sys.modules:
            importlib.reload(sys.modules[mod_name])
        else:
            importlib.import_module(mod_name)

    # Re-apply MinIO stub after reloading (reload re-binds the symbols).
    for mod_name in ("app.main", "app.routers.returns", "app.routers.invoices"):
        mod = sys.modules[mod_name]
        monkeypatch.setattr(mod, "ensure_bucket", minio_stub.ensure_bucket, raising=False)
        monkeypatch.setattr(mod, "put_object", minio_stub.put_object, raising=False)
        monkeypatch.setattr(mod, "presigned_get_url", minio_stub.presigned_get_url, raising=False)

    main_mod = sys.modules["app.main"]
    with TestClient(main_mod.app) as c:
        yield c

    os.unlink(tmp.name)
