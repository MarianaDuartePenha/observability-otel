# Política de Segurança — observability-otel

## Versões suportadas

| Versão | Suporte |
|--------|---------|
| 1.0.x  | ✅       |

## Como reportar uma vulnerabilidade

- Canal: `security@loja01.example` (fictício, deste portfólio).
- Confirmação de recebimento em até **2 dias úteis**.
- Correção de falha crítica em até **7 dias**; demais em até **30 dias**.
- Disclosure coordenada em **90 dias** ou antes, por acordo.
- Não abra issue pública com detalhe explorável.

## Modelo de ameaças (STRIDE)

| Ameaça | Cenário neste serviço | Controle | Onde está |
|---|---|---|---|
| Spoofing | Chamar `/v1/payments` ou `/metrics` sem chave | `X-API-Key` obrigatória, comparação em tempo constante | `interfaces/api.py` |
| Tampering | Enviar `internal_cost_cents` ou outro campo | `extra="forbid"` → 422 só com nome do campo | `interfaces/api.py` |
| Tampering | Enviar PAN em texto claro no lugar do token | `ensure_tokenized_card` recusa 13–19 dígitos | `domain/privacy.py` |
| Repudiation | Negar que um pagamento foi processado | `X-Request-ID` validado/propagado + log JSON + span | `interfaces/api.py`, `infrastructure/logging.py` |
| Information disclosure | CPF, e-mail ou cartão no log | `redact_pii` recursivo em todo campo do log | `domain/privacy.py`, `infrastructure/logging.py` |
| Information disclosure | CPF/e-mail no corpo da resposta | e-mail mascarado; 422 não ecoa valor | `application/use_cases.py`, `interfaces/api.py` |
| Information disclosure | Stack trace ou mensagem interna em 500 | handler genérico `internal_error` | `interfaces/api.py` |
| Denial of service | Corpo gigante ou token gigante | limites de campo Pydantic (`max_length`) | `interfaces/api.py` |
| Elevation of privilege | Ler `/metrics` para descobrir tráfego | `/metrics` também exige chave | `interfaces/api.py` |
| Observabilidade virar risco | Tracer quebrado derruba pagamento | adaptador engole erro do span | `infrastructure/tracing.py` |

## Controles implementados

- [x] API key obrigatória em `/metrics` e `/v1/*`; `/health` público — `interfaces/api.py`
- [x] Comparação de segredo em tempo constante — `interfaces/api.py`
- [x] Produção recusa a chave padrão — `config.py`
- [x] PII redigida em strings, dicionários, listas e mensagens de erro — `infrastructure/logging.py`
- [x] PAN em texto claro recusado antes de qualquer efeito — `domain/privacy.py`
- [x] E-mail mascarado no domínio — `domain/privacy.py`
- [x] 422 sem ecoar o valor enviado — `interfaces/api.py`
- [x] 500 sem stack/mensagem interna — `interfaces/api.py`
- [x] Headers de segurança em toda resposta — `interfaces/api.py`
- [x] Docs/OpenAPI desligados — `interfaces/api.py`
- [x] Cardinalidade de métrica limitada (rota-template, `__unmatched__`) — `interfaces/api.py`
- [x] Container Docker non-root, multi-stage — `Dockerfile`
- [x] `ruff`, `mypy`, `pytest`, `bandit`, `pip-audit` e Trivy no CI — `.github/workflows/ci.yml`

## Dados tratados

| Dado | Classificação | Onde | Retenção |
|---|---|---|---|
| `payment_id` | Interno | memória do processo | enquanto o processo viver (didático) |
| `amount_cents`, `status` | Interno/financeiro | memória, métricas, logs | métricas agregadas; log conforme política |
| `customer_email_masked` | Pessoal (mascarado) | memória, log | junto ao pagamento/log |
| `card_token` | Credencial de pagamento | **não persistido** | usado só na autorização |
| CPF | Pessoal | **não recebido nem persistido** | — |
| PAN/CVV | Dado de cartão | **nunca aceito** | — |
| `X-API-Key` | Segredo | header | não logada |

O log de pagamento contém `payment_id`, `status`, `amount_cents` e e-mail **mascarado**.
Nenhum payload bruto, CPF, cartão ou chave é logado.

## Limites conhecidos

- O repositório em memória é didático; produção usa banco com criptografia e retenção
  definida.
- A API key é única e estática; em produção, preferir emissão por serviço, rotação e
  escopos (ou mTLS entre serviços internos).
- Não há rate limit por cliente neste serviço; colocar no gateway/proxy.
- O `OtelTracer` depende de um SDK/exportador configurado no processo; sem SDK ele vira
  no-op. Não há amostragem configurada aqui.
- Logs JSON vão para stdout; a retenção e o controle de acesso dependem da plataforma
  (Loki/CloudWatch), que precisa de política própria.
- Métricas por registry são locais ao processo; múltiplas réplicas exigem scrape por
  instância e agregação no Prometheus.

## Verificação local

```bash
pip install -e ".[dev]"
ruff check src tests
mypy src
bandit -r src -ll
pip-audit
pytest
```

O job `quality` do CI roda tudo acima; o job `docker` constrói a imagem e a escaneia com
Trivy (falha em HIGH/CRITICAL).
