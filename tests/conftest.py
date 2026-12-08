"""Fixtures e fakes compartilhados: relógio, métricas, tracer e logger espiões."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest

from observability_otel.config import Settings
from observability_otel.container import Container, build_container
from observability_otel.domain.models import Payment, PaymentStatus
from observability_otel.infrastructure.gateway import FakePaymentGateway
from observability_otel.infrastructure.memory import InMemoryPaymentRepository

NOW = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


class FakeClock:
    def __init__(self, now: datetime = NOW) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


class SpyTelemetry:
    def __init__(self) -> None:
        self.payments: list[tuple[str, int]] = []
        self.latencies: list[float] = []
        self.http: list[tuple[str, str, int, float]] = []

    def record_payment(self, status: str, amount_cents: int) -> None:
        self.payments.append((status, amount_cents))

    def observe_payment_latency(self, seconds: float) -> None:
        self.latencies.append(seconds)

    def record_http(self, method: str, route: str, status: int, seconds: float) -> None:
        self.http.append((method, route, status, seconds))


class RecordingLogger:
    def __init__(self) -> None:
        self.events: list[tuple[str, str, dict[str, object]]] = []

    def info(self, event: str, **fields: object) -> None:
        self.events.append(("info", event, fields))

    def warning(self, event: str, **fields: object) -> None:
        self.events.append(("warning", event, fields))

    def error(self, event: str, **fields: object) -> None:
        self.events.append(("error", event, fields))

    def names(self) -> list[str]:
        return [event for _level, event, _fields in self.events]


@dataclass
class SpanRecord:
    name: str
    attributes: dict[str, object]
    set_attributes: dict[str, object] = field(default_factory=dict)


class _RecordingSpan:
    def __init__(self, record: SpanRecord) -> None:
        self._record = record

    def set_attribute(self, key: str, value: object) -> None:
        self._record.set_attributes[key] = value


class RecordingTracer:
    def __init__(self) -> None:
        self.spans: list[SpanRecord] = []

    def span(
        self,
        name: str,
        attributes: Mapping[str, object] | None = None,
    ) -> Iterator[_RecordingSpan]:
        record = SpanRecord(name=name, attributes=dict(attributes or {}))
        self.spans.append(record)
        return _manager(_RecordingSpan(record))


@contextmanager
def _manager(span: _RecordingSpan) -> Iterator[_RecordingSpan]:
    yield span


def build_settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "environment": "test",
        "service_name": "loja01-payments",
        "api_key": "test-key-123",
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)  # type: ignore[arg-type]


def make_payment(
    payment_id: str = "pay_001",
    *,
    status: PaymentStatus = PaymentStatus.AUTHORIZED,
    amount_cents: int = 4_990,
) -> Payment:
    return Payment(
        payment_id=payment_id,
        customer_email_masked="m***@loja01.example",
        amount_cents=amount_cents,
        status=status,
        created_at=NOW,
    )


@pytest.fixture
def repository() -> InMemoryPaymentRepository:
    return InMemoryPaymentRepository()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def telemetry() -> SpyTelemetry:
    return SpyTelemetry()


@pytest.fixture
def logger() -> RecordingLogger:
    return RecordingLogger()


@pytest.fixture
def tracer() -> RecordingTracer:
    return RecordingTracer()


@pytest.fixture
def container(
    repository: InMemoryPaymentRepository,
    clock: FakeClock,
    tracer: RecordingTracer,
    logger: RecordingLogger,
) -> Container:
    return build_container(
        settings=build_settings(),
        repository=repository,
        gateway=FakePaymentGateway(),
        clock=clock,
        tracer=tracer,
        logger=logger,
    )
