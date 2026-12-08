"""Testes do log JSON: estrutura, níveis e redação de PII em profundidade."""

from __future__ import annotations

import json
import logging
import re

import pytest

from observability_otel.infrastructure.logging import (
    JsonLogger,
    configure_logging,
    redact_value,
)


def _records(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records]


def test_redact_value_handles_nested_structures() -> None:
    value = {
        "cpf": "123.456.789-09",
        "lista": ["maria@loja01.example", 42],
        "tupla": ("4111 1111 1111 1111",),
        "numero": 10,
        "nulo": None,
    }

    result = redact_value(value)

    assert result["cpf"] == "***.***.***-09"
    assert result["lista"] == ["m***@loja01.example", 42]
    assert result["tupla"] == ["****1111"]
    assert result["numero"] == 10
    assert result["nulo"] is None


def test_logger_emits_one_json_line_with_redacted_pii(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="loja01.test")
    logger = JsonLogger(logging.getLogger("loja01.test"), service_name="payments")

    logger.info(
        "payment.processed",
        payment_id="pay_001",
        cpf="123.456.789-09",
        customer_email="maria@loja01.example",
        amount_cents=4_990,
    )

    assert len(caplog.records) == 1
    payload = json.loads(_records(caplog)[0])
    assert payload["service"] == "payments"
    assert payload["event"] == "payment.processed"
    assert payload["payment_id"] == "pay_001"
    assert payload["cpf"] == "***.***.***-09"
    assert payload["customer_email"] == "m***@loja01.example"
    assert "123.456.789-09" not in _records(caplog)[0]
    assert "maria@loja01.example" not in _records(caplog)[0]


def test_logger_redacts_pii_inside_error_message(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.ERROR, logger="loja01.test")
    logger = JsonLogger(logging.getLogger("loja01.test"))

    logger.error("gateway.failed", detail={"erro": "timeout para 123.456.789-09"})

    payload = json.loads(_records(caplog)[0])
    assert payload["level"] == "error"
    assert payload["detail"] == {"erro": "timeout para ***.***.***-09"}


def test_gateway_error_never_logs_cpf(caplog: pytest.LogCaptureFixture) -> None:
    """Regressão do incidente: ``gateway.error`` não pode emitir CPF completo.

    Reproduz a linha que vazou (``timeout ao validar cpf 123.456.789-09``) e falha
    se sobrar qualquer sequência de 11 dígitos no log emitido.
    """
    caplog.set_level(logging.INFO, logger="loja01.test")
    logger = JsonLogger(logging.getLogger("loja01.test"), service_name="payments")

    logger.info(
        "gateway.error",
        payment_id="pay_001",
        detail="timeout ao validar cpf 123.456.789-09",
    )

    line = _records(caplog)[0]
    payload = json.loads(line)
    assert payload["event"] == "gateway.error"
    assert payload["detail"] == "timeout ao validar cpf ***.***.***-09"
    assert "123.456.789-09" not in line
    assert not re.search(r"\d{11}", line), "log não pode conter sequência de 11 dígitos"


def test_logger_supports_warning(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING, logger="loja01.test")
    JsonLogger(logging.getLogger("loja01.test")).warning("rate.limit", used=9)

    payload = json.loads(_records(caplog)[0])
    assert payload["level"] == "warning"
    assert payload["used"] == 9


def test_configure_logging_does_not_duplicate_handlers() -> None:
    root = logging.getLogger("loja01")
    handlers_before = list(root.handlers)
    propagate_before = root.propagate
    try:
        logger = configure_logging(logging.DEBUG)
        assert isinstance(logger, JsonLogger)
        assert len(root.handlers) == 1
        configure_logging(logging.INFO)
        assert len(root.handlers) == 1
    finally:
        root.handlers = handlers_before
        root.propagate = propagate_before
