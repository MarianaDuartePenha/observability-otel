"""Erros de domínio e de aplicação do serviço de pagamentos."""

from __future__ import annotations


class DomainError(Exception):
    """Erro base do domínio/aplicação."""


class PaymentNotFoundError(DomainError):
    """Pagamento inexistente."""


class DuplicatePaymentError(DomainError):
    """Pagamento já registrado (idempotência por ``payment_id``)."""


class InvalidPaymentError(DomainError):
    """Entrada inválida de pagamento (valor, e-mail, token)."""
