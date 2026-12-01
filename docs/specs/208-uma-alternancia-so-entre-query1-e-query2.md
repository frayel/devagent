---
id: 208
titulo: Uma alternância só entre query1 e query2 do Yahoo
status: ready
esforco: P
gaveta: saúde técnica
aceite: tests/test_aceite_208.py
origem: Rate limit sem travar o loop
revisada: 2026-12-01
---

## Problema
"Quanto a rodada espera à toa no Yahoo?" A regra de 1 pedido a cada 2 s por domínio (`PRODUTO.md`, seção 5; `MIN_DELAY` em `app/collectors/utils.py`) faz cada domínio do Yahoo aguentar no máximo 30 pedidos por minuto. Para dividir a carga, o sistema alterna entre `query1.finance.yahoo.com` e `query2.finance.yahoo.com`. Só que alterna **duas vezes**, e as duas alternâncias se anulam:

1. Oito coletores escolhem o subdomínio pelo índice do ticker (`"query1" if i % 2 == 0 else "query2"`): `esforco_resultado`, `falso_rompimento`, `fator_peso_pesado`, `mare` (`buscar_cesta`), `radar_absorcao_cruzada`, `radar_divergencia_volume`, `radar_liquidez_abertura` e `scanner_capitulacao`.
2. `fetch_with_retry` e `async_fetch_with_retry` alternam de novo por um contador global (`_request_counter`, `app/collectors/utils.py:59-63` e `153-157`): toda URL com `query1` incrementa o contador e, quando ele é ímpar, vira `query2`. URL que já chega com `query2` passa direto.

Medido na `main` de 01/12/2026 (`c8eb16b`), lendo o código. Exemplo de ponta a ponta, com as 30 ações de `TICKERS` num coletor do item 1 e o contador começando par:

- índices ímpares (15 tickers) → o coletor escreve `query2` → o contador não mexe → **15 em `query2`**;
- índices pares (15 tickers) → o coletor escreve `query1` → o contador alterna (0 → `query1`, 1 → `query2`, 2 → `query1`, ...) → **8 em `query1` e 7 em `query2`**;
- total: **8 em `query1` e 22 em `query2`** (7 e 23 com o contador começando ímpar).

Com 2 s por pedido no domínio mais cheio: 22 × 2 s ≈ **44 s** de espera serial em `query2`, contra 15 × 2 s = **30 s** com 15 e 15. São ~14 s a menos por coletor desses, quando o Yahoo é quem responde.

Há mais dois defeitos no mesmo lugar:

- **O contador anda mesmo quando o Yahoo não é chamado.** A troca de subdomínio acontece antes de `mt5.interceptar(url)`. Em produção o MetaTrader 5 atende as URLs de gráfico do Yahoo (`/sistema` de 22/11: "Yahoo Finance reserva · sem chamada"), mas cada uma dessas respostas do MT5 ainda gira o contador. Quando o MT5 falha e o Yahoo vira reserva, a divisão entre os dois domínios depende de quantas respostas do MT5 vieram antes.
- **Estado global sem trava.** `_request_counter` e `_last_request_time` são lidos e escritos sem trava por várias threads (a coleta de `coletar_tudo` e a das opiniões). Duas threads podem ler o mesmo `last_time` de um domínio e pedir ao mesmo tempo, quebrando a regra dos 2 s que a seção 5 do `PRODUTO.md` manda respeitar.

## Comportamento esperado
Nada muda na tela nem em `/api/snapshot`. Muda o caminho dos pedidos:

1. **Uma alternância só, no lugar central.** Os oito coletores do *Problema* passam a montar sempre a URL com `query1`. Quem escolhe o subdomínio é só `fetch_with_retry` e `async_fetch_with_retry`, pelo contador global. Nenhum arquivo de `app/collectors/` além de `utils.py` escolhe subdomínio do Yahoo pelo índice.
2. **O contador conta só pedido que vai ao Yahoo.** A troca de `query1` por `query2` acontece depois de `mt5.interceptar(url)` devolver `None`, ou seja, só quando o pedido vai mesmo para o Yahoo. A resposta montada pelo MT5 não gira o contador. (`mt5.interceptar` e `mt5.resposta_para` reconhecem as duas URLs, pois testam `"finance.yahoo.com" in url`; a ordem nova não muda o que o MT5 responde.)
3. **Trava no estado global.** Um `threading.Lock` do módulo protege a leitura e o incremento de `_request_counter`. Um `threading.Lock` protege a leitura e a escrita de `_last_request_time` em `_enforce_rate_limit`: dentro da trava, a função reserva o próximo horário livre do domínio (`max(agora, último + MIN_DELAY)`), grava esse horário e só depois, fora da trava, dorme até ele. `time.sleep` só é chamado quando a espera (`reserva − agora`) é maior que zero: o primeiro pedido de um domínio, ou um pedido 2 s ou mais depois do anterior, não dorme. Assim duas threads no mesmo domínio saem com pelo menos `MIN_DELAY` entre si, e a trava não fica presa durante o sono. A mesma função serve também ao servidor MT5 (`mt5.py`, chamada com o domínio dele) e ao `/sistema` (`api.github.com`, `api.render.com`); para eles o comportamento por domínio é o mesmo de hoje.
4. `MIN_DELAY` continua 2,0 s e o `time.sleep` continua sendo o sono (ver *Fora do escopo*).

## Fontes de dados
As mesmas de hoje: `query1.finance.yahoo.com` e `query2.finance.yahoo.com` (`/v8/finance/chart` e `/v8/finance/spark`), atrás do MetaTrader 5 (`mt5.interceptar`). Plano B inalterado: se o MT5 falhar, o pedido segue ao Yahoo; se o Yahoo falhar, o coletor registra a falha em `registro_fontes` como hoje.

## Cálculos
- Escolha do subdomínio, para cada pedido ao Yahoo cuja URL tem `query1`: `n = _request_counter` (lido e incrementado dentro da trava); se `n` é ímpar, troca por `query2`. URL com `query2` escrito à mão (`ibovespa`, `clima_global`, `coesao`, ...) segue como está e não gira o contador.
- Exemplo: 30 pedidos seguidos com `query1`, contador começando em 0 e nenhuma outra thread → índices 0, 2, ..., 28 em `query1` (15) e 1, 3, ..., 29 em `query2` (15). Começando em 1: os mesmos 15 e 15, trocados.
- Reserva em `_enforce_rate_limit`: com `MIN_DELAY = 2,0`, último pedido do domínio em `t = 10,0` e agora `t = 10,5`, a reserva é `12,0`, gravada em `_last_request_time`, e a função dorme 1,5 s. Uma segunda thread que chega em `t = 10,6` reserva `14,0` e dorme 3,4 s.

## Critérios de aceite
Em `tests/test_aceite_208.py`, com `devagent.aceite.exigir_spec_done("208")`, sem internet (respx ou cliente falso) e com o sono substituído por um relógio falso:

- [ ] **15 e 15.** Com o contador zerado, 30 chamadas de `fetch_with_retry` para URLs de `query1` (Yahoo mockado, MT5 não configurado) chegam 15 em `query1` e 15 em `query2`. O mesmo para `async_fetch_with_retry`.
- [ ] **Um coletor, 15 e 15.** Rodando um coletor do item 1 (por exemplo `falso_rompimento.fetch_yfinance`) com as 30 ações de `TICKERS` contra o Yahoo mockado, os pedidos se dividem 15 e 15 entre os dois domínios (hoje, 8 e 22).
- [ ] **Sem alternância local.** Nenhum arquivo de `app/collectors/` fora de `utils.py` contém o padrão `"query1" if` nem `"query2" if` (busca no texto dos arquivos).
- [ ] **O MT5 não gira o contador.** Com `mt5.interceptar` devolvendo resposta, 10 chamadas de `fetch_with_retry` deixam `_request_counter` igual ao valor de antes.
- [ ] **Duas threads respeitam os 2 s.** Com relógio falso, duas threads chamando `_enforce_rate_limit("exemplo.com")` ao mesmo tempo terminam com horários reservados separados por pelo menos `MIN_DELAY`.
- [ ] **Uma thread, mesma espera de hoje.** Com relógio falso: primeiro pedido ao domínio em `t = 10,0` não dorme; segundo em `t = 11,0` dorme 1,0 s. Pedido em `t = 13,0` depois de um em `t = 10,0` não dorme.
- [ ] `tests/test_collectors_utils.py` continua passando sem mudar o que afirma (segundo pedido 1 s depois do primeiro dorme 1,0 s; 404 sem retry não dorme nenhuma vez). Hoje `test_rate_limiting_delay` alimenta `time.time` com a sequência `[10.0, 10.0, 11.0, 12.0]`, que acompanha as chamadas da implementação atual; se a reserva chamar `time.time` menos vezes, só essa sequência do mock pode mudar, e o PR diz como.
- [ ] Os testes existentes dos oito coletores passam sem mudar a expectativa de dados. Só pode mudar o mock de subdomínio de um teste que fixava `query2` para um índice ímpar; se mudar, o PR diz qual.

## Invariantes de produção
- `/api/snapshot` tem as mesmas chaves e formas de antes; os oito radares continuam com dados quando o MT5 ou o Yahoo responde.
- No `/sistema`, a linha do Yahoo Finance segue "reserva · sem chamada" enquanto o MT5 atende tudo: a mudança não cria pedido novo ao Yahoo.
- A duração da rodada no `/sistema` (`tempos`, spec 162) não cresce depois do merge.

## Fora do escopo
- **`asyncio.sleep` no caminho assíncrono.** `async_fetch_with_retry` continua chamando `_enforce_rate_limit`, que usa `time.sleep` dentro da corrotina e serializa as tarefas do laço do `scanner_capitulacao`. Trocar por uma versão assíncrona com trava por domínio fica no item "Rate limit sem travar o loop" do backlog; `mt5.interceptar` também faz `httpx.get` síncrono dentro da corrotina, e a troca precisa tratar os dois juntos.
- **Pausa própria para o servidor MT5** (item "A pausa de 2 s vale para o nosso servidor MT5?" do backlog): muda uma regra do `PRODUTO.md` e pede ADR.
- Os coletores que escrevem `query2` à mão numa URL fixa (`ibovespa`, `clima_global`, `coesao`, `forca_relativa`, `atrasadas_rally`, `escudo_quedas`, `divergencia_ibov_dolar`, `concentracao`, `mare` no `^BVSP`) e o fallback de `radar_anomalia_fechamento` (tenta `query1` e, se falhar, `query2`) ficam como estão.
- Nenhuma mudança de `MIN_DELAY`, de retry, de timeout ou de `USER_AGENT`.
