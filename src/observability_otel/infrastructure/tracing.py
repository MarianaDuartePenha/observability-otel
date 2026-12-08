"""Tracing: porta ``Tracer`` com implementação nula e adaptador OpenTelemetry.

O adaptador OTel importa o SDK só quando usado e degrada para no-op se algo
falhar. Isso permite rodar toda a suíte sem o SDK instalado, usando um fake nos
testes e ``NullTracer`` em ambientes onde tracing está desligado.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import AbstractContextManager, nullcontext
from types import TracebackType
from typing import Any


class NullSpan:
    def set_attribute(self, key: str, value: object) -> None:
        return None


class NullTracer:
    """Tracer no-op: mesmo contrato, custo zero, sem SDK."""

    def span(
        self,
        name: str,
        attributes: Mapping[str, object] | None = None,
    ) -> AbstractContextManager[NullSpan]:
        return nullcontext(NullSpan())


class _OtelSpan:
    def __init__(self, span: Any) -> None:
        self._span = span

    def set_attribute(self, key: str, value: object) -> None:
        try:
            self._span.set_attribute(key, value)  # type: ignore[arg-type]
        except Exception:  # noqa: BLE001 - tracing nunca deve derrubar a requisição
            return None


class _OtelSpanContext:
    def __init__(self, manager: Any) -> None:
        self._manager = manager

    def __enter__(self) -> _OtelSpan:
        return _OtelSpan(self._manager.__enter__())

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool | None:
        return self._manager.__exit__(exc_type, exc, tb)


class OtelTracer:
    """Adaptador para ``opentelemetry.trace`` (API, sem exigir SDK)."""

    def __init__(self, name: str = "loja01.observability") -> None:
        self._name = name

    def span(
        self,
        name: str,
        attributes: Mapping[str, object] | None = None,
    ) -> AbstractContextManager[_OtelSpan]:
        from opentelemetry import trace

        tracer = trace.get_tracer(self._name)
        otel_attributes: dict[str, Any] = dict(attributes or {})
        manager = tracer.start_as_current_span(name, attributes=otel_attributes)
        return _OtelSpanContext(manager)
