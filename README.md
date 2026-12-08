# observability-otel — pagamentos observáveis da `loja_01`

Serviço de pagamentos do e-commerce fictício **`loja_01`** com os três pilares de
observabilidade: **logs JSON com PII mascarada**, **métricas Prometheus** e **tracing
OpenTelemetry**. A API é FastAPI, protegida por `X-API-Key`, e roda sem SDK de OTel
instalado — o adaptador degrada para no-op.

![CI](https://github.com/MarianaDuartePenha/observability-otel/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.12-blue)
![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-green)

## O problema

Quando um pagamento falha, "deu erro" não ajuda. Sem log estruturado, métrica e trace,
o time não sabe **qual** requisição falhou, **onde** o tempo foi gasto nem **quanto** do
funil está sendo recusado. Pior: a tentativa de instrumentar costuma logar o corpo da
requisição inteiro e vaza CPF, e-mail e cartão para o índice de logs.

## A solução

- **Logs JSON** de uma linha, com `redact_pii` aplicado recursivamente a todo campo —
  CPF, e-mail e cartão nunca chegam ao log, nem dentro de mensagem de erro.
- **Métricas Prometheus** por registry próprio, com latência e contagem por rota,
  status e status de pagamento. Rotas não casadas viram `__unmatched__` para não
  explodir a cardinalidade.
- **Tracing** por uma porta `Tracer`: `NullTracer` (sem custo) ou `OtelTracer`, que usa
  `opentelemetry.trace` por import tardio e nunca derruba a requisição se o tracing
  falhar.
- **Correlação** entre os três: `X-Request-ID` validado, propagado na resposta e no log;
  o span carrega o status do pagamento; a métrica diz qual rota e status.

![arquitetura](docs/architecture.svg)

## Arquitetura

```
src/observability_otel/
  domain/            Payment, PaymentStatus, AuthorizationResult, PII/PAN
  application/       portas (repo, gateway, clock, tracer, telemetry, logger) + casos de uso
  infrastructure/    memória, gateway fake, Prometheus, log JSON, tracer OTel/Null
  interfaces/api.py  FastAPI: /health, /metrics, /v1/payments
  config.py          settings por ambiente (LOJA01_OTEL_*)
  container.py       composition root
  main.py            app ASGI (uvicorn observability_otel.main:app)
```

Regra: `interfaces → application → domain`. `infrastructure` implementa as portas;
`domain` não importa FastAPI, Prometheus, OpenTelemetry nem `logging`.

## Como rodar

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev,server]"
cp .env.example .env
uvicorn observability_otel.main:app --reload
```

Com Docker:

```bash
docker compose up --build
```

## API

| Método | Rota | Auth | O que faz |
|---|---|---|---|
| GET | `/health` | público | liveness/readiness |
| GET | `/metrics` | `X-API-Key` | scrape Prometheus |
| POST | `/v1/payments` | `X-API-Key` | autoriza e registra pagamento |
| GET | `/v1/payments/{payment_id}` | `X-API-Key` | consulta pagamento |

```bash
export KEY=dev-key-change-me

curl -s localhost:8000/v1/payments \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"customer_email":"maria.silva@loja01.example","amount_cents":4990,"card_token":"tok_visa"}'

curl -s localhost:8000/metrics -H "X-API-Key: $KEY"
```

Resposta (e-mail já mascarado):

```json
{
  "payment_id": "pay_9f2c...",
  "customer_email": "m***@loja01.example",
  "amount_cents": 4990,
  "status": "authorized",
  "created_at": "2026-12-07T09:12:00+00:00"
}
```

## As três evidências

### 1. Log JSON com PII mascarada

```json
{"ts":"2026-12-07T09:12:00.123+00:00","level":"info","service":"loja01-payments","event":"payment.processed","payment_id":"pay_9f2c","status":"authorized","amount_cents":4990,"customer_email":"m***@loja01.example"}
```

Se um caminho errante logar `"cpf=123.456.789-09"` ou um cartão, o logger emite
`"cpf=***.***.***-09"` e `"****1111"` — testado em
`tests/unit/test_logging.py::test_logger_redacts_pii_inside_error_message`.

### 2. Métricas Prometheus

| Métrica | Tipo | Labels | Para quê |
|---|---|---|---|
| `loja01_payments_total` | counter | `status` | taxa de aprovação/recusa |
| `loja01_payment_amount_cents_total` | counter | — | volume processado |
| `loja01_payment_latency_seconds` | histogram | — | latência do caso de uso |
| `loja01_http_requests_total` | counter | `method`, `route`, `status` | tráfego e erros por rota |
| `loja01_http_request_duration_seconds` | histogram | `method`, `route` | latência HTTP |

Cada app cria seu próprio `CollectorRegistry`, então montar o app em testes não colide
com métrica duplicada. Rota desconhecida é agregada em `__unmatched__`.

### 3. Tracing OpenTelemetry

`ProcessPayment` abre o span `payment.process` com `payment.amount_cents` e registra
`payment.status`. A porta permite trocar por `NullTracer` (`LOJA01_OTEL_TRACING_ENABLED=false`)
ou por um exportador OTLP real sem mudar o caso de uso. O adaptador importa
`opentelemetry.trace` só na hora do span e engole falhas do span.

## Testes

```bash
pytest
```

- **108 testes**, **97,89% de cobertura** (gate de 90%).
- `tests/unit/` cobre PII/PAN, domínio, configuração, métricas, logs, tracers, gateway,
  memória e composition root.
- `tests/integration/` cobre os casos de uso com espiões e a API ponta a ponta com
  `TestClient` (auth, validação, 409/422/500, métricas, logs, span).

Provas principais:

| Garantia | Teste |
|---|---|
| CPF/e-mail/cartão desaparecem do log | `test_logger_redacts_pii_inside_error_message`, `test_gateway_error_never_logs_cpf`, `test_redact_pii_masks_*` |
| PAN em texto claro é recusado antes de qualquer efeito | `test_pan_in_plain_text_is_rejected_before_any_side_effect`, `test_raw_pan_is_rejected` |
| Métricas de pagamento e HTTP expostas | `test_metrics_endpoint_requires_key_and_exposes_counters` |
| Registry isolado por app | `test_registries_are_isolated` |
| Span com atributos de negócio | `test_payment_opens_a_span` |
| Erro interno não vaza stack | `test_unexpected_error_is_500_without_internal_detail` |
| API key obrigatória em `/metrics` e `/v1` | `test_metrics_endpoint_requires_key_and_exposes_counters`, `test_create_requires_api_key` |
| Produção exige chave rotacionada | `test_production_requires_rotated_key` |

## Decisões técnicas

- **PII mascarada na fonte**: o domínio devolve e-mail mascarado; o logger redige de
  novo por defesa em profundidade. Nenhum payload bruto é logado.
- **Registry por instância**: evita estado global e métrica duplicada; cada teste nasce
  limpo.
- **Cardinalidade controlada**: labels só com método, rota-template e status; rota não
  casada vira `__unmatched__`.
- **Porta `Tracer`**: o caso de uso não depende de OTel; o adaptador é substituível e
  falha em silêncio, porque observabilidade nunca deve derrubar pagamento.
- **`X-API-Key` comparada em tempo constante** (`hmac.compare_digest`) e `/health`
  público para o orquestrador.
- **Docs/OpenAPI desligados**: menos superfície e nenhum schema exposto por acidente.
- **Erros genéricos**: 500 sem stack, 422 com nome de campo (sem ecoar o valor enviado).

## Segurança

- Sem segredos no código; `LOJA01_OTEL_API_KEY` por ambiente e produção exige rotação.
- PII nunca em log; PAN recusado na borda; `card_token` com limite de tamanho.
- Headers de segurança em todas as respostas, inclusive de erro.
- Container multi-stage non-root, imagem slim.
- CI roda `ruff`, `mypy`, `pytest`, `bandit`, `pip-audit` e Trivy na imagem.

- [`SECURITY.md`](SECURITY.md) — STRIDE, controles e limites.
- [`docs/SECURITY_MODEL.md`](docs/SECURITY_MODEL.md) — dados, fronteiras e ameaças.
- [`docs/INCIDENT_RESPONSE.md`](docs/INCIDENT_RESPONSE.md) — incidente de **CPF em log**,
  com exemplo narrado e linha do tempo.
- [`docs/RUNBOOK.md`](docs/RUNBOOK.md) — SLOs, alertas e depuração por correlação.

## English summary

Observability lab for the fictional store `loja_01` payments service. FastAPI endpoints
are protected by an `X-API-Key` (constant-time comparison), `/health` is public, and the
three pillars are wired through ports: structured JSON logs recursively redact CPF,
e-mail and card numbers; Prometheus metrics cover payment status, amount, latency and
HTTP traffic with a per-app collector registry and bounded label cardinality; tracing is
a `Tracer` port with a zero-cost `NullTracer` and an OpenTelemetry adapter that imports
the API lazily and never breaks a request. 108 tests reach 97.89% coverage and assert
PII redaction, PAN rejection, metric exposure, span attributes and non-leaking error
responses. A runbook and a narrated CPF-in-logs incident response are included.
