"""Thumbs-up / thumbs-down buttons under assistant answers.

The first click POSTs to /feedback and flips a session-state flag so the
buttons disappear (we don't want duplicate ratings per message).
"""
from __future__ import annotations

import logging

import streamlit as st

from ..api_client import orders as orders_client
from .i18n import t

logger = logging.getLogger(__name__)


def render_feedback(lang: str, message_db_id: int | None, widget_key: str) -> None:
    if message_db_id is None:
        return
    marker = f"fb_sent_{message_db_id}"
    if st.session_state.get(marker):
        st.caption(t(lang, "feedback_thanks"))
        return

    st.caption(t(lang, "feedback_prompt"))
    c1, c2, _ = st.columns([1, 1, 6])
    if c1.button(f"👍 {t(lang, 'thumbs_up')}", key=f"{widget_key}_up"):
        _send(message_db_id, "up", marker)
    if c2.button(f"👎 {t(lang, 'thumbs_down')}", key=f"{widget_key}_down"):
        _send(message_db_id, "down", marker)


def _send(message_id: int, rating: str, marker: str) -> None:
    try:
        orders_client.post_feedback(message_id=message_id, rating=rating)
        st.session_state[marker] = rating
        st.toast("👍" if rating == "up" else "👎")
    except Exception as e:  # noqa: BLE001
        logger.exception("Failed to post feedback")
        st.error(f"{e}")
