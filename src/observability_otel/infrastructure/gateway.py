"""Adquirente fake: aprova por padrão, recusa por token ou por limite."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..domain.models import AuthorizationResult


@dataclass
class FakePaymentGateway:
    """Simula o adquirente sem chamar a internet.

    ``decline_tokens`` permite forçar recusa por token; ``always_decline`` recusa
    tudo; ``max_amount_cents`` recusa acima de um limite (estouro de limite).
    """

    decline_tokens: set[str] = field(default_factory=lambda: {"tok_declined"})
    always_decline: bool = False
    max_amount_cents: int | None = None
    calls: list[tuple[int, str]] = field(default_factory=list)

    def authorize(self, amount_cents: int, card_token: str) -> AuthorizationResult:
        self.calls.append((amount_cents, card_token))
        if self.always_decline:
            return AuthorizationResult(approved=False, reason="issuer_unavailable")
        if card_token in self.decline_tokens:
            return AuthorizationResult(approved=False, reason="card_declined")
        if self.max_amount_cents is not None and amount_cents > self.max_amount_cents:
            return AuthorizationResult(approved=False, reason="insufficient_funds")
        return AuthorizationResult(approved=True)
