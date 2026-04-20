"""Sidebar email-OTP login.

State machine, all kept in ``st.session_state``:

    anonymous
      ├─ (user enters email, clicks "Recevoir le code")  -> awaiting_code
      ├─ (code entered, clicks "Valider")                -> signed_in
      └─ (logout)                                        -> anonymous

The resulting JWT + email + name are stashed in session_state so the main
script can pass them into every ``Agent.run(...)`` call.
"""
from __future__ import annotations

import logging

import streamlit as st

from ..api_client import orders as orders_client
from .i18n import t

logger = logging.getLogger(__name__)


def _clear_auth() -> None:
    for key in ("jwt", "customer_email", "customer_name", "otp_pending", "otp_dev_code"):
        st.session_state.pop(key, None)


def render_sidebar_auth(lang: str) -> None:
    st.markdown(f"### {t(lang, 'sign_in_header')}")

    if st.session_state.get("jwt"):
        email = st.session_state.get("customer_email", "?")
        st.success(t(lang, "signed_in_as", email=email), icon="🔓")
        if st.button(t(lang, "sign_out"), use_container_width=True, key="logout_btn"):
            _clear_auth()
            st.rerun()
        return

    st.caption(t(lang, "sign_in_hint"))

    if not st.session_state.get("otp_pending"):
        with st.form("otp_request_form", clear_on_submit=False):
            email = st.text_input(t(lang, "email_label"), key="otp_email_input")
            submitted = st.form_submit_button(t(lang, "request_otp"), use_container_width=True)
        if submitted and email:
            try:
                resp = orders_client.request_otp(email=email.strip().lower())
                st.session_state["otp_pending"] = email.strip().lower()
                st.session_state["otp_dev_code"] = resp.get("dev_code")
                st.toast(t(lang, "otp_sent"))
                st.rerun()
            except Exception as e:  # noqa: BLE001
                logger.exception("OTP request failed")
                st.error(f"{e}")
        return

    # awaiting_code
    st.info(t(lang, "otp_sent"))
    dev_code = st.session_state.get("otp_dev_code")
    if dev_code:
        st.caption(t(lang, "otp_dev_shown", code=dev_code))

    with st.form("otp_verify_form", clear_on_submit=False):
        code = st.text_input(t(lang, "otp_label"), max_chars=8, key="otp_code_input")
        verify = st.form_submit_button(t(lang, "verify_otp"), use_container_width=True)
        cancel = st.form_submit_button(t(lang, "sign_out"), use_container_width=True)
    if cancel:
        _clear_auth()
        st.rerun()
    if verify and code:
        try:
            resp = orders_client.verify_otp(
                email=st.session_state["otp_pending"], code=code.strip()
            )
            st.session_state["jwt"] = resp["access_token"]
            st.session_state["customer_email"] = resp["email"]
            st.session_state["customer_name"] = resp.get("name")
            st.session_state.pop("otp_pending", None)
            st.session_state.pop("otp_dev_code", None)
            st.rerun()
        except Exception as e:  # noqa: BLE001
            logger.exception("OTP verify failed")
            st.error(f"{e}")
