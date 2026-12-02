---
id: 209
titulo: O servidor MT5 do projeto com pausa própria entre pedidos
status: ready
esforco: P
gaveta: saúde técnica
aceite: tests/test_aceite_209.py
origem: A pausa de 2 s vale para o nosso servidor MT5?
revisada: 2026-12-02
---

## Problema
"Quanto da rodada é espera no nosso próprio servidor?" A regra de 1 pedido a cada 2 s por domínio (`PRODUTO.md`, seção 5; `MIN_DELAY = 2.0` em `app/collectors/utils.py`) existe para não sobrecarregar site de terceiros. Mas `mt5._baixar_barras` (`app/collectors/mt5.py`, logo antes do `httpx.get` de `/rates/from-pos`) chama `_enforce_rate_limit(_get_domain(url))` com o domínio do `MT5_API_URL`, e por isso o MetaTrader 5, que é o terminal do dono do projeto exposto pela mt5api (`docs/context/fontes-de-dados.md`), paga a mesma espera de 2 s que o Yahoo.

Medido no `/api/sistema` de produção em 02/12/2026 às 06h10 UTC (versão `1e773f7`), item *Duração da coleta*: **rodada das 01h39 em 2,8 min; mais lentos: `highlights` 60 s**, `radar_exaustao_alta` 22 s. Item *MetaTrader 5*: **30 de 30 chamadas ok**; item *Yahoo Finance*: "reserva · sem chamada: o MetaTrader 5 respondeu".

Por que é o `highlights` quem paga: em `_coletar` (`app/agendador.py`) ele é o segundo coletor da rodada, depois do `ibovespa`, e pede as 30 ações de `TICKERS` em dois `spark` de 15 símbolos; `mt5.resposta_para` monta cada `spark` com uma chamada a `/rates/from-pos` por símbolo. O MT5 guarda as barras em cache por 5 min (diárias, `TTL_DIARIO`) e 2 min (intradiárias), então o `highlights` faz a única chamada de cada símbolo e os coletores seguintes leem o cache. Exemplo de ponta a ponta, com as 30 ações e o MT5 respondendo:

- 30 chamadas a `/rates/from-pos`, uma por ação, todas no mesmo domínio do `MT5_API_URL`;
- `_enforce_rate_limit` faz cada uma esperar até 2,0 s depois da anterior: 29 intervalos × 2,0 s = **58 s** de espera, mais a latência da primeira, ≈ **60 s** (o número medido);
- com 0,5 s entre pedidos: 29 × 0,5 s = **14,5 s** se a mt5api responde em menos de 0,5 s; se a resposta demora mais que a pausa, o tempo passa a ser a soma das latências, e a pausa deixa de contar.

São até 58 − 14,5 = **43,5 s** a menos por rodada, ~26% dos 2,8 min (168 s), só no `highlights`. A pausa da mt5api não protege nenhum terceiro: o terminal é do projeto e responde a um único cliente, este painel.

## Comportamento esperado
Nada muda na tela nem em `/api/snapshot`. Muda a espera entre pedidos ao servidor MT5:

1. **Pausa própria para o MT5.** `app/collectors/mt5.py` ganha a constante de módulo `INTERVALO = 0.5` (segundos), com um comentário que cita o ADR novo. `_baixar_barras` passa essa pausa à função de rate limit, em vez de herdar `MIN_DELAY`. A constante é lida no momento da chamada (atributo do módulo `mt5`), para os testes poderem zerá-la com `monkeypatch.setattr(mt5, "INTERVALO", 0.0)`.
2. **Um parâmetro, não uma segunda função.** `_enforce_rate_limit` (`app/collectors/utils.py`) ganha o parâmetro `intervalo: float | None = None`; `None` quer dizer `MIN_DELAY`, lido no momento da chamada como hoje (os testes que zeram `utils.MIN_DELAY` continuam funcionando). Todos os outros chamadores (`fetch_with_retry`, `async_fetch_with_retry`, `app/collectors/sistema.py`) não passam o parâmetro e seguem com 2 s. Depois da spec 208, a reserva do próximo horário livre do domínio usa `intervalo` no lugar de `MIN_DELAY`; antes dela, a comparação `elapsed < intervalo` faz o mesmo.
3. **Yahoo, GitHub e Render seguem com 2 s.** Pedido do Yahoo, inclusive o que segue ao Yahoo depois de uma falha do MT5, não é afetado: ele passa por `fetch_with_retry`, que usa `MIN_DELAY`.
4. **A regra escrita muda junto.** Um ADR novo em `docs/decisions/` (o próximo número livre, hoje `010`) registra a exceção: o limite de 1 pedido a cada 2 s por domínio vale para fontes de terceiros; o servidor MT5 do projeto tem pausa própria de 0,5 s, com o número desta spec como motivo. O `PRODUTO.md` (seção 5, linha do "No máximo 1 requisição a cada 2 segundos por domínio") e `docs/context/fontes-de-dados.md` (item *Limites* do MetaTrader 5, hoje "1 requisição a cada 2 s, como as demais fontes") passam a citar a exceção e o ADR. O índice de ADRs do `PRODUTO.md` (linha de `docs/decisions/`) ganha a entrada.

## Fontes de dados
As mesmas de hoje: mt5api (`GET {MT5_API_URL}/rates/from-pos`) como preferencial e Yahoo Finance como reserva. Plano B inalterado: se o MT5 falhar (rede, chave, 503 de um símbolo), as pausas de 5 min (`PAUSA_APOS_FALHA`, `PAUSA_SIMBOLO`) e a volta ao Yahoo funcionam como hoje. A pausa menor não aumenta o número de chamadas ao MT5 (o cache continua decidindo quando chamar), só o ritmo.

## Cálculos
- Espera antes de um pedido ao domínio `d` com intervalo `i`: `max(0, último(d) + i − agora)`.
- Exemplo com `i = 0,5`: último pedido ao MT5 em `t = 10,0`, novo pedido em `t = 10,2` → dorme 0,3 s. Novo pedido em `t = 10,6` → não dorme.
- Exemplo com o Yahoo no mesmo instante: último pedido a `query1.finance.yahoo.com` em `t = 10,0`, novo em `t = 10,2` → dorme 1,8 s (`MIN_DELAY = 2,0`). Os domínios são independentes, como hoje.
- Tempo de espera do `highlights` com o MT5 atendendo as 30 ações e latência desprezível: 29 × 0,5 = 14,5 s (hoje 29 × 2,0 = 58 s).

## Critérios de aceite
Em `tests/test_aceite_209.py`, com `devagent.aceite.exigir_spec_done("209")`, sem internet (respx) e com `time.time`/`time.sleep` substituídos por um relógio falso. Cada teste começa com `utils._last_request_time` vazio (e `utils._request_counter` zerado), para um pedido de outro teste não contar como "anterior":

- [ ] **O MT5 espera 0,5 s.** Com o MT5 configurado (`MT5_API_URL` de teste), duas chamadas seguidas de `mt5._baixar_barras` para símbolos diferentes, a segunda 0,2 s depois da primeira no relógio falso, fazem o sono total ser 0,3 s (hoje seria 1,8 s).
- [ ] **O Yahoo continua com 2 s.** Duas chamadas de `fetch_with_retry` para uma URL de `query2.finance.yahoo.com` (MT5 não configurado, Yahoo mockado), a segunda 0,2 s depois da primeira, fazem o sono total ser 1,8 s. A URL é de `query2` de propósito: duas URLs de `query1` seguidas são divididas entre `query1` e `query2` pelo contador de `fetch_with_retry` (hoje e depois da spec 208), caem em domínios diferentes e não dormiriam, sem provar nada sobre o `MIN_DELAY`.
- [ ] **Domínios independentes.** Um pedido ao MT5 seguido, 0,2 s depois, de um pedido ao Yahoo não dorme (nenhum pedido anterior ao Yahoo).
- [ ] **30 ações, ≤ 15 s de espera.** `highlights.fetch_yfinance` com as 30 ações de `TICKERS`, o MT5 de teste respondendo barras diárias de fixture sem variação acima de `OUTLIER_VARIACAO_DIA` (para não acionar a segunda fonte da spec 135) e cada resposta instantânea no relógio falso, faz 30 chamadas a `/rates/from-pos`, soma no máximo 15 s de sono (hoje 58 s), e o Yahoo mockado não recebe nenhum pedido.
- [ ] **A constante é uma só e é zerável.** `mt5.INTERVALO == 0.5`, e com `monkeypatch.setattr(mt5, "INTERVALO", 0.0)` as mesmas duas chamadas do primeiro critério não dormem.
- [ ] **A regra escrita mudou.** O `PRODUTO.md` e `docs/context/fontes-de-dados.md` citam o número do ADR novo, e o arquivo do ADR existe em `docs/decisions/` (busca no texto dos arquivos).
- [ ] `tests/test_collectors_utils.py`, `tests/test_mt5.py` e `tests/test_mt5_defasagem.py` continuam passando, e nenhuma afirmação dos testes muda. Os testes que ligam o MT5 (`MT5_API_URL`) e zeram só `utils.MIN_DELAY` passam a zerar também `mt5.INTERVALO`, senão cada chamada ao MT5 dorme 0,5 s de verdade: `tests/test_mt5.py` (fixture `mt5_ligado`), `tests/test_mt5_defasagem.py`, `tests/test_concentracao_ordens.py`, `tests/test_aceite_134.py` e `tests/test_aceite_136.py` (medido com `grep -rl "MT5_API_URL" tests` cruzado com `MIN_DELAY` em 02/12/2026).
- [ ] Os testes que trocam `_enforce_rate_limit` por um dublê de um argumento (`lambda dominio: None` em `tests/yahoo_falso.py`, `tests/test_aceite_174a.py`, `tests/test_scanner_capitulacao.py` e `tests/test_sistema.py`) continuam passando. Nenhum deles liga o MT5 hoje; se algum passar a ligar, o dublê precisa aceitar `intervalo` (`lambda dominio, intervalo=None: None`), porque `mt5._baixar_barras` importa a função no momento da chamada e recebe o dublê.

## Invariantes de produção
- No `/sistema`, item *Duração da coleta*: o `highlights` cai para no máximo 40 s numa rodada em que o MetaTrader 5 atende as 30 ações (antes, 60 s em 02/12/2026).
- No `/sistema`, item *MetaTrader 5*: as chamadas continuam todas ok (`N de N`); a pausa menor não produz falha nem pausa de 5 min da fonte.
- No `/sistema`, item *Yahoo Finance*: continua "reserva · sem chamada" enquanto o MT5 atende tudo.
- `/api/snapshot` tem as mesmas chaves e formas de antes.

## Fora do escopo
- **Pedido simultâneo ao MT5** (várias chamadas em paralelo, ou um endpoint de vários símbolos): a pausa continua serial por domínio, só menor.
- **`radar_exaustao_alta` em 22 s:** o tempo dele não vem da pausa do MT5 (o `highlights` já aqueceu o cache das barras diárias); medir de onde vem fica para a issue #1079, que já trata esse radar.
- **`asyncio.sleep` no caminho assíncrono** e o resto do item "Rate limit sem travar o loop" do backlog.
- Nenhuma mudança de `MIN_DELAY`, dos TTLs do cache do MT5, das pausas de falha, de timeout ou de `USER_AGENT`.
- Nenhuma variável de ambiente nova: o intervalo é constante no código, mudado por PR com ADR.
