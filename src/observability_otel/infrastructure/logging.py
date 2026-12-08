"""Log JSON estruturado com mascaramento de PII em toda string.

O ``JsonLogger`` recebe um ``logging.Logger`` padrão e serializa uma linha JSON
por evento. Antes de serializar, passa ``redact_pii`` recursivamente por valores
de dicionários e listas — inclusive dentro de mensagens de erro. Assim, mesmo um
log escrito por engano com CPF, e-mail ou cartão não expõe o dado.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from ..domain.privacy import redact_pii

_LEVELS = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
}


def redact_value(value: Any) -> Any:  # noqa: ANN401 - recursão sobre JSON arbitrário
    """Mascara strings em estruturas aninhadas; preserva tipos não textuais."""
    if isinstance(value, str):
        return redact_pii(value)
    if isinstance(value, Mapping):
        return {str(key): redact_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [redact_value(item) for item in value]
    return value


class JsonLogger:
    """Implementa a porta ``Logger`` emitindo uma linha JSON por evento."""

    def __init__(
        self,
        logger: logging.Logger | None = None,
        *,
        service_name: str = "loja01-payments",
    ) -> None:
        self._logger = logger or logging.getLogger("loja01")
        self._service_name = service_name

    def info(self, event: str, **fields: object) -> None:
        self._log("info", event, fields)

    def warning(self, event: str, **fields: object) -> None:
        self._log("warning", event, fields)

    def error(self, event: str, **fields: object) -> None:
        self._log("error", event, fields)

    def _log(self, level: str, event: str, fields: Mapping[str, object]) -> None:
        record = {
            "ts": datetime.now(UTC).isoformat(),
            "level": level,
            "service": self._service_name,
            "event": event,
            **{str(key): redact_value(value) for key, value in fields.items()},
        }
        self._logger.log(
            _LEVELS[level],
            json.dumps(record, ensure_ascii=False, default=str),
        )


def configure_logging(level: int = logging.INFO) -> JsonLogger:
    """Configura um handler simples (mensagem já é JSON) e devolve o logger."""
    logger = logging.getLogger("loja01")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
    return JsonLogger(logger)
