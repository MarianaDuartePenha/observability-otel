"""Testes dos tracers: no-op e adaptador OpenTelemetry com API falsa."""

from __future__ import annotations

from typing import Any

import pytest

from observability_otel.infrastructure.tracing import NullTracer, OtelTracer


class FakeSpan:
    def __init__(self, *, fail: bool = False) -> None:
        self.attributes: dict[str, object] = {}
        self.fail = fail

    def set_attribute(self, key: str, value: object) -> None:
        if self.fail:
            raise RuntimeError("span quebrado")
        self.attributes[key] = value


class FakeManager:
    def __init__(self, span: FakeSpan) -> None:
        self.span = span
        self.entered = False
        self.exited = False

    def __enter__(self) -> FakeSpan:
        self.entered = True
        return self.span

    def __exit__(self, *exc_info: object) -> None:
        self.exited = True


class FakeTracer:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.manager: FakeManager | None = None

    def start_as_current_span(self, name: str, attributes: dict[str, Any]) -> FakeManager:
        self.calls.append((name, attributes))
        self.manager = FakeManager(FakeSpan(fail=self.fail))
        return self.manager


def test_null_tracer_is_a_noop_context() -> None:
    with NullTracer().span("payment.process", {"amount": 1}) as span:
        span.set_attribute("status", "authorized")
        assert span is not None


def test_otel_tracer_passes_name_and_attributes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_tracer = FakeTracer()
    captured: list[str] = []

    def fake_get_tracer(name: str) -> FakeTracer:
        captured.append(name)
        return fake_tracer

    monkeypatch.setattr("opentelemetry.trace.get_tracer", fake_get_tracer)

    with OtelTracer("loja01.test").span("payment.process", {"payment.amount_cents": 4_990}) as span:
        span.set_attribute("payment.status", "authorized")

    assert captured == ["loja01.test"]
    assert fake_tracer.calls == [("payment.process", {"payment.amount_cents": 4_990})]
    assert fake_tracer.manager is not None
    assert fake_tracer.manager.entered is True
    assert fake_tracer.manager.exited is True
    assert fake_tracer.manager.span.attributes == {"payment.status": "authorized"}


def test_otel_tracer_without_attributes(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_tracer = FakeTracer()
    monkeypatch.setattr("opentelemetry.trace.get_tracer", lambda _name: fake_tracer)

    with OtelTracer().span("payment.get"):
        pass

    assert fake_tracer.calls == [("payment.get", {})]


def test_otel_span_swallows_attribute_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_tracer = FakeTracer(fail=True)
    monkeypatch.setattr("opentelemetry.trace.get_tracer", lambda _name: fake_tracer)

    with OtelTracer().span("payment.process") as span:
        span.set_attribute("qualquer", "valor")  # não deve levantar


def test_otel_tracer_propagates_body_exceptions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_tracer = FakeTracer()
    monkeypatch.setattr("opentelemetry.trace.get_tracer", lambda _name: fake_tracer)

    with pytest.raises(RuntimeError), OtelTracer().span("payment.process"):
        raise RuntimeError("falha de negócio")

    assert fake_tracer.manager is not None
    assert fake_tracer.manager.exited is True
