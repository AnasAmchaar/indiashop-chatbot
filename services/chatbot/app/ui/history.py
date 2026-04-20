"""Past conversations sidebar: lists the signed-in user's conversations and
loads messages on click."""
from __future__ import annotations

import logging

import streamlit as st

from ..api_client import orders as orders_client
from .i18n import t

logger = logging.getLogger(__name__)


def _load_conv_messages(conv_id: str) -> None:
    try:
        messages = orders_client.get_conversation_messages(conv_id)
    except Exception as e:  # noqa: BLE001
        logger.exception("Failed to load conversation %s", conv_id)
        st.error(f"{e}")
        return

    # Rebuild both the agent history (tool-aware) and the display list.
    history: list[dict] = []
    display: list[dict] = []
    for m in messages:
        role = m["role"]
        if role == "user":
            history.append({"role": "user", "content": m["content"]})
            display.append(
                {
                    "role": "user",
                    "content": m["content"],
                    "traces": [],
                    "db_id": m["id"],
                    "ts": m["created_at"],
                }
            )
        elif role == "assistant":
            entry: dict = {"role": "assistant", "content": m["content"]}
            if m.get("tool_calls"):
                entry["tool_calls"] = m["tool_calls"]
            history.append(entry)
            display.append(
                {
                    "role": "assistant",
                    "content": m["content"],
                    "traces": [],
                    "db_id": m["id"],
                    "ts": m["created_at"],
                }
            )
        elif role == "tool":
            history.append(
                {
                    "role": "tool",
                    "content": m["content"],
                    "tool_call_id": m.get("tool_call_id") or "",
                    "name": m.get("tool_name") or "",
                }
            )

    st.session_state["history"] = history
    st.session_state["display"] = display
    st.session_state["conversation_id"] = conv_id


def render_sidebar_history(lang: str) -> None:
    email = st.session_state.get("customer_email")
    if not email:
        return

    st.markdown(f"### {t(lang, 'past_convs')}")
    try:
        convs = orders_client.list_conversations(email)
    except Exception as e:  # noqa: BLE001
        logger.exception("Failed to list conversations for %s", email)
        st.caption(f"{e}")
        return

    if not convs:
        st.caption(t(lang, "no_past_convs"))
        return

    active = st.session_state.get("conversation_id")
    for c in convs[:20]:
        title = c.get("title") or "Conversation"
        label = f"{'• ' if c['id'] == active else '○ '}{title[:40]}"
        if st.button(label, key=f"conv_{c['id']}", use_container_width=True):
            _load_conv_messages(c["id"])
            st.rerun()
