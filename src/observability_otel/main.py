"""Ponto de entrada ASGI: ``uvicorn observability_otel.main:app``."""

from __future__ import annotations

from .container import build_container
from .interfaces.api import create_app

app = create_app(build_container())

__all__ = ["app"]
