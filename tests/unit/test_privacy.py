"""Testes de PII: mascaramento, redação em texto livre e bloqueio de PAN."""

from __future__ import annotations

import pytest

from observability_otel.domain.privacy import (
    ensure_tokenized_card,
    mask_cpf,
    mask_email,
    redact_pii,
)


def test_mask_email_keeps_first_letter_and_domain() -> None:
    assert mask_email("Maria.Silva@Loja01.Example") == "m***@loja01.example"


@pytest.mark.parametrize(
    "email",
    ["", "sem-arroba", "@loja01.example", "maria@", "maria@localhost"],
)
def test_mask_email_rejects_invalid(email: str) -> None:
    with pytest.raises(ValueError):
        mask_email(email)


def test_mask_cpf_keeps_only_check_digits() -> None:
    assert mask_cpf("123.456.789-09") == "***.***.***-09"
    assert mask_cpf("12345678909") == "***.***.***-09"


@pytest.mark.parametrize("cpf", ["", "123", "123456789012", "abc"])
def test_mask_cpf_rejects_invalid(cpf: str) -> None:
    with pytest.raises(ValueError):
        mask_cpf(cpf)


def test_redact_pii_masks_email() -> None:
    text = "cliente maria.silva@loja01.example fez o pedido"

    assert redact_pii(text) == "cliente m***@loja01.example fez o pedido"


def test_redact_pii_masks_formatted_and_plain_cpf() -> None:
    assert redact_pii("cpf=123.456.789-09") == "cpf=***.***.***-09"
    assert redact_pii("cpf=12345678909") == "cpf=***.***.***-09"


def test_redact_pii_masks_card_numbers() -> None:
    assert redact_pii("cartao 4111 1111 1111 1111") == "cartao ****1111"
    assert redact_pii("cartao 4111111111111111") == "cartao ****1111"


def test_redact_pii_keeps_clean_text() -> None:
    text = "pagamento pay_001 autorizado em 4990 centavos"
    assert redact_pii(text) == text


def test_redact_pii_ignores_non_string() -> None:
    assert redact_pii(123) == 123  # type: ignore[arg-type]


def test_ensure_tokenized_card_accepts_token() -> None:
    assert ensure_tokenized_card("  tok_visa_123  ") == "tok_visa_123"


@pytest.mark.parametrize(
    "token",
    ["", "   ", "4111111111111111", "4111111111111111111", "x" * 65],
)
def test_ensure_tokenized_card_rejects_invalid(token: str) -> None:
    with pytest.raises(ValueError):
        ensure_tokenized_card(token)
