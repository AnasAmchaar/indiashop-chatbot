"""Global CSS injected once per Streamlit rerun.

Streamlit re-evaluates the whole script on every interaction, but since this
module's ``inject_css`` pushes identical ``<style>`` blocks each time, the
browser simply overwrites the previous rule-set (no flicker). Everything lives
here so the rest of the UI stays pure-Python.
"""
from __future__ import annotations

import streamlit as st

_CSS = """
<style>
:root {
  --brand: #E63946;
  --brand-2: #FF7A1A;
  --brand-ink: #1D3557;
  --ink: #1C1C1E;
  --muted: #6C757D;
  --bg: #FAFAFC;
  --bubble-user: linear-gradient(135deg, #1D3557 0%, #2A4C7A 100%);
  --bubble-assistant: #FFFFFF;
  --bubble-border: #E7EAF0;
  --radius-lg: 18px;
  --radius-md: 12px;
  --shadow-sm: 0 1px 3px rgba(23,23,46,0.04), 0 2px 10px rgba(23,23,46,0.03);
  --shadow-md: 0 4px 14px rgba(23,23,46,0.08);
}

/* Page background */
.stApp {
  background: radial-gradient(1200px 480px at 80% -10%, #FFE9D8 0%, transparent 55%),
              radial-gradient(1000px 420px at -10% 100%, #FDE2E4 0%, transparent 60%),
              var(--bg);
}

/* Tighter main content width on desktop, responsive on mobile */
.block-container {
  padding-top: 1.2rem !important;
  padding-bottom: 5rem !important;
  max-width: 880px !important;
}

/* ----- Chat bubbles -----
   Streamlit's chat-message markup has changed across versions, so we target
   stChatMessage robustly and FORCE text colors so they stay legible whether
   the host page is in light or dark mode. */
div[data-testid="stChatMessage"] {
  background: transparent !important;
  padding: 0.35rem 0 !important;
}
div[data-testid="stChatMessage"] > div:nth-child(2),
div[data-testid="stChatMessageContent"] {
  border-radius: var(--radius-lg) !important;
  padding: 0.9rem 1.1rem !important;
  box-shadow: var(--shadow-sm);
  border: 1px solid var(--bubble-border);
  max-width: 100%;
  background: var(--bubble-assistant) !important;
  color: var(--ink) !important;
}
div[data-testid="stChatMessage"] p,
div[data-testid="stChatMessage"] li,
div[data-testid="stChatMessage"] span,
div[data-testid="stChatMessage"] strong,
div[data-testid="stChatMessage"] em {
  color: var(--ink) !important;
}
/* User bubble: matched by the user avatar variants Streamlit ships. */
div[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) > div:nth-child(2),
div[data-testid="stChatMessage"]:has(svg[data-testid="chatAvatarIcon-user"]) > div:nth-child(2),
div[data-testid="stChatMessage"]:has(img[alt="user"]) > div:nth-child(2) {
  background: var(--bubble-user) !important;
  border-color: transparent !important;
}
div[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) p,
div[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) li,
div[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) span,
div[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) strong,
div[data-testid="stChatMessage"]:has(svg[data-testid="chatAvatarIcon-user"]) p,
div[data-testid="stChatMessage"]:has(svg[data-testid="chatAvatarIcon-user"]) li,
div[data-testid="stChatMessage"]:has(svg[data-testid="chatAvatarIcon-user"]) span,
div[data-testid="stChatMessage"]:has(img[alt="user"]) p {
  color: #F1FAEE !important;
}

/* ----- Header ----- */
.indiashop-header {
  display: flex; align-items: center; gap: 0.9rem;
  padding: 0.75rem 1rem;
  margin: 0 0 1rem 0;
  background: #FFFFFF;
  border: 1px solid var(--bubble-border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-sm);
}
.indiashop-header .logo { height: 44px; }
.indiashop-header h3 { margin: 0; color: var(--brand-ink); font-size: 1.1rem; }
.indiashop-header .tagline { margin: 0; color: var(--muted); font-size: 0.85rem; }

/* ----- Suggestion chips (empty state) ----- */
.chip-row { display: flex; flex-wrap: wrap; gap: 0.5rem; margin: 0.6rem 0 0.2rem; }
.chip-row div.stButton > button {
  background: #FFFFFF;
  color: var(--brand-ink);
  border: 1px solid var(--bubble-border) !important;
  border-radius: 999px !important;
  padding: 0.35rem 0.9rem !important;
  font-size: 0.86rem !important;
  box-shadow: var(--shadow-sm);
  transition: all 0.15s ease;
}
.chip-row div.stButton > button:hover {
  border-color: var(--brand) !important;
  color: var(--brand);
  transform: translateY(-1px);
}

/* ----- Typing indicator ----- */
.typing { display: inline-flex; gap: 4px; padding: 4px 0; }
.typing > span {
  width: 6px; height: 6px; border-radius: 50%;
  background: var(--brand);
  animation: blink 1.2s infinite ease-in-out both;
}
.typing > span:nth-child(2) { animation-delay: 0.2s; }
.typing > span:nth-child(3) { animation-delay: 0.4s; }
@keyframes blink {
  0%, 80%, 100% { transform: scale(0.6); opacity: 0.4; }
  40% { transform: scale(1); opacity: 1; }
}

/* ----- Timestamp ----- */
.msg-meta {
  color: var(--muted);
  font-size: 0.72rem;
  margin-top: 0.25rem;
  display: flex; align-items: center; gap: 0.5rem;
}

/* ----- Product grid ----- */
.product-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 0.8rem; }
.product-card {
  background: #FFFFFF;
  border: 1px solid var(--bubble-border);
  border-radius: var(--radius-md);
  padding: 0.7rem;
  box-shadow: var(--shadow-sm);
  transition: transform 0.15s ease, box-shadow 0.15s ease;
}
.product-card:hover { transform: translateY(-2px); box-shadow: var(--shadow-md); }
.product-card img {
  width: 100%; aspect-ratio: 4/3; object-fit: cover;
  border-radius: var(--radius-md);
  background: #F3F4F7;
}
.product-card .name { font-weight: 600; color: var(--ink); margin-top: 0.5rem; font-size: 0.95rem; line-height: 1.2; }
.product-card .price { color: var(--brand); font-weight: 700; margin-top: 0.3rem; }
.product-card .meta { color: var(--muted); font-size: 0.78rem; margin-top: 0.25rem; }

/* ----- Tracking timeline ----- */
.timeline { position: relative; padding-left: 22px; }
.timeline::before {
  content: ""; position: absolute; top: 0; bottom: 0; left: 8px;
  width: 2px; background: var(--bubble-border);
}
.timeline .step { position: relative; padding: 0.3rem 0 0.7rem; }
.timeline .step::before {
  content: ""; position: absolute; top: 0.55rem; left: -18px;
  width: 12px; height: 12px; border-radius: 50%;
  background: var(--brand); box-shadow: 0 0 0 3px rgba(230,57,70,0.18);
}
.timeline .step.muted::before { background: var(--bubble-border); box-shadow: none; }
.timeline .label { font-weight: 600; color: var(--brand-ink); }
.timeline .hint { color: var(--muted); font-size: 0.85rem; }

/* ----- Rich cards ----- */
.rich-card {
  border: 1px solid var(--bubble-border);
  border-radius: var(--radius-md);
  padding: 0.85rem 1rem;
  background: #FFFFFF;
  box-shadow: var(--shadow-sm);
  margin: 0.4rem 0;
}
.rich-card h4 { margin: 0 0 0.4rem; color: var(--brand-ink); }
.rich-card .pill {
  display: inline-block;
  padding: 0.1rem 0.55rem;
  border-radius: 999px;
  font-size: 0.74rem;
  font-weight: 600;
  background: #F1FAEE;
  color: #2A9D8F;
  margin-right: 0.35rem;
}
.rich-card .pill.warn { background: #FFF4E6; color: #D9480F; }
.rich-card .pill.danger { background: #FFE3E3; color: #C92A2A; }

/* ----- Sidebar polish ----- */
section[data-testid="stSidebar"] .block-container { padding-top: 1rem; }
section[data-testid="stSidebar"] h2, section[data-testid="stSidebar"] h3 {
  color: var(--brand-ink);
}

/* ----- Mobile ----- */
@media (max-width: 640px) {
  .block-container { padding-left: 0.8rem !important; padding-right: 0.8rem !important; }
  .product-grid { grid-template-columns: 1fr 1fr; }
  .indiashop-header h3 { font-size: 1rem; }
}

/* ----- Force visible card text regardless of the host theme ----- */
.rich-card, .rich-card p, .rich-card li, .rich-card td, .rich-card th,
.product-card, .product-card div {
  color: var(--ink);
}
.product-card .price { color: var(--brand); }
.product-card .meta { color: var(--muted); }
</style>
"""


def inject_css() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)
