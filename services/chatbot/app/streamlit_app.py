"""Streamlit chat UI for INDIAShop's agentic RAG chatbot.

Layout:
    Sidebar  : branding, email-OTP login, past conversations, lang switch,
               diagnostics, new-chat button.
    Main     : header, empty-state chips + greeting, chat transcript with rich
               tool cards, feedback buttons, copy-answer, typing indicator.

State lives entirely in ``st.session_state`` so Streamlit's rerun model stays
sane across logins, conversation switches and feedback clicks.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import time

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.agent import agent as agent_mod  # noqa: E402
from app.agent import rag as rag_mod  # noqa: E402
from app.agent.agent import (  # noqa: E402
    Agent,
    AgentErrorEvent,
    AgentFinishedEvent,
    AssistantMessageEvent,
    AssistantTokenEvent,
    ToolCallEvent,
)
from app.api_client import orders as orders_client  # noqa: E402
from app.config import settings  # noqa: E402
from app.ingestion.ingest import ingest  # noqa: E402
from app.ui import cards as ui_cards  # noqa: E402
from app.ui.auth import render_sidebar_auth  # noqa: E402
from app.ui.branding import render_header  # noqa: E402
from app.ui.feedback import render_feedback  # noqa: E402
from app.ui.history import render_sidebar_history  # noqa: E402
from app.ui.i18n import language_switch, t  # noqa: E402
from app.ui.meta import render_meta  # noqa: E402
from app.ui.styles import inject_css  # noqa: E402
from app.ui.suggestions import render_chips  # noqa: E402
from app.ui.typing import typing_html  # noqa: E402

logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Bootstrap: KB ingest + warmups (runs once per process)
# ---------------------------------------------------------------------------

@st.cache_resource(show_spinner="Chargement du moteur RAG (embedder + Pinecone + KB)...")
def bootstrap_kb() -> int:
    t0 = time.perf_counter()
    try:
        rag_mod.warmup()
    except Exception:
        logger.exception("RAG warmup failed - will retry lazily.")

    try:
        total = ingest()
    except Exception:
        logger.exception("Ingestion failed - the chatbot will still run but KB search may be empty.")
        total = 0

    try:
        agent_mod.warmup()
    except Exception:
        logger.exception("Agent graph warmup failed - will retry lazily.")

    orders_client.warmup()

    logger.info("Bootstrap finished in %.2fs (vectors=%d)", time.perf_counter() - t0, total)
    return total


@st.cache_resource(show_spinner=False)
def get_agent() -> Agent:
    return Agent()


# ---------------------------------------------------------------------------
# Page config + state init
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="INDIAShop - Assistance client",
    page_icon=":shopping_bags:",
    layout="centered",
)

inject_css()


def init_state() -> None:
    st.session_state.setdefault("lang", "fr")
    st.session_state.setdefault("history", [])
    st.session_state.setdefault("display", [])
    st.session_state.setdefault("last_ticket_id", None)
    st.session_state.setdefault("last_latency_ms", None)
    st.session_state.setdefault("conversation_id", None)


init_state()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

TICKET_ID_RE = re.compile(r'"id"\s*:\s*(\d+)')


def _extract_ticket_id(tool_name: str, result_preview: str) -> int | None:
    if tool_name != "open_support_ticket":
        return None
    try:
        payload = json.loads(result_preview)
    except Exception:  # noqa: BLE001
        m = TICKET_ID_RE.search(result_preview)
        return int(m.group(1)) if m else None
    data = payload.get("data") if isinstance(payload, dict) else None
    if isinstance(data, dict) and "id" in data:
        try:
            return int(data["id"])
        except (TypeError, ValueError):
            return None
    return None


def _render_attachment_ui(ticket_id: int, key_prefix: str, lang: str) -> None:
    with st.expander(t(lang, "attach_title", tid=ticket_id), expanded=True):
        uploaded = st.file_uploader(
            t(lang, "attach_hint"),
            type=["png", "jpg", "jpeg", "pdf", "txt", "webp"],
            accept_multiple_files=True,
            key=f"{key_prefix}_uploader_{ticket_id}",
        )
        if uploaded and st.button(
            t(lang, "attach_send"),
            key=f"{key_prefix}_send_{ticket_id}",
            type="primary",
        ):
            ok_count = 0
            for f in uploaded:
                try:
                    result = orders_client.upload_attachment(
                        ticket_id=ticket_id,
                        filename=f.name,
                        content=f.getvalue(),
                        content_type=f.type or "application/octet-stream",
                    )
                    ok_count += 1
                    url = result.get("download_url")
                    if url:
                        st.success(f"{f.name} - [voir]({url})")
                    else:
                        st.success(f"{f.name}")
                except Exception as e:  # noqa: BLE001
                    st.error(f"Echec pour {f.name}: {e}")
            if ok_count:
                st.toast(f"{ok_count} pièce(s) jointe(s) au ticket #{ticket_id}")


def _ensure_conversation_id(email: str | None) -> str | None:
    """Create a backing Conversation row on first turn (idempotent)."""
    if st.session_state.get("conversation_id"):
        return st.session_state["conversation_id"]
    try:
        conv = orders_client.create_conversation(customer_email=email)
        st.session_state["conversation_id"] = conv["id"]
        return conv["id"]
    except Exception as e:  # noqa: BLE001
        logger.warning("Failed to create conversation (persistence disabled this turn): %s", e)
        return None


def _persist(
    conv_id: str | None,
    role: str,
    content: str,
    *,
    tool_calls: list | None = None,
    tool_name: str | None = None,
    tool_call_id: str | None = None,
) -> int | None:
    """Best-effort persist; returns the DB id when it works so feedback can
    link back to the exact message."""
    if not conv_id:
        return None
    try:
        msg = orders_client.append_message(
            conv_id=conv_id,
            role=role,
            content=content,
            tool_calls=tool_calls,
            tool_name=tool_name,
            tool_call_id=tool_call_id,
        )
        return int(msg["id"])
    except Exception as e:  # noqa: BLE001
        logger.debug("Persist message failed: %s", e)
        return None


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

with st.sidebar:
    render_header(tagline="Powered by LangGraph + Groq + Pinecone")

    lang = language_switch()
    st.markdown("---")
    render_sidebar_auth(lang)

    st.markdown("---")
    kb_size = bootstrap_kb()
    col1, col2 = st.columns(2)
    col1.metric(t(lang, "latency"), f"{st.session_state.last_latency_ms or 0} ms" if st.session_state.last_latency_ms else "-")
    col2.metric("KB chunks", kb_size)

    st.markdown("---")
    render_sidebar_history(lang)

    st.markdown("---")
    if st.button(t(lang, "new_chat"), use_container_width=True):
        st.session_state.history = []
        st.session_state.display = []
        st.session_state.last_ticket_id = None
        st.session_state.last_latency_ms = None
        st.session_state.conversation_id = None
        st.rerun()

    with st.expander("Infrastructure", expanded=False):
        st.markdown(
            f"- Orders API: [{settings.orders_api_public_url}/docs]({settings.orders_api_public_url}/docs)\n"
            f"- MinIO: [{settings.minio_public_endpoint.replace(':9000', ':9001')}]"
            f"({settings.minio_public_endpoint.replace(':9000', ':9001')})\n"
            f"- Metrics: [{settings.orders_api_public_url}/metrics]({settings.orders_api_public_url}/metrics)"
        )

    if not settings.groq_api_key or settings.groq_api_key in {"gsk_replace_me", "replace_me"}:
        st.error("GROQ_API_KEY manquante.")
    if not settings.pinecone_api_key or settings.pinecone_api_key in {"pcsk_replace_me", "replace_me"}:
        st.error("PINECONE_API_KEY manquante.")


# ---------------------------------------------------------------------------
# Main chat area
# ---------------------------------------------------------------------------

lang = st.session_state.get("lang", "fr")

render_header(tagline=t(lang, "app_subtitle"))
st.markdown(f"## {t(lang, 'app_title')}")

# Empty state: greeting + suggestion chips
if not st.session_state.display:
    with st.chat_message("assistant"):
        st.markdown(t(lang, "empty_greeting"))
    render_chips(lang)

# Past transcript
for idx, entry in enumerate(st.session_state.display):
    with st.chat_message(entry["role"]):
        traces = entry.get("traces") or []
        if traces:
            with st.expander(f"{t(lang, 'tools_used')} ({len(traces)})", expanded=False):
                for trace in traces:
                    name = trace.get("name", "tool")
                    st.markdown(f"**`{name}`**")
                    st.json(trace.get("arguments") or {}, expanded=False)
                    preview = trace.get("result_preview", "")
                    if not ui_cards.render_tool_result(name, preview):
                        try:
                            st.json(json.loads(preview), expanded=False)
                        except Exception:  # noqa: BLE001
                            st.code(preview[:2000])
            # Render outside expander so they are always visible too.
            for trace in traces:
                ui_cards.render_tool_result(trace.get("name", ""), trace.get("result_preview", ""))

        st.markdown(entry["content"])
        render_meta(
            entry.get("ts"),
            entry["content"] if entry["role"] == "assistant" else None,
            lang_labels={"copy_answer": t(lang, "copy_answer")},
        )
        if entry["role"] == "assistant":
            render_feedback(lang, entry.get("db_id"), f"fb_hist{idx}")
            if entry.get("ticket_id"):
                _render_attachment_ui(entry["ticket_id"], f"hist{idx}", lang)


# ---------------------------------------------------------------------------
# Input handling
# ---------------------------------------------------------------------------

prefill = st.session_state.pop("prefill", None)
prompt = prefill or st.chat_input(t(lang, "chat_placeholder"))

if prompt:
    conv_id = _ensure_conversation_id(st.session_state.get("customer_email"))
    user_db_id = _persist(conv_id, "user", prompt)

    st.session_state.display.append(
        {
            "role": "user",
            "content": prompt,
            "traces": [],
            "db_id": user_db_id,
            "ts": None,
        }
    )
    with st.chat_message("user"):
        st.markdown(prompt)
        render_meta(None, None, lang_labels={"copy_answer": t(lang, "copy_answer")})

    with st.chat_message("assistant"):
        trace_container = st.container()
        answer_placeholder = st.empty()
        traces: list[dict] = []
        streamed_buffer = ""
        final_content = ""
        new_ticket_id: int | None = None

        answer_placeholder.markdown(typing_html(), unsafe_allow_html=True)

        agent = get_agent()
        t0 = time.perf_counter()
        gen = agent.run(
            prompt,
            history=st.session_state.history,
            customer_email=st.session_state.get("customer_email"),
            customer_name=st.session_state.get("customer_name"),
            customer_jwt=st.session_state.get("jwt"),
        )

        try:
            while True:
                event = next(gen)
                if isinstance(event, AssistantTokenEvent):
                    streamed_buffer += event.delta
                    answer_placeholder.markdown(streamed_buffer + " ▌")
                elif isinstance(event, ToolCallEvent):
                    traces.append(
                        {
                            "name": event.name,
                            "arguments": event.arguments,
                            "result_preview": event.result_preview,
                        }
                    )
                    with trace_container:
                        with st.status(f"Appel de `{event.name}`...", state="complete"):
                            st.json(event.arguments, expanded=False)
                        ui_cards.render_tool_result(event.name, event.result_preview)

                    found = _extract_ticket_id(event.name, event.result_preview)
                    if found is not None:
                        new_ticket_id = found
                        st.session_state.last_ticket_id = found
                elif isinstance(event, AssistantMessageEvent):
                    final_content = event.content
                    answer_placeholder.markdown(final_content)
                    streamed_buffer = ""
                elif isinstance(event, AgentErrorEvent):
                    final_content = f"**Erreur ({event.kind})** - {event.message}"
                    answer_placeholder.error(final_content)
                elif isinstance(event, AgentFinishedEvent):
                    logger.debug("Agent finished: %s", event.stop_reason)
        except StopIteration as stop:
            updated_history = stop.value or []
            st.session_state.history = updated_history
        except Exception as e:  # noqa: BLE001
            logger.exception("Unhandled error during agent run")
            final_content = f"**Erreur inattendue** - {e}"
            answer_placeholder.error(final_content)

        if not final_content and streamed_buffer:
            final_content = streamed_buffer
            answer_placeholder.markdown(final_content)

        st.session_state.last_latency_ms = int((time.perf_counter() - t0) * 1000)

        assistant_db_id = _persist(conv_id, "assistant", final_content)

        entry = {
            "role": "assistant",
            "content": final_content,
            "traces": traces,
            "ticket_id": new_ticket_id,
            "db_id": assistant_db_id,
            "ts": None,
        }
        st.session_state.display.append(entry)

        render_meta(
            None,
            final_content,
            lang_labels={"copy_answer": t(lang, "copy_answer")},
        )
        render_feedback(lang, assistant_db_id, f"fb_live{len(st.session_state.display)}")

        if new_ticket_id is not None:
            _render_attachment_ui(
                new_ticket_id,
                f"live{len(st.session_state.display)}",
                lang,
            )
