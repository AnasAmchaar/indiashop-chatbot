"""Tiny FR/EN labels dictionary + sidebar language switch.

All user-facing Streamlit strings go through ``t(lang, key)`` so a single
``st.selectbox`` flips the whole UI. The agent itself detects language from
the user's message so answers follow the user, not the UI language.
"""
from __future__ import annotations

import streamlit as st

LABELS: dict[str, dict[str, str]] = {
    "fr": {
        "page_title": "INDIAShop - Assistance client",
        "app_title": "Support client INDIAShop",
        "app_subtitle": "Posez vos questions sur vos commandes, la livraison, le paiement ou les retours.",
        "empty_greeting": "Bonjour, je suis **Léa**, votre assistante INDIAShop. Comment puis-je vous aider ?",
        "chat_placeholder": "Votre question...",
        "tools_used": "Outils utilisés",
        "new_chat": "Nouvelle conversation",
        "past_convs": "Conversations passées",
        "no_past_convs": "Aucune conversation enregistrée.",
        "sign_in": "Se connecter",
        "sign_in_header": "Connexion par email",
        "sign_in_hint": "Saisissez votre email, nous vous envoyons un code à 6 chiffres.",
        "email_label": "Adresse email",
        "request_otp": "Recevoir le code",
        "otp_sent": "Code envoyé. Saisissez-le ci-dessous.",
        "otp_dev_shown": "Mode démo : code = {code}",
        "otp_label": "Code à 6 chiffres",
        "verify_otp": "Valider",
        "signed_in_as": "Connecté en tant que **{email}**",
        "sign_out": "Se déconnecter",
        "language": "Langue",
        "copy_answer": "Copier la réponse",
        "copied": "Réponse copiée dans le presse-papiers",
        "feedback_prompt": "Cette réponse vous a-t-elle aidé ?",
        "thumbs_up": "Oui",
        "thumbs_down": "Non",
        "feedback_thanks": "Merci pour votre retour !",
        "latency": "Latence",
        "attach_title": "Joindre un fichier au ticket #{tid}",
        "attach_hint": "Photo, facture, RIB, etc. (max 10 Mo)",
        "attach_send": "Envoyer au support",
        "typing": "Léa rédige…",
        "chip_track": "Où est ma commande 12345 ?",
        "chip_returns": "Quels sont vos délais de retour ?",
        "chip_catalog": "Voir le catalogue",
        "chip_cancel": "Annuler la commande 12352",
        "chip_return_item": "Retourner un article livré",
        "chip_human": "Parler à un humain",
    },
    "en": {
        "page_title": "INDIAShop - Customer support",
        "app_title": "INDIAShop customer support",
        "app_subtitle": "Ask about your orders, delivery, payment or returns.",
        "empty_greeting": "Hi, I'm **Lea**, your INDIAShop assistant. How can I help?",
        "chat_placeholder": "Your question...",
        "tools_used": "Tools used",
        "new_chat": "New conversation",
        "past_convs": "Past conversations",
        "no_past_convs": "No saved conversations yet.",
        "sign_in": "Sign in",
        "sign_in_header": "Email sign-in",
        "sign_in_hint": "Enter your email - we'll send a 6-digit code.",
        "email_label": "Email",
        "request_otp": "Send me the code",
        "otp_sent": "Code sent. Enter it below.",
        "otp_dev_shown": "Demo mode: code = {code}",
        "otp_label": "6-digit code",
        "verify_otp": "Verify",
        "signed_in_as": "Signed in as **{email}**",
        "sign_out": "Sign out",
        "language": "Language",
        "copy_answer": "Copy answer",
        "copied": "Answer copied to clipboard",
        "feedback_prompt": "Was this answer helpful?",
        "thumbs_up": "Yes",
        "thumbs_down": "No",
        "feedback_thanks": "Thanks for the feedback!",
        "latency": "Latency",
        "attach_title": "Attach a file to ticket #{tid}",
        "attach_hint": "Photo, invoice, bank details, etc. (max 10 MB)",
        "attach_send": "Send to support",
        "typing": "Lea is typing…",
        "chip_track": "Where is my order 12345?",
        "chip_returns": "What is your return window?",
        "chip_catalog": "Show the catalog",
        "chip_cancel": "Cancel order 12352",
        "chip_return_item": "Return a delivered item",
        "chip_human": "Talk to a human",
    },
}


def t(lang: str, key: str, **fmt: str) -> str:
    lang = lang if lang in LABELS else "fr"
    base = LABELS[lang].get(key) or LABELS["fr"].get(key) or key
    return base.format(**fmt) if fmt else base


def language_switch() -> str:
    """Render the sidebar language selector and return the active code.

    Persists the choice in ``st.session_state.lang`` so pages replay with the
    same language after a rerun.
    """
    current = st.session_state.get("lang", "fr")
    choice = st.selectbox(
        t(current, "language"),
        options=["fr", "en"],
        index=0 if current == "fr" else 1,
        format_func=lambda c: "Français" if c == "fr" else "English",
        key="lang_picker",
    )
    if choice != current:
        st.session_state["lang"] = choice
    return st.session_state.get("lang", "fr")
