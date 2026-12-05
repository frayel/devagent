# ADR 010 · Pausa própria para o servidor MT5 do projeto

- **Data:** 2026-12-05 · **Status:** aceita
- **Origem:** spec 209

## Contexto

A regra de coleta do `PRODUTO.md` (seção 5) limita a 1 requisição a cada 2 s por domínio (`MIN_DELAY` em `app/collectors/utils.py`), para não sobrecarregar site de terceiros. O MetaTrader 5, porém, é o terminal do dono do projeto, exposto pela mt5api em `MT5_API_URL`, e só atende este painel. Mesmo assim pagava os mesmos 2 s: em 02/12/2026 o `highlights`, que faz a única chamada a `/rates/from-pos` de cada uma das 30 ações da rodada, levou 60 s, quase todos de espera (29 × 2 s).

## Decisão

1. O servidor MT5 do projeto tem pausa própria de 0,5 s entre pedidos (`INTERVALO` em `app/collectors/mt5.py`), passada a `_enforce_rate_limit(dominio, intervalo)`.
2. Todas as fontes de terceiros (Yahoo Finance, inclusive quando substitui o MT5, feeds, GitHub, Render) continuam com 2 s: elas não passam o parâmetro e usam `MIN_DELAY`.
3. A pausa continua serial por domínio; o MT5 não recebe pedidos simultâneos. O intervalo é constante no código, sem variável de ambiente: mudá-lo pede PR com ADR.

## Consequências

- A espera do `highlights` com o MT5 atendendo as 30 ações cai de 58 s para 14,5 s; o número de chamadas ao MT5 não muda (o cache decide quando chamar).
- Se a mt5api passar a recusar pedidos nesse ritmo, as pausas de falha (`PAUSA_APOS_FALHA`, `PAUSA_SIMBOLO`) e a volta ao Yahoo continuam valendo, e o item *MetaTrader 5* da `/sistema` mostra as falhas.
