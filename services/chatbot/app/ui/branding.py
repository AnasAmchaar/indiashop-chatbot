"""Top-of-page branding: logo + tagline. Kept as pure HTML so we can embed the
SVG inline without shipping another static-file endpoint."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import streamlit as st

_ASSETS = Path(__file__).parent / "assets"


@lru_cache(maxsize=1)
def _logo_svg() -> str:
    svg = (_ASSETS / "logo.svg").read_text(encoding="utf-8")
    # Strip XML prolog if present, keep the <svg> root only.
    return svg.split("?>", 1)[-1].strip()


def render_header(tagline: str = "Assistance client propulsée par Léa - LangGraph + Groq") -> None:
    html = f"""
    <div class="indiashop-header">
      <div class="logo">{_logo_svg()}</div>
      <div>
        <h3>INDIAShop</h3>
        <p class="tagline">{tagline}</p>
      </div>
    </div>
    """
    st.markdown(html, unsafe_allow_html=True)
