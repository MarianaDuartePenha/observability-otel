"""Telemetria Prometheus com registry próprio (isolável por teste).

Cada ``PrometheusTelemetry`` cria um ``CollectorRegistry`` separado. Isso evita o
erro de métrica duplicada quando o app é montado várias vezes e deixa cada teste
com um registry limpo — sem estado global escondido.
"""

from __future__ import annotations

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)


class PrometheusTelemetry:
    def __init__(self, registry: CollectorRegistry | None = None) -> None:
        self.registry = registry or CollectorRegistry()
        self.payments = Counter(
            "loja01_payments",
            "Pagamentos processados por status.",
            ["status"],
            registry=self.registry,
        )
        self.payment_amount = Counter(
            "loja01_payment_amount_cents",
            "Soma dos valores processados, em centavos.",
            registry=self.registry,
        )
        self.payment_latency = Histogram(
            "loja01_payment_latency_seconds",
            "Latência do processamento de pagamento, em segundos.",
            buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5),
            registry=self.registry,
        )
        self.http_requests = Counter(
            "loja01_http_requests",
            "Requisições HTTP por método, rota e status.",
            ["method", "route", "status"],
            registry=self.registry,
        )
        self.http_latency = Histogram(
            "loja01_http_request_duration_seconds",
            "Duração das requisições HTTP, em segundos.",
            ["method", "route"],
            buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5),
            registry=self.registry,
        )

    # --- porta Telemetry ---------------------------------------------------

    def record_payment(self, status: str, amount_cents: int) -> None:
        self.payments.labels(status=status).inc()
        self.payment_amount.inc(amount_cents)

    def observe_payment_latency(self, seconds: float) -> None:
        self.payment_latency.observe(seconds)

    # --- métricas HTTP (usadas pelo middleware) ---------------------------

    def record_http(self, method: str, route: str, status: int, seconds: float) -> None:
        self.http_requests.labels(method=method, route=route, status=str(status)).inc()
        self.http_latency.labels(method=method, route=route).observe(seconds)

    def render(self) -> tuple[bytes, str]:
        return generate_latest(self.registry), CONTENT_TYPE_LATEST
