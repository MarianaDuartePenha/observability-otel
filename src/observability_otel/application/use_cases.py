"""Casos de uso: processar e consultar pagamentos com observabilidade.

Cada execução abre um span, registra métricas de negócio e emite um log
estruturado — sem que o domínio saiba que OpenTelemetry, Prometheus ou JSON
existem. Tudo é injetado pelas portas.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable

from ..domain.errors import InvalidPaymentError, PaymentNotFoundError
from ..domain.models import Payment, PaymentStatus
from ..domain.privacy import ensure_tokenized_card, mask_email
from .ports import Clock, Logger, PaymentGateway, PaymentRepository, Telemetry, Tracer


class ProcessPayment:
    """Autoriza e registra um pagamento; ``payment_id`` é a chave de idempotência."""

    def __init__(
        self,
        repository: PaymentRepository,
        gateway: PaymentGateway,
        clock: Clock,
        telemetry: Telemetry,
        tracer: Tracer,
        logger: Logger,
        *,
        id_factory: Callable[[], str] | None = None,
        timer: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._repository = repository
        self._gateway = gateway
        self._clock = clock
        self._telemetry = telemetry
        self._tracer = tracer
        self._logger = logger
        self._id_factory = id_factory or (lambda: f"pay_{uuid.uuid4().hex}")
        self._timer = timer

    def execute(self, customer_email: str, amount_cents: int, card_token: str) -> Payment:
        try:
            token = ensure_tokenized_card(card_token)
            masked_email = mask_email(customer_email)
        except ValueError as exc:
            raise InvalidPaymentError(str(exc)) from exc
        started = self._timer()

        with self._tracer.span("payment.process", {"payment.amount_cents": amount_cents}) as span:
            result = self._gateway.authorize(amount_cents, token)
            status = PaymentStatus.AUTHORIZED if result.approved else PaymentStatus.DECLINED
            payment = Payment(
                payment_id=self._id_factory(),
                customer_email_masked=masked_email,
                amount_cents=amount_cents,
                status=status,
                created_at=self._clock.now(),
            )
            self._repository.save(payment)
            span.set_attribute("payment.status", status.value)

        elapsed = max(0.0, self._timer() - started)
        self._telemetry.record_payment(status.value, amount_cents)
        self._telemetry.observe_payment_latency(elapsed)
        # O log já recebe o e-mail mascarado; o logger mascara de novo por defesa.
        self._logger.info(
            "payment.processed",
            payment_id=payment.payment_id,
            status=status.value,
            amount_cents=amount_cents,
            customer_email=payment.customer_email_masked,
        )
        return payment


class GetPayment:
    """Consulta um pagamento existente."""

    def __init__(self, repository: PaymentRepository) -> None:
        self._repository = repository

    def execute(self, payment_id: str) -> Payment:
        payment = self._repository.get(payment_id)
        if payment is None:
            raise PaymentNotFoundError("pagamento não encontrado")
        return payment
