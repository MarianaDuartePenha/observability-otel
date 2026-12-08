"""Testes da telemetria Prometheus e do isolamento por registry."""

from __future__ import annotations

from observability_otel.infrastructure.metrics import PrometheusTelemetry


def _render(telemetry: PrometheusTelemetry) -> str:
    body, content_type = telemetry.render()
    assert "text/plain" in content_type
    return body.decode("utf-8")


def test_record_payment_increments_counter_and_amount() -> None:
    telemetry = PrometheusTelemetry()
    telemetry.record_payment("authorized", 4_990)
    telemetry.record_payment("authorized", 1_000)

    text = _render(telemetry)
    assert 'loja01_payments_total{status="authorized"} 2.0' in text
    assert "loja01_payment_amount_cents_total 5990.0" in text


def test_observe_payment_latency_records_histogram() -> None:
    telemetry = PrometheusTelemetry()
    telemetry.observe_payment_latency(0.2)

    text = _render(telemetry)
    assert "loja01_payment_latency_seconds_count 1.0" in text
    assert "loja01_payment_latency_seconds_sum 0.2" in text


def test_record_http_labels_method_route_and_status() -> None:
    telemetry = PrometheusTelemetry()
    telemetry.record_http("POST", "/v1/payments", 201, 0.01)

    text = _render(telemetry)
    assert 'loja01_http_requests_total{method="POST",route="/v1/payments",status="201"} 1.0' in text
    assert (
        'loja01_http_request_duration_seconds_count{method="POST",route="/v1/payments"} 1.0' in text
    )


def test_registries_are_isolated() -> None:
    first = PrometheusTelemetry()
    second = PrometheusTelemetry()
    first.record_payment("authorized", 100)

    assert 'status="authorized"' in _render(first)
    assert 'status="authorized"' not in _render(second)
