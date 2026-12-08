"""Testes da configuração por ambiente e validação de produção."""

from __future__ import annotations

import pytest

from observability_otel.config import Settings, get_settings


def test_defaults_are_development() -> None:
    settings = Settings(_env_file=None)
    assert settings.environment == "development"
    assert settings.is_production is False
    assert settings.tracing_enabled is True


def test_production_rejects_default_api_key() -> None:
    with pytest.raises(ValueError):
        Settings(_env_file=None, environment="production")


def test_production_accepts_rotated_key() -> None:
    settings = Settings(_env_file=None, environment="production", api_key="chave-rotacionada-2026")
    assert settings.is_production is True


@pytest.mark.parametrize("level", ["TRACE", "info", "DEBUG2", ""])
def test_invalid_log_level_is_rejected(level: str) -> None:
    with pytest.raises(ValueError):
        Settings(_env_file=None, log_level=level)


@pytest.mark.parametrize("amount", [0, 50, 100_000_001])
def test_amount_limit_is_bounded(amount: int) -> None:
    with pytest.raises(ValueError):
        Settings(_env_file=None, max_amount_cents=amount)


def test_get_settings_is_cached() -> None:
    get_settings.cache_clear()
    assert get_settings() is get_settings()
    get_settings.cache_clear()
