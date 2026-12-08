"""Minimização de PII e proteção contra PAN em texto claro.

Este módulo é a base do controle "CPF nunca em log": a mesma função usada para
mascarar campos antes de persistir é aplicada pelo logger JSON a toda string.
"""

from __future__ import annotations

import re

_EMAIL_RE = re.compile(r"([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
_CPF_RE = re.compile(r"\b(\d{3})\.?(\d{3})\.?(\d{3})-?(\d{2})\b")
_CARD_RE = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
_PAN_ONLY_RE = re.compile(r"^\d{13,19}$")


def mask_email(email: str) -> str:
    """``maria.silva@loja01.example`` → ``m***@loja01.example``."""
    normalized = email.strip().lower()
    local, separator, domain = normalized.partition("@")
    if not separator or not local or not domain or "." not in domain:
        raise ValueError("e-mail inválido")
    return f"{local[0]}***@{domain}"


def mask_cpf(cpf: str) -> str:
    """``123.456.789-09`` → ``***.***.***-09`` (mantém só os dígitos verificadores)."""
    digits = re.sub(r"\D", "", cpf)
    if len(digits) != 11:
        raise ValueError("CPF inválido")
    return f"***.***.***-{digits[-2:]}"


def redact_pii(text: str) -> str:
    """Remove e-mail, CPF e cartão de uma string livre (usada em logs)."""
    if not isinstance(text, str):
        return text
    text = _EMAIL_RE.sub(lambda match: f"{match.group(1)}***@{match.group(2)}", text)
    text = _CPF_RE.sub(lambda match: f"***.***.***-{match.group(4)}", text)
    text = _CARD_RE.sub(lambda match: f"****{re.sub(r'[ -]', '', match.group(0))[-4:]}", text)
    return text


def ensure_tokenized_card(card_token: str) -> str:
    """Aceita só token; recusa PAN (13–19 dígitos) em texto claro."""
    token = card_token.strip()
    if not token or len(token) > 64:
        raise ValueError("card_token inválido")
    if _PAN_ONLY_RE.match(token):
        raise ValueError("número de cartão em texto claro não é permitido; use um token")
    return token
