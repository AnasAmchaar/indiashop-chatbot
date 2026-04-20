"""Typing indicator (three animated dots) used while the agent streams tokens.

Returns the raw HTML so callers can swap it in/out of a ``st.empty()``
placeholder while the ``AssistantTokenEvent`` stream is active.
"""
from __future__ import annotations


def typing_html() -> str:
    return '<span class="typing"><span></span><span></span><span></span></span>'
