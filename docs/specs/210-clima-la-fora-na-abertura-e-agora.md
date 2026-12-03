---
id: 210
titulo: O Clima Global diz como estava o humor lá fora na abertura
status: ready
revisada: 2026-12-03
esforco: P
gaveta: capacidade nova
aceite: tests/test_aceite_210.py
origem: O clima lá fora na abertura e agora
---

## Problema
O humor dos Estados Unidos mudou desde que a B3 abriu? O card Clima Global (spec 052) coleta das 7h às 18h15 (janela `pre_abertura` de `app/agendador.py`) e mostra só a última leitura. Quem abre o painel às 14h vê "Defensivo" e não sabe se às 10h já era "Defensivo" (o pregão inteiro andou com o mau humor de fora) ou se era "Neutro" (o humor virou no meio do dia e pode explicar uma virada aqui). O sistema já faz as leituras; só não guarda a primeira.

## Comportamento esperado
- **Gravação.** A cada leitura bem-sucedida do `clima_global`, o payload do snapshot do pregão ganha o campo `abertura`: a primeira leitura do pregão feita às 10h00 BRT ou depois, com `timestamp` (ISO, UTC), `sp500_pct`, `vix_pct` e `status`. Antes das 10h00 BRT, `abertura` fica `null`. A hora que decide é a do `timestamp` da leitura convertido para BRT, não a do relógio do servidor. Depois de preenchido, `abertura` é copiado do snapshot já gravado no mesmo `data_referencia` e nunca é sobrescrito no mesmo pregão. A leitura do snapshot anterior passa a data explicitamente, `ler_snapshot("clima_global", data_referencia)`, com a mesma data que o `gravar_snapshot` vai usar (`app.banco._data_referencia_snapshot` quando o agendador a define, senão a data BRT do `timestamp`); `ler_snapshot` sem data segue `lendo_pregao` e pode ler outro pregão. Continua um snapshot só por pregão (`painel = "clima_global"`, chave `(painel, data_referencia)`); nenhum pedido novo ao Yahoo.
- **Leitura de snapshots antigos.** `get_latest_clima_global_data` monta `ClimaGlobalData(**payload)`: o dataclass ganha `abertura: dict | None = None`, para que o payload novo não quebre com chave desconhecida e o antigo, sem a chave, carregue com `abertura = None`.
- **Card Clima Global (`/`).** Abaixo dos dois KPIs (S&P 500 Fut e VIX), uma linha:
  - se `abertura` existe, o `timestamp` dela é diferente do da leitura atual e o estado mudou: `Na abertura (10h05): Neutro · agora (14h20): Defensivo`, cada estado com a mesma classe de cor do estado principal (`texto-alta`, `texto-baixa`, `texto-neutro`) e os horários em BRT no formato `HHhMM`;
  - se o estado é o mesmo nas duas leituras: `Desde a abertura (10h05): Neutro, sem virada`;
  - se `abertura` é `null` ou tem o mesmo `timestamp` da leitura atual, a linha não aparece e o card fica como hoje.
- O texto de método (`clima_metodo`) ganha uma frase: "Na abertura: a primeira leitura do pregão às 10h ou depois (a B3 abre às 10h); a hora mostrada é a da leitura."
- **Pregão passado (`?data=`).** O card mostra a linha a partir do snapshot daquele pregão, com o rótulo `no fechamento` no lugar de `agora` (a última leitura do dia faz esse papel). Snapshots gravados antes desta spec não têm `abertura`: a linha não aparece.
- **`/api/snapshot`.** `paineis.clima_global` ganha `abertura`: `null` ou `{ "coletado_em": "dd/mm/aaaa HH:MM:SS BRT", "status": ..., "sp500_pct": ..., "vix_pct": ... }`. Acrescentar `clima_global` (com `abertura`) à seção *Contrato `/api/snapshot`* de `auditoria/README.md`, que hoje não lista o painel.

## Fontes de dados
As mesmas da spec 052: `query2.finance.yahoo.com/v8/finance/chart/{ES=F,^VIX}?range=2d&interval=1d`, já coletadas pelo `clima_global` na janela `pre_abertura`. Nenhuma fonte nova e nenhum pedido a mais. Se a leitura das 10h falhar, a próxima leitura bem-sucedida vira a `abertura`, com a hora dela à vista (por isso o card mostra a hora da leitura, não "10h00"). Se nenhuma leitura der certo depois das 10h, `abertura` fica `null` e o card fica como hoje. A pergunta do `robots.txt` do Yahoo (item 18 do backlog) vale para o card inteiro e não muda com esta spec; se a fonte for trocada, o campo `abertura` segue igual.

## Cálculos
O percentual de cada ativo já sai de `extract_pct_change` (fechamento mais recente sobre o anterior, em pontos de índice, vezes 100, guardado como percentual: `-0.8` quer dizer `−0,80%`). O `status` sai da regra da spec 052, sem mudança. A spec só guarda a primeira leitura e compara os dois `status`.

Exemplo de ponta a ponta (pregão de 03/12/2026, BRT = UTC−3):
1. Leitura às 09h50 BRT (12h50 UTC): ES=F `close` = [5000,0, 5010,0] pontos → `sp500_pct = 0.2`; ^VIX `close` = [15,00, 14,85] → `vix_pct = -1.0` → `Neutro`. Antes das 10h: `abertura = null`.
2. Leitura às 10h05 BRT (13h05 UTC): ES=F [5000,0, 5012,5] → `sp500_pct = 0.25`; ^VIX [15,00, 14,70] → `vix_pct = -2.0` (em ponto flutuante, `-2.000000000000005`) → `Neutro`: o VIX cai 2%, mas o S&P sobe só 0,25%, abaixo dos 0,5% que "Tomando risco" pede. Primeira leitura às 10h ou depois: `abertura = {"timestamp": "2026-12-03T13:05:00+00:00", "sp500_pct": 0.25, "vix_pct": -2.000000000000005, "status": "Neutro"}` (o teste compara os percentuais com `pytest.approx`, nunca com `==` exato).
3. Leitura às 14h20 BRT (17h20 UTC): ES=F [5000,0, 4960,0] → `sp500_pct = -0.8`; ^VIX [15,00, 15,75] → `vix_pct = 5.0` → `Aversão a Risco`. O snapshot já tem `abertura`, que é copiado sem mudança.
4. Conversão de hora: `timestamp` 13h05 UTC → 10h05 BRT, exibido `10h05` no card e `03/12/2026 10:05:00 BRT` em `abertura.coletado_em` no `/api/snapshot`; a leitura atual, 17h20 UTC → `14h20`.
5. O card mostra `Defensivo`, `S&P 500 Fut −0,80%`, `VIX +5,00%` e a linha `Na abertura (10h05): Neutro · agora (14h20): Defensivo`.

## Critérios de aceite
- [ ] `tests/test_aceite_210.py` (com `devagent.aceite.exigir_spec_done("210")`), com HTTP mockado por `respx` e o relógio fixado:
  - [ ] as três leituras do exemplo, nessa ordem, deixam no snapshot de 03/12/2026 `abertura.status == "Neutro"`, `abertura.sp500_pct == pytest.approx(0.25)` e o `timestamp` das 13h05 UTC, e `status == "Aversão a Risco"` na leitura atual;
  - [ ] só a leitura das 09h50 deixa `abertura` nula;
  - [ ] uma quarta leitura às 16h00 BRT não muda `abertura`;
  - [ ] uma leitura de outro pregão (04/12/2026 às 10h30 BRT) começa uma `abertura` nova, sem herdar a de 03/12;
  - [ ] o HTML de `/` contém `Na abertura (10h05)`, `Neutro` e `agora (14h20)`;
  - [ ] com os dois estados iguais, o HTML contém `Desde a abertura (10h05): Neutro, sem virada`;
  - [ ] com um snapshot sem o campo `abertura` (formato anterior), `/` responde 200, o card mostra o estado e não contém `Na abertura` nem `Desde a abertura`;
  - [ ] `/api/snapshot` traz `paineis.clima_global.abertura.status == "Neutro"` e `abertura.coletado_em == "03/12/2026 10:05:00 BRT"`.
- [ ] `tests/test_clima_global.py` continua passando sem mudança nos números esperados.
- [ ] `make telas`: o card em 390 px não vaza nem corta a linha nova (ela quebra em duas linhas se precisar).
- [ ] Entrada em `app/novidades.json` (tipo `novidade`, `onde`: aba Visão geral, card Clima Global).

## Invariantes de produção
- Em dia de pregão, a partir das 10h15 BRT com o card Clima Global visível, `paineis.clima_global.abertura` não é `null`, e o horário de `abertura.coletado_em` está entre 10:00 e o horário de `paineis.clima_global.coletado_em`, na mesma data.
- `abertura.coletado_em` não muda entre duas leituras do `/api/snapshot` no mesmo pregão.
- Quando `abertura.coletado_em` e `coletado_em` são iguais, a página não mostra a linha da abertura.

## Fora do escopo
- Gráfico da evolução do humor ao longo do pregão (guardar todas as leituras) e quantas vezes o humor virou no dia. Não ficam no backlog agora: voltam como ideia se a linha se mostrar útil.
- Mudar a regra dos estados, as fontes ou a janela de coleta do `clima_global`.
- A pergunta do `robots.txt` do Yahoo (item 18 do backlog).
- Cruzar a virada lá fora com a virada do Ibovespa no mesmo pregão (o "pregão gêmeo", item 10, é outra pergunta).
