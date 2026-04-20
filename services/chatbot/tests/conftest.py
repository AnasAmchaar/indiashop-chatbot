"""Shared fixtures for the chatbot test suite.

We deliberately mock out ``sentence_transformers`` and ``pinecone`` at import
time so the tools tests don't pull PyTorch/Pinecone just to run offline unit
tests. The tools we test never touch the retriever - they call the Orders API
client, which is also monkeypatched in ``test_tools.py``.
"""
from __future__ import annotations

import sys
import types
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parent.parent
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))


def _install_stub_module(name: str, attrs: dict | None = None) -> None:
    if name in sys.modules:
        return
    mod = types.ModuleType(name)
    for k, v in (attrs or {}).items():
        setattr(mod, k, v)
    sys.modules[name] = mod


class _FakeEmbedder:
    def __init__(self, *_a, **_k) -> None:
        pass

    def encode(self, texts, **_):  # noqa: D401
        return [[0.0] * 384 for _ in texts]


class _FakePinecone:
    def __init__(self, *_a, **_k) -> None:
        pass

    def list_indexes(self):
        class _L:
            def names(self_inner):
                return []

        return _L()

    def Index(self, _name):  # noqa: N802
        return types.SimpleNamespace(
            query=lambda **_: {"matches": []},
            upsert=lambda **_: None,
            describe_index_stats=lambda: {"total_vector_count": 0},
        )


class _ServerlessSpec:
    def __init__(self, *_a, **_k) -> None:
        pass


_install_stub_module(
    "sentence_transformers", {"SentenceTransformer": _FakeEmbedder}
)
_install_stub_module(
    "pinecone", {"Pinecone": _FakePinecone, "ServerlessSpec": _ServerlessSpec}
)
_install_stub_module(
    "langchain_groq", {"ChatGroq": lambda *_a, **_k: types.SimpleNamespace()}
)
# Groq SDK exceptions referenced at import-time in agent.py
groq_stub = types.ModuleType("groq")
for exc_name in ("APIConnectionError", "APIError", "AuthenticationError", "RateLimitError"):
    setattr(groq_stub, exc_name, type(exc_name, (Exception,), {}))
sys.modules.setdefault("groq", groq_stub)
