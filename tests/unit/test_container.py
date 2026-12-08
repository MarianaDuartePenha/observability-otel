"""Testes do composition root: escolha de tracer, defaults e app ASGI."""

from __future__ import annotations

from observability_otel.container import build_container
from observability_otel.infrastructure.tracing import NullTracer, OtelTracer

from ..conftest import build_settings


def test_container_defaults_to_real_adapters() -> None:
    container = build_container(build_settings())
    assert isinstance(container.tracer, OtelTracer)
    assert container.repository.list_all() == []


def test_container_can_disable_tracing() -> None:
    container = build_container(build_settings(tracing_enabled=False))
    assert isinstance(container.tracer, NullTracer)


def test_main_exposes_asgi_app() -> None:
    from observability_otel.main import app

    assert app.title.startswith("loja_01")


def test_build_without_settings_uses_environment() -> None:
    from observability_otel.config import get_settings

    get_settings.cache_clear()
    try:
        container = build_container()
        assert container.settings.api_key
    finally:
        get_settings.cache_clear()
