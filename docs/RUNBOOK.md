# Runbook — loja_01 payments (observabilidade)

## 1. SLOs

| SLI | SLO | Janela |
|---|---|---|
| Disponibilidade de `POST /v1/payments` (não-5xx) | 99,9% | 30 dias |
| Latência p95 do pagamento | < 300 ms | 30 dias |
| Taxa de erro 5xx | < 1% | 1 hora |
| Cobertura de trace nas requisições de pagamento | > 95% | 7 dias |

## 2. Alertas

| Alerta | Condição | Ação inicial |
|---|---|---|
| `payments_5xx_high` | 5xx > 1% por 5 min | ver §4; checar log `http.request` com status 500 |
| `payments_p95_latency` | p95 > 300 ms por 10 min | comparar com latência do gateway; checar span mais lento |
| `payments_declined_spike` | `declined` > 20% por 10 min | checar adquirente e tentativa de carding (só tokens) |
| `payments_no_traffic` | 0 requisições por 10 min em horário comercial | checar deploy, DNS, LB |
| `pii_in_logs` | regex de CPF/cartão em log | abrir `docs/INCIDENT_RESPONSE.md` imediatamente |
| `metrics_scrape_failing` | Prometheus não consegue `/metrics` | checar API key e `/health` |

## 3. Consultas rápidas

Taxa de erro por rota (PromQL):

```promql
sum by (route) (rate(loja01_http_requests_total{status=~"5.."}[5m]))
/
sum by (route) (rate(loja01_http_requests_total[5m]))
```

p95 de latência HTTP:

```promql
histogram_quantile(
  0.95,
  sum by (le, route) (rate(loja01_http_request_duration_seconds_bucket[5m]))
)
```

Funil de pagamento:

```promql
sum by (status) (rate(loja01_payments_total[5m]))
```

Logs de erro de uma requisição (Loki):

```logql
{app="loja01-payments"} | json | request_id="<id>" | line_format "{{.event}} {{.status}} {{.duration_ms}}ms"
```

## 4. Triagem por correlação

1. **Sintoma**: alerta de 5xx ou latência.
2. **Métrica**: identifique `route` e `status` em `loja01_http_requests_total`; veja o
   histograma de latência.
3. **Log**: filtre por `route` e janela; pegue o `request_id` de uma requisição ruim.
4. **Trace**: busque o span `payment.process` pelo `request_id`/`payment_id`; veja se o
   tempo está no gateway ou no repositório.
5. **Negócio**: confira `loja01_payments_total{status="declined"}` — recusa alta pode ser
   adquirente, não bug.

O `request_id` é gerado/validado no middleware e devolvido no header `X-Request-ID`. O
`payment_id` aparece no log `payment.processed` e no span. Com os dois, você liga
resposta HTTP → log → trace → métrica.

## 5. Falhas comuns

| Sintoma | Causa provável | Correção |
|---|---|---|
| 401 em `/metrics` | API key ausente/errada no scrape | conferir `LOJA01_OTEL_API_KEY` |
| 401 em `/v1/payments` | cliente sem `X-API-Key` | orientar cliente; conferir proxy que remove header |
| 422 em todos os pagamentos | payload antigo sem `card_token` ou com PAN | cliente deve tokenizar; PAN é proibido |
| 500 após deploy | variável de ambiente faltando | `kubectl logs`/`docker logs`; validar startup |
| métricas sem série nova | label/rota nova | conferir se a rota é template; não usar id como label |
| trace ausente | `TRACING_ENABLED=false` ou sem SDK/collector | conferir config e exportador |

## 6. Segurança operacional

- Nunca copie payload de cliente para ticket; use `payment_id`/`request_id`.
- Ao investigar, prefira logs já mascarados; se precisar de dado bruto, siga o processo
  de acesso excepcional e registre.
- Não aumente cardinalidade de métrica para depurar (nada de label com id/e-mail).
- Não desligue a redação de log para "ver o que chegou". Se precisar reproduzir, use um
  ambiente isolado com dados sintéticos.
- Rotação de chave: atualize o secret, reinicie, confirme `/metrics` e `/v1` com a chave
  nova e remova a antiga.

## 7. Capacidade

- O serviço é stateless (repositório em memória no laboratório); escala horizontal
  exigirá storage compartilhado e scrape por instância.
- Histogramas usam buckets de 5 ms a 2,5 s; revisar se o p95 sair da faixa.
- Métricas por registry são locais; agregar no Prometheus, não no processo.
