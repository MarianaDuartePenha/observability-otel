"""Testes dos adaptadores em memória, relógio e adquirente fake."""

from __future__ import annotations

import pytest

from observability_otel.domain.errors import DuplicatePaymentError
from observability_otel.domain.models import PaymentStatus
from observability_otel.infrastructure.clock import SystemClock
from observability_otel.infrastructure.gateway import FakePaymentGateway
from observability_otel.infrastructure.memory import InMemoryPaymentRepository

from ..conftest import make_payment


def test_repository_saves_and_reads() -> None:
    repository = InMemoryPaymentRepository()
    payment = make_payment()
    repository.save(payment)

    assert repository.get("pay_001") == payment
    assert repository.get("nao-existe") is None
    assert repository.list_all() == [payment]


def test_repository_rejects_duplicate() -> None:
    repository = InMemoryPaymentRepository()
    repository.save(make_payment())
    with pytest.raises(DuplicatePaymentError):
        repository.save(make_payment())


def test_system_clock_is_timezone_aware_utc() -> None:
    moment = SystemClock().now()
    assert moment.tzinfo is not None
    assert moment.utcoffset() is not None


def test_gateway_approves_by_default() -> None:
    gateway = FakePaymentGateway()
    result = gateway.authorize(4_990, "tok_visa")

    assert result.approved is True
    assert gateway.calls == [(4_990, "tok_visa")]


def test_gateway_declines_known_token() -> None:
    result = FakePaymentGateway().authorize(100, "tok_declined")
    assert result.approved is False
    assert result.reason == "card_declined"


def test_gateway_declines_above_limit() -> None:
    result = FakePaymentGateway(max_amount_cents=1_000).authorize(2_000, "tok_visa")
    assert result.approved is False
    assert result.reason == "insufficient_funds"


def test_gateway_always_decline() -> None:
    result = FakePaymentGateway(always_decline=True).authorize(100, "tok_visa")
    assert result.approved is False
    assert result.reason == "issuer_unavailable"


def test_gateway_accepts_custom_decline_token() -> None:
    gateway = FakePaymentGateway(decline_tokens={"tok_x"})
    assert gateway.authorize(1, "tok_visa").approved is True
    assert gateway.authorize(1, "tok_x").approved is False


def test_payment_status_values() -> None:
    assert PaymentStatus.AUTHORIZED.value == "authorized"
    assert PaymentStatus.DECLINED.value == "declined"
