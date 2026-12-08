# Arquitetura — observability-otel

## Camadas

```
interfaces/api.py          FastAPI: auth, validação, métricas, logs, erros
application/
  ports.py                 PaymentRepository, PaymentGateway, Clock, Tracer,
                           Telemetry, Logger
  use_cases.py             ProcessPayment, GetPayment
domain/
  models.py                Payment, PaymentStatus, AuthorizationResult
  privacy.py               mask_email, mask_cpf, redact_pii, ensure_tokenized_card
  errors.py                PaymentNotFound, DuplicatePayment, InvalidPayment
infrastructure/
  memory.py                InMemoryPaymentRepository
  gateway.py               FakePaymentGateway
  metrics.py               PrometheusTelemetry (counter/histogram + registry)
  logging.py               JsonLogger + redact_value
  tracing.py               NullTracer, OtelTracer
  clock.py                 SystemClock
config.py                  Settings (LOJA01_OTEL_*)
container.py               composition root
main.py                    app ASGI
```

Regra: `interfaces → application → domain`. `infrastructure` implementa as portas;
`domain` não importa FastAPI, Prometheus, OpenTelemetry nem `logging`.

## Fluxo de pagamento (com os três sinais)

```
POST /v1/payments
  middleware:
    - request_id (header validado ou uuid)
    - inicia cronômetro
  dependency:
    - X-API-Key em tempo constante (401 se ausente/errada)
  validação Pydantic:
    - extra=forbid, limites, e-mail, card_token (recusa PAN)
  ProcessPayment:
    - mask_email
    - tracer.span("payment.process", {amount_cents})
        gateway.authorize(amount, token)
        Payment(status = authorized | declined)
        repository.save
        span.set_attribute("payment.status")
    - telemetry.record_payment(status, amount)
    - telemetry.observe_payment_latency(segundos)
    - logger.info("payment.processed", email mascarado)
  middleware:
    - telemetry.record_http(method, route, status, segundos)
    - X-Request-ID + headers de segurança
    - logger.info("http.request", ...)
```

Cada sinal é independente: se o tracing estiver desligado, métricas e logs continuam.
Se o logger falhar, a resposta HTTP não muda (o logger não levanta).

## Por que portas

| Porta | Implementação didática | Produção |
|---|---|---|
| `PaymentRepository` | dicionário em memória | Postgres/DynamoDB |
| `PaymentGateway` | `FakePaymentGateway` | adquirente real via HTTP/mTLS |
| `Clock` | `SystemClock` (UTC) | igual |
| `Tracer` | `NullTracer` / `OtelTracer` | exportador OTLP |
| `Telemetry` | `PrometheusTelemetry` | igual + remote write |
| `Logger` | `JsonLogger` | igual + coletor (Loki/CloudWatch) |

O caso de uso não conhece fornecedor. Trocar Prometheus por outro backend é trocar o
adaptador; trocar OTel por outro tracing é trocar o `Tracer`.

## Métricas e cardinalidade

```
loja01_payments_total{status="authorized|declined"}
loja01_payment_amount_cents_total
loja01_payment_latency_seconds_bucket{le=...}
loja01_http_requests_total{method,route,status}
loja01_http_request_duration_seconds_bucket{method,route,le=...}
```

- **Rota-template**, não URL crua: `/v1/payments/{payment_id}` em vez de cada id.
- **Rota não casada** vira `__unmatched__`: um scanner não cria milhares de séries.
- **Registry por app**: sem `REGISTRY` global, sem erro de métrica duplicada em teste.

## Logs

O `JsonLogger` monta um dicionário, aplica `redact_value` (recursivo) e serializa em uma
linha. O handler usa `%(message)s`, então a saída é JSON puro — pronta para Loki,
CloudWatch ou `jq`.

```
{"ts":"...","level":"info","service":"loja01-payments","event":"http.request",
 "method":"POST","route":"/v1/payments","status":201,"duration_ms":4.2,"request_id":"..."}
```

O `request_id` é a chave de correlação: aparece na resposta, no log HTTP e pode ser
gravado no span pelo coletor. O log de negócio (`payment.processed`) traz o
`payment_id`, que liga pagamento a trace e métrica.

## Tracing

`OtelTracer.span(name, attributes)`:

```
from opentelemetry import trace              # import tardio
tracer = trace.get_tracer("loja01.observability")
manager = tracer.start_as_current_span(name, attributes=...)
return _OtelSpanContext(manager)             # __enter__ devolve _OtelSpan
```

`_OtelSpan.set_attribute` engole exceções. Sem SDK instalado, o provider global devolve
um tracer no-op — a aplicação continua funcionando.

## Tratamento de erros

| Situação | HTTP | Corpo |
|---|---|---|
| sem/errada API key | 401 | `{"error":"unauthorized","request_id"}` |
| pagamento inexistente | 404 | `{"error":"not_found","request_id"}` |
| `payment_id` duplicado | 409 | `{"error":"duplicate_payment","request_id"}` |
| entrada inválida | 422 | `{"error":"invalid_request","fields":[...],"request_id"}` |
| método errado | 405 | `{"error":"method_not_allowed","request_id"}` |
| falha inesperada | 500 | `{"error":"internal_error","request_id"}` |

Nenhum corpo de erro contém stack, SQL, nome de tabela ou o valor enviado pelo cliente.

## Limites do laboratório

- Repositório em memória: reiniciar o processo perde os pagamentos.
- Um único processo; múltiplas réplicas exigem scrape por instância e storage real.
- Sem exportador OTel configurado (o SDK é opcional por design).
- Sem rate limit no app; usar gateway/proxy.
