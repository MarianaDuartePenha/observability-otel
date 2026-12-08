"""Interface HTTP: FastAPI com API key, métricas Prometheus e logs estruturados.

Superfície mínima e explícita:

- ``GET /health``      público (liveness/readiness)
- ``GET /metrics``     protegido por ``X-API-Key`` (scrape do Prometheus)
- ``POST /v1/payments`` protegido, cria pagamento
- ``GET /v1/payments/{payment_id}`` protegido, consulta pagamento
"""

from __future__ import annotations

import hmac
import re
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..container import Container
from ..domain.errors import (
    DuplicatePaymentError,
    InvalidPaymentError,
    PaymentNotFoundError,
)
from ..domain.models import Payment
from ..domain.privacy import ensure_tokenized_card

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{8,64}$")

_SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}


class PaymentRequest(BaseModel):
    """Corpo do POST /v1/payments. Campos extras são rejeitados."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    customer_email: str = Field(min_length=3, max_length=254)
    amount_cents: int = Field(gt=0, le=100_000_000)
    card_token: str = Field(min_length=1, max_length=64)

    @field_validator("customer_email")
    @classmethod
    def _valid_email(cls, value: str) -> str:
        if not _EMAIL_RE.match(value):
            raise ValueError("e-mail inválido")
        return value.lower()

    @field_validator("card_token")
    @classmethod
    def _tokenized(cls, value: str) -> str:
        try:
            return ensure_tokenized_card(value)
        except ValueError as exc:
            raise ValueError("card_token inválido") from exc


def _request_id_from(request: Request) -> str:
    candidate = request.headers.get("x-request-id", "")
    if _REQUEST_ID_RE.match(candidate):
        return candidate
    return uuid.uuid4().hex


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", ""))


def _payment_body(payment: Payment) -> dict[str, object]:
    return {
        "payment_id": payment.payment_id,
        "customer_email": payment.customer_email_masked,
        "amount_cents": payment.amount_cents,
        "status": payment.status.value,
        "created_at": payment.created_at.isoformat(),
    }


def _error(status: int, code: str, request_id: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": code, "request_id": request_id},
    )


def create_app(container: Container) -> FastAPI:
    settings = container.settings
    app = FastAPI(
        title="loja_01 — payments observability",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    def require_api_key(
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    ) -> None:
        provided = (x_api_key or "").encode("utf-8")
        expected = settings.api_key.encode("utf-8")
        if not x_api_key or not hmac.compare_digest(provided, expected):
            raise StarletteHTTPException(status_code=401, detail="unauthorized")

    @app.middleware("http")
    async def observe(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = _request_id_from(request)
        request.state.request_id = request_id
        started = time.perf_counter()
        response = await call_next(request)
        elapsed = max(0.0, time.perf_counter() - started)

        route = request.scope.get("route")
        route_path = getattr(route, "path", None) or "__unmatched__"
        container.telemetry.record_http(request.method, route_path, response.status_code, elapsed)
        response.headers["X-Request-ID"] = request_id
        for name, value in _SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        container.logger.info(
            "http.request",
            method=request.method,
            route=route_path,
            status=response.status_code,
            duration_ms=round(elapsed * 1000, 3),
            request_id=request_id,
        )
        return response

    @app.exception_handler(PaymentNotFoundError)
    async def _not_found(request: Request, _exc: Exception) -> JSONResponse:
        return _error(404, "not_found", _request_id(request))

    @app.exception_handler(DuplicatePaymentError)
    async def _duplicate(request: Request, _exc: Exception) -> JSONResponse:
        return _error(409, "duplicate_payment", _request_id(request))

    @app.exception_handler(InvalidPaymentError)
    async def _invalid(request: Request, _exc: Exception) -> JSONResponse:
        return _error(422, "invalid_request", _request_id(request))

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields = sorted({str(error["loc"][-1]) for error in exc.errors() if error.get("loc")})
        return JSONResponse(
            status_code=422,
            content={
                "error": "invalid_request",
                "fields": fields,
                "request_id": _request_id(request),
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        codes = {
            401: "unauthorized",
            403: "forbidden",
            404: "not_found",
            405: "method_not_allowed",
        }
        code = codes.get(exc.status_code, "http_error")
        return _error(exc.status_code, code, _request_id(request))

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, _exc: Exception) -> JSONResponse:
        # Nunca devolve stack, mensagem interna ou payload ao cliente.
        return _error(500, "internal_error", _request_id(request))

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": settings.service_name}

    @app.get("/metrics")
    async def metrics(_: None = Depends(require_api_key)) -> Response:
        body, content_type = container.telemetry.render()
        return Response(content=body, media_type=content_type)

    @app.post("/v1/payments", status_code=201)
    async def create_payment(
        payload: PaymentRequest,
        _: None = Depends(require_api_key),
    ) -> dict[str, object]:
        payment = container.process_payment.execute(
            customer_email=payload.customer_email,
            amount_cents=payload.amount_cents,
            card_token=payload.card_token,
        )
        return _payment_body(payment)

    @app.get("/v1/payments/{payment_id}")
    async def get_payment(
        payment_id: str,
        _: None = Depends(require_api_key),
    ) -> dict[str, object]:
        return _payment_body(container.get_payment.execute(payment_id))

    return app


__all__ = ["PaymentRequest", "create_app"]
