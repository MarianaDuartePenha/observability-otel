# Resposta a Incidentes — observability-otel

Plano para o incidente clássico deste serviço: **CPF em log**. Vale também para e-mail
completo, cartão ou chave de API expostos em log, métrica ou trace.

## 1. Classificação

| Severidade | Critério |
|---|---|
| **S1** | CPF/cartão/chave de API completos no índice de logs, com acesso de terceiros confirmado |
| **S2** | CPF/cartão completos no índice, acesso não confirmado, ou e-mail completo associado a valor |
| **S3** | Campo sensível em log de baixo acesso, sem PII completa |
| **S4** | Tentativa bloqueada pelo `redact_pii`, sem dado real |

## 2. Detecção

Sinais:

- Alerta de DLP no coletor: regex de CPF (`\d{3}\.?\d{3}\.?\d{3}-?\d{2}`) em `message`.
- Alerta de DLP para cartão (13–19 dígitos) ou e-mail sem `***`.
- Reclamação de cliente citando dado que só existiria em log.
- Code review flagrando `print()` ou `logger.info(body)` fora do `JsonLogger`.

Consulta no Loki (produção):

```logql
{app="loja01-payments"} |~ "\\d{3}\\.?\\d{3}\\.?\\d{3}-?\\d{2}"
```

Consulta no Elastic/OpenSearch:

```
message:/[0-9]{3}\.?[0-9]{3}\.?[0-9]{3}-?[0-9]{2}/
```

Consulta de e-mail não mascarado:

```logql
{app="loja01-payments"} |~ "[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+" != "***@"
```

Consulta local no repositório (prova de regressão):

```bash
pytest tests/unit/test_logging.py -q
```

## 3. Contenção (primeiros 15 minutos)

1. **Restringir o índice**: revogar acesso de quem não é do incidente e bloquear
   consultas amplas; não apagar nada.
2. **Pausar o pipeline de log** do serviço afetado, se o vazamento for contínuo (feature
   flag no coletor), mantendo `/health` e pagamentos funcionando.
3. **Exportar** as linhas afetadas para um bucket imutável (Object Lock) antes de
   qualquer expurgo.
4. **Revogar** a chave de API se ela também apareceu no log; rotacionar
   `LOJA01_OTEL_API_KEY`.
5. Se o CPF estiver em métrica/trace, desabilitar o label/atributo e reiniciar o serviço.

## 4. Erradicação e recuperação

- Localizar o caminho que escapou do logger (ex.: `logger.info("gateway falhou: %s",
  detail)` com CPF do erro do adquirente).
- Centralizar: todo log passa por `JsonLogger`, que aplica `redact_pii` recursivo.
- Proibir `print()` e `logging.getLogger(...).info(body)` no code review; opcionalmente
  um lint customizado no CI.
- Adicionar teste de regressão com o formato exato que vazou.
- Expurgar as linhas afetadas do índice **depois** da cópia forense, conforme a política
  de retenção.
- Confirmar com a consulta de detecção que não há mais ocorrências.

## 5. Evidências e forense

- Exportar as linhas afetadas + metadados (`ts`, `event`, `request_id`, `payment_id`).
- Calcular `sha256sum` de cada arquivo e registrar no checklist.
- Guardar: nº de linhas, janela temporal, campos expostos, quem tinha acesso ao índice,
  se houve exportação por terceiros.
- Nunca colar CPF em ticket/chat; referenciar por `payment_id`/`request_id`.

## 6. Notificação (LGPD art. 48)

| Conteúdo | ANPD | Titulares |
|---|---|---|
| CPF completo + nome/e-mail | Sim | Sim |
| CPF completo isolado, acesso restrito | Avaliar com DPO | Avaliar |
| E-mail mascarado + valor | Avaliar (risco baixo) | Avaliar |
| Só `payment_id`/valores | Não | Não |

- Prazo: **até 3 dias úteis** a partir do conhecimento (Resolução CD/ANPD nº 15/2024).
- Quem decide: controlador, com orientação do DPO (`dpo@loja01.example`).
- Registrar a decisão e a justificativa mesmo quando não houver comunicação.

## 7. Comunicação

> Assunto: Comunicado de segurança — loja_01
>
> Prezado(a) cliente, em 07/12/2026 identificamos que um identificador pessoal foi
> gravado incorretamente em nosso registro interno de diagnóstico. Corrigimos o
> mascaramento, restringimos o acesso, eliminamos os registros afetados e ampliamos os
> testes. Não solicitamos senha, código ou pagamento por e-mail. Dúvidas:
> privacidade@loja01.example. DPO: dpo@loja01.example.

## 8. Pós-incidente

- RCA sem culpa em até 5 dias úteis.
- Ações: DLP permanente no coletor, proibição de log cru, teste de regressão, revisão de
  atributos de span e labels de métrica, menor privilégio no índice.
- Métricas: MTTD, MTTR, nº de linhas/registros afetados, recorrência.

## 9. Exemplo narrado (loja_01)

**T+0 — detecção (07/12/2026, 09:12 UTC).** O alerta `pii_in_logs` dispara: a consulta
`{app="loja01-payments"} |~ "\\d{3}\\.?\\d{3}\\.?\\d{3}-?\\d{2}"` retorna **12.480
linhas** nas últimas 4 horas. Todas têm o mesmo formato:

```json
{"level":"info","event":"gateway.error","detail":"timeout ao validar cpf 123.456.789-09"}
```

**T+4min — contenção.** O acesso ao índice é restringido a três pessoas do incidente; o
pipeline de log do serviço é pausado no coletor; as linhas afetadas são exportadas para
um bucket com Object Lock. Nada é apagado. A chave de API não aparece nas linhas, então
não é rotacionada.

**T+18min — escopo.** A janela é de 4 horas; o campo exposto é **CPF completo** dentro de
`detail`, mais `payment_id`. Não há nome, endereço nem cartão. O índice tem retenção de
30 dias e era acessível por 11 pessoas (plataforma + suporte). Não há evidência de
exportação em massa nos logs de auditoria do índice. **Severidade S2.**

**T+35min — causa raiz provisória.** Um caminho de tratamento de erro do gateway monta
`detail` com `str(exc)` e loga com `logger.info("gateway.error", detail=...)`. O CPF vem
do próprio erro do adquirente (que devolve o documento mascarado de forma inconsistente).
O `JsonLogger` deveria ter redigido; a investigação mostra que esse caminho usava
`logging.getLogger("loja01").info(...)` direto, fora do `JsonLogger`, e por isso não
passou pelo `redact_pii`.

**T+50min — erradicação.** O caminho é alterado para usar `JsonLogger`; todo log de
gateway passa a mandar só `reason` (enum), nunca `str(exc)`. Um teste novo,
`test_gateway_error_never_logs_cpf`, falha se `detail` contiver 11 dígitos. As 12.480
linhas são expurgadas do índice após a cópia forense; a consulta de detecção volta a
retornar zero.

**T+2h — notificação.** Como há **CPF completo** associado a `payment_id` e o índice era
acessível por 11 pessoas, o DPO decide comunicar a **ANPD** e os titulares em até 3 dias
úteis, com o texto do §7. As evidências (export com hash, contagem por hora, lista de
acessos) entram no registro do incidente.

**T+5 dias — RCA.** Causa raiz: um log fora do logger estruturado escapou da redação. A
ação estrutural é impedir log cru: revisão de código, lint no CI e um teste que percorre
o fluxo de erro do gateway. Métricas do incidente: MTTD 0 min (alerta), MTTR 50 min,
12.480 linhas, 4 horas de janela, 0 evidências de exfiltração.
