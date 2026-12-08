"""Repositório de pagamentos em memória (didático, sem dependência externa)."""

from __future__ import annotations

from ..domain.errors import DuplicatePaymentError
from ..domain.models import Payment


class InMemoryPaymentRepository:
    def __init__(self) -> None:
        self._items: dict[str, Payment] = {}

    def save(self, payment: Payment) -> None:
        if payment.payment_id in self._items:
            raise DuplicatePaymentError(f"pagamento {payment.payment_id} já existe")
        self._items[payment.payment_id] = payment

    def get(self, payment_id: str) -> Payment | None:
        return self._items.get(payment_id)

    def list_all(self) -> list[Payment]:
        return list(self._items.values())
