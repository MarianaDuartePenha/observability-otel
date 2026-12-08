"""Portas da aplicação: o que o domínio precisa do mundo externo.

Nenhum tipo desta camada importa FastAPI, Prometheus ou OpenTelemetry. Isso
permite testar os casos de uso com fakes e trocar de fornecedor sem mudar regra
de negócio.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Protocol

from ..domain.models import AuthorizationResult, Payment


class PaymentRepository(Protocol):
    def save(self, payment: Payment) -> None: ...

    def get(self, payment_id: str) -> Payment | None: ...


class PaymentGateway(Protocol):
    def authorize(self, amount_cents: int, card_token: str) -> AuthorizationResult: ...


class Clock(Protocol):
    def now(self) -> datetime: ...


class Span(Protocol):
    def set_attribute(self, key: str, value: object) -> None: ...


class Tracer(Protocol):
    def span(
        self,
        name: str,
        attributes: Mapping[str, object] | None = None,
    ) -> AbstractContextManager[Span]: ...


class Telemetry(Protocol):
    """Métricas de negócio (implementadas por Prometheus na infraestrutura)."""

    def record_payment(self, status: str, amount_cents: int) -> None: ...

    def observe_payment_latency(self, seconds: float) -> None: ...


class Logger(Protocol):
    """Log estruturado. A implementação deve mascarar PII antes de emitir."""

    def info(self, event: str, **fields: object) -> None: ...

    def warning(self, event: str, **fields: object) -> None: ...

    def error(self, event: str, **fields: object) -> None: ...
