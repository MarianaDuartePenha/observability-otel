# Modelo de Segurança — observability-otel

## 1. Classificação dos dados

| Campo | Classificação | Onde vive | Controle |
|---|---|---|---|
| `payment_id` | Interno | memória, log, span | identificador opaco |
| `amount_cents` | Interno/financeiro | memória, métrica, log | sem PII |
| `status` | Interno | memória, métrica, log, span | enum fechado |
| `customer_email_masked` | Pessoal (mascarado) | memória, log | `m***@loja01.example` |
| `card_token` | Credencial de pagamento | só na autorização | não persistido, não logado |
| CPF | Pessoal | **não recebido** | — |
| PAN/CVV | Dado de cartão | **nunca aceito** | PAN recusado |
| `X-API-Key` | Segredo | header | não logado |
| Logs | Interno + PII mascarada | stdout → plataforma | redação na origem + ACL do índice |

## 2. Fronteiras de confiança

```
Cliente ──X-API-Key──► FastAPI ──► ProcessPayment ──► Gateway (fake)
                          │              │
                          │              ├──► memória (pagamento)
                          │              ├──► métricas (agregadas)
                          │              └──► log JSON (PII redigida)
                          │
                          ├──► /metrics (mesma X-API-Key)
                          └──► tracer ──► OTel collector (quando configurado)

stdout ──► coletor de logs ──► índice (ACL + retenção definidos fora do app)
```

- **Entrada HTTP** é hostil: chave, limites, JSON estrito, `extra=forbid`, token opaco.
- **Log/índice** é uma fronteira de dados: mesmo mascarado, e-mail é dado pessoal.
- **Tracing** é uma fronteira de saída: atributos devem ser de negócio, nunca PII.
- **Segredo de API** não pode aparecer em log, span ou mensagem de erro.

## 3. Controles por arquivo

| Controle | Arquivo |
|---|---|
| API key em tempo constante | `interfaces/api.py` (`require_api_key`) |
| `/health` público, `/metrics` e `/v1` protegidos | `interfaces/api.py` |
| Rotação obrigatória em produção | `config.py` (`_production_requires_rotated_key`) |
| PII redigida em logs | `domain/privacy.py`, `infrastructure/logging.py` |
| PAN recusado | `domain/privacy.py` (`ensure_tokenized_card`) |
| E-mail mascarado | `domain/privacy.py` (`mask_email`) |
| 422 sem eco de valor | `interfaces/api.py` (`RequestValidationError`) |
| 500 genérico | `interfaces/api.py` (`Exception`) |
| Headers de segurança | `interfaces/api.py` |
| Cardinalidade limitada | `interfaces/api.py`, `infrastructure/metrics.py` |
| Tracing que não derruba | `infrastructure/tracing.py` |
| Container non-root | `Dockerfile` |

## 4. Segredos

- `LOJA01_OTEL_API_KEY` vem do ambiente; `.env` no `.gitignore`; `.env.example` só
  com valor falso.
- Em produção, a chave padrão é recusada na inicialização (fail fast).
- O valor da chave nunca é logado, devolvido ou incluído em span.
- Para múltiplos serviços, evoluir para uma chave por serviço com escopo e rotação.

## 5. Ameaças residuais

- **Chave única e estática**: vazou, vale para tudo até rotação. Mitigar com secret
  manager, rotação e escopo por serviço.
- **Sem rate limit**: brute force de chave e abuso de volume dependem do gateway/proxy.
- **Índice de log**: a redação é na origem, mas um `print()` fora do logger pode escapar.
  Proibir `print`/stdout cru no code review e no lint; monitorar DLP no coletor.
- **Tracer**: atributos são escolhidos pelo código; um `span.set_attribute("payload",
  body)` futuro vazaria PII. Revisar atributos e manter um teste que falha se PII
  aparecer no log (não dá para testar todo span, então é controle de review).
- **Métricas**: labels são controlados, mas qualquer label novo com valor livre
  (`payment_id`, e-mail) explode cardinalidade e vira risco de custo/DoS.
- **Memória**: reinício perde dados; não é fonte de verdade.

## 6. Não objetivo

- Não é um SIEM, um DLP ou uma plataforma de logs.
- Não implementa emissão/rotação de API key.
- Não processa cartão (PCI DSS); o PAN é explicitamente recusado.
- Não define retenção de log; a plataforma precisa definir.
