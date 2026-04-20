"""Per-message meta footer: timestamp + 'copy answer' button.

Copy is implemented with a hidden ``textarea`` and a tiny inline JS snippet
so we don't have to pull a component dependency.
"""
from __future__ import annotations

import html
from datetime import datetime

import streamlit as st


def render_meta(
    ts: datetime | str | None,
    message_text: str | None = None,
    *,
    lang_labels: dict | None = None,
) -> None:
    if ts is None:
        ts = datetime.utcnow()
    if isinstance(ts, datetime):
        ts_str = ts.strftime("%H:%M")
    else:
        ts_str = str(ts)[11:16] or str(ts)

    label_copy = (lang_labels or {}).get("copy_answer", "Copier")
    button_html = ""
    if message_text is not None:
        safe = html.escape(message_text).replace("`", "&#96;")
        button_html = (
            f'<button onclick="navigator.clipboard.writeText(`{safe}`);'
            f'this.innerText=&quot;✓&quot;;setTimeout(()=>this.innerText=&quot;{html.escape(label_copy)}&quot;,1500);" '
            f'style="background:none;border:none;color:var(--muted);cursor:pointer;font-size:0.75rem;">'
            f'{html.escape(label_copy)}</button>'
        )

    st.markdown(
        f'<div class="msg-meta"><span>{ts_str}</span>{button_html}</div>',
        unsafe_allow_html=True,
    )
