"""Integração da API FastAPI: auth, validação, métricas, logs e tracing."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from observability_otel.container import Container, build_container
from observability_otel.domain.errors import DuplicatePaymentError, InvalidPaymentError
from observability_otel.infrastructure.gateway import FakePaymentGateway
from observability_otel.infrastructure.memory import InMemoryPaymentRepository
from observability_otel.interfaces.api import create_app

from ..conftest import (
    FakeClock,
    RecordingLogger,
    RecordingTracer,
    build_settings,
)

pytestmark = pytest.mark.integration

KEY = "test-key-123"
HEADERS = {"X-API-Key": KEY}


def _client(**overrides: object) -> tuple[TestClient, Container]:
    container = build_container(
        settings=build_settings(**overrides),
        repository=InMemoryPaymentRepository(),
        gateway=FakePaymentGateway(),
        clock=FakeClock(),
        tracer=RecordingTracer(),
        logger=RecordingLogger(),
    )
    return TestClient(create_app(container), raise_server_exceptions=False), container


def _create(
    client: TestClient,
    *,
    email: str = "maria.silva@loja01.example",
    amount: int = 4_990,
    token: str = "tok_visa",
) -> dict[str, Any]:
    response = client.post(
        "/v1/payments",
        json={"customer_email": email, "amount_cents": amount, "card_token": token},
        headers=HEADERS,
    )
    assert response.status_code == 201, response.text
    return response.json()


# --- Saúde e segurança básica ---------------------------------------------


def test_health_is_public_and_has_security_headers() -> None:
    client, _container = _client()
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Cache-Control"] == "no-store"
    assert "default-src 'none'" in response.headers["Content-Security-Policy"]
    assert response.headers["X-Request-ID"]


def test_valid_request_id_is_echoed() -> None:
    client, _container = _client()
    response = client.get("/health", headers={"X-Request-ID": "req-12345678"})
    assert response.headers["X-Request-ID"] == "req-12345678"


def test_invalid_request_id_is_replaced() -> None:
    client, _container = _client()
    response = client.get("/health", headers={"X-Request-ID": "x"})
    assert response.headers["X-Request-ID"] != "x"
    assert len(response.headers["X-Request-ID"]) == 32


def test_docs_are_disabled() -> None:
    client, _container = _client()
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


# --- API key ---------------------------------------------------------------


def test_create_requires_api_key() -> None:
    client, _container = _client()
    response = client.post(
        "/v1/payments",
        json={"customer_email": "a@b.co", "amount_cents": 1, "card_token": "tok_x"},
    )
    assert response.status_code == 401
    assert response.json()["error"] == "unauthorized"


def test_wrong_api_key_is_rejected() -> None:
    client, _container = _client()
    response = client.get("/metrics", headers={"X-API-Key": "chave-errada"})
    assert response.status_code == 401


def test_get_requires_api_key() -> None:
    client, _container = _client()
    assert client.get("/v1/payments/pay_001").status_code == 401


# --- Fluxo de pagamento ----------------------------------------------------


def test_create_payment_masks_email_and_persists() -> None:
    client, container = _client()
    body = _create(client)

    assert body["customer_email"] == "m***@loja01.example"
    assert "maria.silva" not in str(body)
    assert body["amount_cents"] == 4_990
    assert body["status"] == "authorized"

    stored = container.repository.get(body["payment_id"])
    assert stored is not None
    assert stored.customer_email_masked == "m***@loja01.example"


def test_get_own_payment() -> None:
    client, _container = _client()
    created = _create(client)
    response = client.get(f"/v1/payments/{created['payment_id']}", headers=HEADERS)

    assert response.status_code == 200
    assert response.json()["payment_id"] == created["payment_id"]


def test_get_unknown_payment_is_404() -> None:
    client, _container = _client()
    response = client.get("/v1/payments/nao-existe", headers=HEADERS)

    assert response.status_code == 404
    assert response.json()["error"] == "not_found"
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_declined_payment_returns_declined_status() -> None:
    client, _container = _client()
    body = _create(client, token="tok_declined")
    assert body["status"] == "declined"


# --- Validação -------------------------------------------------------------


def test_extra_field_is_422_and_does_not_echo_payload() -> None:
    client, _container = _client()
    response = client.post(
        "/v1/payments",
        json={
            "customer_email": "maria@loja01.example",
            "amount_cents": 100,
            "card_token": "tok_visa",
            "internal_cost_cents": 1,
        },
        headers=HEADERS,
    )

    assert response.status_code == 422
    body = response.json()
    assert body["error"] == "invalid_request"
    assert body["fields"] == ["internal_cost_cents"]
    assert "maria@loja01.example" not in response.text


def test_invalid_email_is_422() -> None:
    client, _container = _client()
    response = client.post(
        "/v1/payments",
        json={"customer_email": "sem-arroba", "amount_cents": 100, "card_token": "tok_x"},
        headers=HEADERS,
    )
    assert response.status_code == 422


def test_raw_pan_is_rejected() -> None:
    client, container = _client()
    response = client.post(
        "/v1/payments",
        json={
            "customer_email": "maria@loja01.example",
            "amount_cents": 100,
            "card_token": "4111111111111111",
        },
        headers=HEADERS,
    )

    assert response.status_code == 422
    assert container.repository.list_all() == []


@pytest.mark.parametrize("amount", [0, -1, 100_000_001])
def test_invalid_amount_is_422(amount: int) -> None:
    client, _container = _client()
    response = client.post(
        "/v1/payments",
        json={
            "customer_email": "maria@loja01.example",
            "amount_cents": amount,
            "card_token": "tok_visa",
        },
        headers=HEADERS,
    )
    assert response.status_code == 422


# --- Métricas, logs e tracing ---------------------------------------------


def test_metrics_endpoint_requires_key_and_exposes_counters() -> None:
    client, _container = _client()
    assert client.get("/metrics").status_code == 401

    _create(client)
    response = client.get("/metrics", headers=HEADERS)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert 'loja01_payments_total{status="authorized"} 1.0' in response.text
    assert "loja01_http_request_duration_seconds" in response.text
    assert 'route="/v1/payments"' in response.text


def test_request_is_logged_without_payload() -> None:
    client, container = _client()
    _create(client)

    assert isinstance(container.logger, RecordingLogger)
    events = container.logger.events
    assert any(event == "http.request" for _level, event, _fields in events)
    request_logs = [fields for _l, event, fields in events if event == "http.request"]
    create_log = [fields for fields in request_logs if fields["route"] == "/v1/payments"]
    assert create_log
    assert create_log[-1]["status"] == 201
    assert "maria.silva@loja01.example" not in str(create_log)


def test_payment_opens_a_span() -> None:
    client, container = _client()
    _create(client)

    assert isinstance(container.tracer, RecordingTracer)
    assert [span.name for span in container.tracer.spans] == ["payment.process"]
    assert container.tracer.spans[0].set_attributes == {"payment.status": "authorized"}


def test_duplicate_payment_is_409(monkeypatch: pytest.MonkeyPatch) -> None:
    client, container = _client()

    def duplicate(**_kwargs: object) -> None:
        raise DuplicatePaymentError("pay_001 já existe")

    monkeypatch.setattr(container.process_payment, "execute", duplicate)
    response = client.post(
        "/v1/payments",
        json={
            "customer_email": "maria@loja01.example",
            "amount_cents": 100,
            "card_token": "tok_visa",
        },
        headers=HEADERS,
    )

    assert response.status_code == 409
    assert response.json()["error"] == "duplicate_payment"


def test_invalid_payment_from_use_case_is_422(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, container = _client()

    def invalid(**_kwargs: object) -> None:
        raise InvalidPaymentError("entrada inválida")

    monkeypatch.setattr(container.process_payment, "execute", invalid)
    response = client.post(
        "/v1/payments",
        json={
            "customer_email": "maria@loja01.example",
            "amount_cents": 100,
            "card_token": "tok_visa",
        },
        headers=HEADERS,
    )

    assert response.status_code == 422
    assert response.json()["error"] == "invalid_request"


def test_unexpected_error_is_500_without_internal_detail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, container = _client()

    def boom(**_kwargs: object) -> None:
        raise RuntimeError("segredo interno da stack")

    monkeypatch.setattr(container.process_payment, "execute", boom)
    response = client.post(
        "/v1/payments",
        json={
            "customer_email": "maria@loja01.example",
            "amount_cents": 100,
            "card_token": "tok_visa",
        },
        headers=HEADERS,
    )

    assert response.status_code == 500
    assert response.json()["error"] == "internal_error"
    assert "segredo" not in response.text
    assert "Traceback" not in response.text


# --- Rotas -----------------------------------------------------------------


def test_unknown_route_is_404() -> None:
    client, _container = _client()
    response = client.get("/nao-existe")
    assert response.status_code == 404
    assert response.json()["error"] == "not_found"


def test_wrong_method_is_405() -> None:
    client, _container = _client()
    response = client.delete("/v1/payments", headers=HEADERS)
    assert response.status_code == 405
    assert response.json()["error"] == "method_not_allowed"


def test_production_requires_rotated_key() -> None:
    with pytest.raises(ValueError):
        _client(environment="production", api_key="dev-key-change-me")
