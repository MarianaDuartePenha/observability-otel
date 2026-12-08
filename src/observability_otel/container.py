"""Composition root: monta o serviço com as implementações reais.

É o único módulo que conhece todas as camadas. Os testes constroem o container
com peças injetadas; o processo monta com Prometheus, OpenTelemetry e JSON logs.
"""

from __future__ import annotations

from dataclasses import dataclass

from .application.ports import Clock, Logger, PaymentGateway, Tracer
from .application.use_cases import GetPayment, ProcessPayment
from .config import Settings, get_settings
from .domain.models import Payment
from .infrastructure.clock import SystemClock
from .infrastructure.gateway import FakePaymentGateway
from .infrastructure.logging import JsonLogger
from .infrastructure.memory import InMemoryPaymentRepository
from .infrastructure.metrics import PrometheusTelemetry
from .infrastructure.tracing import NullTracer, OtelTracer


@dataclass
class Container:
    settings: Settings
    repository: InMemoryPaymentRepository
    telemetry: PrometheusTelemetry
    tracer: Tracer
    logger: Logger
    process_payment: ProcessPayment
    get_payment: GetPayment


def build_container(
    settings: Settings | None = None,
    *,
    repository: InMemoryPaymentRepository | None = None,
    gateway: PaymentGateway | None = None,
    clock: Clock | None = None,
    tracer: Tracer | None = None,
    logger: Logger | None = None,
) -> Container:
    resolved = settings or get_settings()
    resolved_repository = repository or InMemoryPaymentRepository()
    telemetry = PrometheusTelemetry()
    resolved_logger = logger or JsonLogger(service_name=resolved.service_name)
    if tracer is not None:
        resolved_tracer: Tracer = tracer
    elif resolved.tracing_enabled:
        resolved_tracer = OtelTracer()
    else:
        resolved_tracer = NullTracer()
    resolved_clock = clock or SystemClock()

    process_payment = ProcessPayment(
        repository=resolved_repository,
        gateway=gateway or FakePaymentGateway(),
        clock=resolved_clock,
        telemetry=telemetry,
        tracer=resolved_tracer,
        logger=resolved_logger,
    )
    return Container(
        settings=resolved,
        repository=resolved_repository,
        telemetry=telemetry,
        tracer=resolved_tracer,
        logger=resolved_logger,
        process_payment=process_payment,
        get_payment=GetPayment(resolved_repository),
    )


__all__ = ["Container", "build_container", "Payment"]
