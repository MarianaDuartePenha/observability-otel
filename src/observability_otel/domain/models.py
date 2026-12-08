"""Entidades e objetos de valor do domínio de pagamentos (puros, sem I/O)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class PaymentStatus(StrEnum):
    AUTHORIZED = "authorized"
    DECLINED = "declined"


@dataclass(frozen=True, slots=True)
class AuthorizationResult:
    """Resultado devolvido pelo adquirente (porta ``PaymentGateway``)."""

    approved: bool
    reason: str | None = None

    def __post_init__(self) -> None:
        if self.approved and self.reason is not None:
            raise ValueError("resultado aprovado não deve ter motivo de recusa")
        if not self.approved and not self.reason:
            raise ValueError("resultado recusado precisa de motivo")


@dataclass(frozen=True, slots=True)
class Payment:
    """Pagamento da ``loja_01``.

    Guarda apenas o e-mail **mascarado**; o CPF e o número do cartão nunca são
    persistidos. O cartão chega tokenizado (``card_token``) e não vira parte do
    agregado.
    """

    payment_id: str
    customer_email_masked: str
    amount_cents: int
    status: PaymentStatus
    created_at: datetime

    def __post_init__(self) -> None:
        if not self.payment_id or len(self.payment_id) > 80:
            raise ValueError("payment_id inválido")
        if "@" not in self.customer_email_masked or len(self.customer_email_masked) > 254:
            raise ValueError("customer_email_masked inválido")
        if not isinstance(self.amount_cents, int) or self.amount_cents <= 0:
            raise ValueError("amount_cents deve ser um inteiro positivo")
        if self.amount_cents > 100_000_000:
            raise ValueError("amount_cents acima do limite")
        if self.created_at.tzinfo is None:
            raise ValueError("created_at precisa ter timezone")
        if not isinstance(self.status, PaymentStatus):
            raise ValueError("status inválido")
