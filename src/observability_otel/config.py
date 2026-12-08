"""Configuração por ambiente (prefixo ``LOJA01_OTEL_``). Nada de segredo no código."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEFAULT_API_KEY = "dev-key-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="LOJA01_OTEL_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    environment: str = "development"
    service_name: str = "loja01-payments"
    api_key: str = Field(default=_DEFAULT_API_KEY, min_length=8, max_length=256)
    max_amount_cents: int = Field(default=100_000_000, ge=100, le=100_000_000)
    tracing_enabled: bool = True
    log_level: str = Field(default="INFO", pattern="^(DEBUG|INFO|WARNING|ERROR)$")

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @model_validator(mode="after")
    def _production_requires_rotated_key(self) -> Settings:
        if self.is_production and self.api_key == _DEFAULT_API_KEY:
            raise ValueError("produção exige LOJA01_OTEL_API_KEY rotacionada")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
