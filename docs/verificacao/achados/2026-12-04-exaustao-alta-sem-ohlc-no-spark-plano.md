---
id: 2026-12-04-exaustao-alta-sem-ohlc-no-spark-plano
severidade: media
painel: Exaustão de Alta (também Exaustão de Queda e de Tendência)
status: aberto
visto_em: 2026-12-03T21:12-03:00
pr: 1096
---

# Exaustão de Alta "volta a acender" no texto, mas o spark plano do Yahoo não traz abertura nem máxima

## O que acontece
`app/collectors/radar_exaustao_alta.py::_barras_validas` exige `quote["open"]`, `["high"]` e `["close"]` (linha ~30). O item que `itens_do_spark` (`app/collectors/utils.py`, PR #1099) monta a partir do formato plano do Yahoo só tem `close`: o `KeyError` cai no `except` e o papel sai com `[]`. Todo papel buscado no Yahoo é pulado; só entram os que vêm do MetaTrader 5 ou do cache. O mesmo vale para `exaustao_queda.py` (abre `open` e `volume`) e `exaustao_tendencia.py` (`volume`). O próprio docstring de `itens_do_spark` admite: "os consumidores que pedem abertura, máxima ou volume pulam o papel".

A novidade do #1096 diz que o radar deixou de ficar escondido, e o #1079 foi fechado. Os testes (`tests/test_radar_exaustao_alta.py`) só usam item com `open`/`high`; nenhum usa o formato plano. A entrada de *Correções* do BACKLOG lista 25 coletores que leem `spark.result`, mas não estes três, que já leem o item achatado e continuam sem OHLC.

## O que deveria acontecer
Quando o MT5 não atende e o Yahoo responde plano, ou o radar usa o `chart` (um símbolo por chamada, como o #1096 fez com a anomalia de fechamento), ou o painel diz que a fonte não trouxe abertura/máxima. Não pode parecer "sem exaustão hoje" quando nenhum papel foi avaliado. Critério do #1079: radar escondido em 100% das coletas deixa de ser.

## Evidência
- `_barras_validas({"symbol":"PETR4.SA","timestamp":[1,2],"indicators":{"quote":[{"close":[10.0,10.5]}]}})` devolve `[]`.
- `docs/verificacao`: saúde de produção de 04/12 ainda lista `exaustao_alta` (59 de 59) entre os radares escondidos; `exaustao_queda` (46 de 59) idem. Essa medida cobre coletas anteriores aos merges, então a conferência do efeito fica para a próxima coleta em produção.

## Como reproduzir
`python -c "from app.collectors.radar_exaustao_alta import _barras_validas as b; print(b({'indicators':{'quote':[{'close':[1.0,2.0]}]}}))"`
