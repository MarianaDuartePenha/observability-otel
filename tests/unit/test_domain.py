"""Testes das invariantes do domínio de pagamentos."""

from __future__ import annotations

from datetime import datetime

import pytest

from observability_otel.domain.models import AuthorizationResult, Payment, PaymentStatus

from ..conftest import NOW, make_payment


def test_payment_is_valid() -> None:
    payment = make_payment()
    assert payment.status is PaymentStatus.AUTHORIZED
    assert payment.amount_cents == 4_990


@pytest.mark.parametrize(
    "factory",
    [
        lambda: Payment("", "m***@loja01.example", 100, PaymentStatus.AUTHORIZED, NOW),
        lambda: Payment("p" * 81, "m***@loja01.example", 100, PaymentStatus.AUTHORIZED, NOW),
        lambda: Payment("pay_1", "sem-arroba", 100, PaymentStatus.AUTHORIZED, NOW),
        lambda: Payment("pay_1", "m***@loja01.example", 0, PaymentStatus.AUTHORIZED, NOW),
        lambda: Payment("pay_1", "m***@loja01.example", -1, PaymentStatus.AUTHORIZED, NOW),
        lambda: Payment("pay_1", "m***@loja01.example", 100_000_001, PaymentStatus.AUTHORIZED, NOW),
        lambda: Payment(
            "pay_1",
            "m***@loja01.example",
            100,
            PaymentStatus.AUTHORIZED,
            datetime(2026, 1, 1),
        ),
        lambda: Payment("pay_1", "m***@loja01.example", 100, "authorized", NOW),
    ],
)
def test_payment_rejects_invalid(factory: object) -> None:
    with pytest.raises(ValueError):
        factory()  # type: ignore[operator]


def test_result_approved_has_no_reason() -> None:
    result = AuthorizationResult(approved=True)
    assert result.reason is None


def test_result_declined_has_reason() -> None:
    result = AuthorizationResult(approved=False, reason="card_declined")
    assert result.approved is False


def test_result_rejects_approved_with_reason() -> None:
    with pytest.raises(ValueError):
        AuthorizationResult(approved=True, reason="card_declined")


def test_result_rejects_declined_without_reason() -> None:
    with pytest.raises(ValueError):
        AuthorizationResult(approved=False)
