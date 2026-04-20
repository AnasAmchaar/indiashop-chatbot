"""Clickable suggestion chips for the empty state.

When a chip is clicked, we stash its text in ``st.session_state.prefill`` so
the main script picks it up on the next rerun as the next user prompt.
"""
from __future__ import annotations

import streamlit as st

from .i18n import t

# Keep keys stable; the labels come from the i18n module so the same chips
# are localised for FR/EN.
CHIP_KEYS: tuple[str, ...] = (
    "chip_track",
    "chip_returns",
    "chip_catalog",
    "chip_cancel",
    "chip_return_item",
    "chip_human",
)


def render_chips(lang: str) -> None:
    st.markdown('<div class="chip-row">', unsafe_allow_html=True)
    cols = st.columns(3)
    for idx, key in enumerate(CHIP_KEYS):
        label = t(lang, key)
        if cols[idx % 3].button(label, key=f"sugg_{key}"):
            st.session_state["prefill"] = label
            st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)
