"""Integração dos casos de uso com repositório, adquirente e espiões reais."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from observability_otel.application.use_cases import GetPayment, ProcessPayment
from observability_otel.domain.errors import (
    DuplicatePaymentError,
    InvalidPaymentError,
    PaymentNotFoundError,
)
from observability_otel.domain.models import PaymentStatus
from observability_otel.infrastructure.gateway import FakePaymentGateway
from observability_otel.infrastructure.memory import InMemoryPaymentRepository

from ..conftest import (
    FakeClock,
    RecordingLogger,
    RecordingTracer,
    SpyTelemetry,
    make_payment,
)

pytestmark = pytest.mark.integration


def _use_case(
    *,
    repository: InMemoryPaymentRepository | None = None,
    gateway: FakePaymentGateway | None = None,
    telemetry: SpyTelemetry | None = None,
    tracer: RecordingTracer | None = None,
    logger: RecordingLogger | None = None,
    ids: tuple[str, ...] = ("pay_001",),
    times: tuple[float, ...] = (0.0, 0.2),
) -> tuple[
    ProcessPayment,
    InMemoryPaymentRepository,
    FakePaymentGateway,
    SpyTelemetry,
    RecordingTracer,
    RecordingLogger,
]:
    repository = repository or InMemoryPaymentRepository()
    gateway = gateway or FakePaymentGateway()
    telemetry = telemetry or SpyTelemetry()
    tracer = tracer or RecordingTracer()
    logger = logger or RecordingLogger()
    id_iterator: Iterator[str] = iter(ids)
    time_iterator: Iterator[float] = iter(times)
    use_case = ProcessPayment(
        repository=repository,
        gateway=gateway,
        clock=FakeClock(),
        telemetry=telemetry,
        tracer=tracer,
        logger=logger,
        id_factory=lambda: next(id_iterator),
        timer=lambda: next(time_iterator),
    )
    return use_case, repository, gateway, telemetry, tracer, logger


def test_authorized_payment_records_all_signals() -> None:
    use_case, repository, gateway, telemetry, tracer, logger = _use_case()

    payment = use_case.execute("maria.silva@loja01.example", 4_990, "tok_visa")

    assert payment.payment_id == "pay_001"
    assert payment.status is PaymentStatus.AUTHORIZED
    assert payment.customer_email_masked == "m***@loja01.example"
    assert repository.get("pay_001") == payment
    assert gateway.calls == [(4_990, "tok_visa")]

    assert len(tracer.spans) == 1
    span = tracer.spans[0]
    assert span.name == "payment.process"
    assert span.attributes == {"payment.amount_cents": 4_990}
    assert span.set_attributes == {"payment.status": "authorized"}

    assert telemetry.payments == [("authorized", 4_990)]
    assert telemetry.latencies == [pytest.approx(0.2)]

    assert logger.names() == ["payment.processed"]
    _level, _event, fields = logger.events[0]
    assert fields["status"] == "authorized"
    assert fields["customer_email"] == "m***@loja01.example"
    assert "maria.silva" not in str(fields)


def test_declined_payment_is_persisted_and_counted() -> None:
    gateway = FakePaymentGateway(decline_tokens={"tok_no"})
    use_case, repository, _gateway, telemetry, tracer, logger = _use_case(gateway=gateway)

    payment = use_case.execute("maria@loja01.example", 1_000, "tok_no")

    assert payment.status is PaymentStatus.DECLINED
    assert repository.get("pay_001") == payment
    assert telemetry.payments == [("declined", 1_000)]
    assert tracer.spans[0].set_attributes == {"payment.status": "declined"}
    assert logger.events[0][2]["status"] == "declined"


def test_latency_is_clamped_to_zero_when_timer_moves_backwards() -> None:
    use_case, *_rest = _use_case(times=(0.5, 0.1))
    telemetry = _rest[2]
    use_case.execute("maria@loja01.example", 100, "tok_visa")
    assert telemetry.latencies == [0.0]


def test_pan_in_plain_text_is_rejected_before_any_side_effect() -> None:
    use_case, repository, gateway, telemetry, tracer, logger = _use_case()

    with pytest.raises(InvalidPaymentError):
        use_case.execute("maria@loja01.example", 4_990, "4111111111111111")

    assert repository.list_all() == []
    assert gateway.calls == []
    assert telemetry.payments == []
    assert tracer.spans == []
    assert logger.events == []


def test_invalid_email_is_rejected() -> None:
    use_case, repository, *_rest = _use_case()
    with pytest.raises(InvalidPaymentError):
        use_case.execute("sem-arroba", 100, "tok_visa")
    assert repository.list_all() == []


def test_duplicate_payment_id_is_rejected() -> None:
    repository = InMemoryPaymentRepository()
    repository.save(make_payment("pay_001"))
    use_case, _repository, gateway, telemetry, _tracer, _logger = _use_case(repository=repository)

    with pytest.raises(DuplicatePaymentError):
        use_case.execute("maria@loja01.example", 100, "tok_visa")

    assert gateway.calls == [(100, "tok_visa")]
    assert telemetry.payments == []


def test_get_payment_returns_existing() -> None:
    repository = InMemoryPaymentRepository()
    payment = make_payment()
    repository.save(payment)

    assert GetPayment(repository).execute("pay_001") == payment


def test_get_payment_raises_when_missing() -> None:
    with pytest.raises(PaymentNotFoundError):
        GetPayment(InMemoryPaymentRepository()).execute("nao-existe")
