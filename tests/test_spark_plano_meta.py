"""Os coletores que liam campos do `meta` com o spark plano.

Desde pelo menos 03/12/2026 o Yahoo responde o `/v8/finance/spark` só com
fechamentos, sem `meta` (`{"PETR4.SA": {"timestamp": [...], "close": [...]}}`).
A Concentração Setorial tirava o volume do dia de `regularMarketVolume` e o
Radar de Anomalias de Spread tirava máxima e mínima de `regularMarketDayHigh` e
`regularMarketDayLow`: com o MetaTrader 5 fora, gravavam o painel sem volume ou
vazio (BACKLOG, *Correções*). Agora leem por `itens_do_spark`, completam pelo
`chart` o papel que veio sem o campo e o tiram por `valor_do_dia`. A
Concentração de Ordens só conta negócios do MetaTrader 5 e continua sem
inventar a contagem quando o Yahoo responde.
"""

from __future__ import annotations

import json

import httpx
import pytest

from app.collectors import (
    concentracao_ordens,
    concentracao_setorial,
    radar_anomalias_spread,
)
from app.collectors.utils import valor_do_dia


def _meta(simbolo, preco, anterior, volume, maxima, minima, trades=None):
    meta = {
        "symbol": f"{simbolo}.SA",
        "regularMarketPrice": preco,
        "chartPreviousClose": anterior,
        "regularMarketVolume": volume,
        "regularMarketDayHigh": maxima,
        "regularMarketDayLow": minima,
    }
    if trades is not None:
        meta["regularMarketTrades"] = trades
    return meta


def _quote(preco, volume, maxima, minima):
    return {
        "open": [preco],
        "close": [preco],
        "high": [maxima],
        "low": [minima],
        "volume": [volume],
    }


def _aninhado(papeis):
    return {
        "spark": {
            "result": [
                {
                    "symbol": f"{s}.SA",
                    "response": [
                        {
                            "meta": _meta(s, *dados),
                            "timestamp": [0],
                            "indicators": {"quote": [_quote(dados[0], *dados[2:5])]},
                        }
                    ],
                }
                for s, dados in papeis.items()
            ]
        }
    }


def _plano(papeis):
    return {
        f"{s}.SA": {
            "timestamp": [0],
            "symbol": f"{s}.SA",
            "close": [dados[0]],
            "chartPreviousClose": dados[1],
        }
        for s, dados in papeis.items()
    }


def _chart(simbolo, dados):
    return {
        "chart": {
            "result": [
                {
                    "meta": _meta(simbolo, *dados),
                    "timestamp": [0],
                    "indicators": {"quote": [_quote(dados[0], *dados[2:5])]},
                }
            ],
            "error": None,
        }
    }


# preço, fechamento anterior, volume, máxima e mínima do dia.
PAPEIS = {
    "PETR4": (40.0, 39.0, 1_000_000, 40.5, 39.0),
    "ITUB4": (30.0, 30.5, 3_000_000, 30.6, 29.9),
    "VALE3": (60.0, 60.0, 500_000, 60.1, 59.95),
}


@pytest.fixture
def yahoo(monkeypatch):
    """Spark e `chart` falsos; o `chart` responde pelo papel da URL."""
    estado: dict = {"spark": {}, "chart": True, "urls": []}

    def fetch_with_retry(url, client=None, **k):
        estado["urls"].append(url)
        if "/spark" in url:
            return httpx.Response(200, json=estado["spark"])
        if not estado["chart"]:
            raise httpx.ConnectError("fora do ar")
        simbolo = url.split("/chart/")[1].split(".SA")[0]
        return httpx.Response(200, json=_chart(simbolo, PAPEIS[simbolo]))

    monkeypatch.setattr("app.collectors.utils.fetch_with_retry", fetch_with_retry)
    for modulo in (concentracao_ordens, concentracao_setorial, radar_anomalias_spread):
        monkeypatch.setattr(f"{modulo.__name__}.fetch_with_retry", fetch_with_retry)
    return estado


def _charts(yahoo):
    return [u for u in yahoo["urls"] if "/chart/" in u]


def test_concentracao_setorial_plano_completa_o_volume_pelo_chart(yahoo, monkeypatch):
    monkeypatch.setattr(concentracao_setorial, "TICKERS", list(PAPEIS))

    yahoo["spark"] = _aninhado(PAPEIS)
    aninhado = concentracao_setorial.fetch_yfinance()
    assert _charts(yahoo) == []
    assert aninhado is not None and aninhado[1], "o cenário tem de ter volume"

    yahoo["urls"].clear()
    yahoo["spark"] = _plano(PAPEIS)
    plano = concentracao_setorial.fetch_yfinance()

    assert plano == aninhado
    assert sorted(_charts(yahoo)) == sorted(
        f"https://query2.finance.yahoo.com/v8/finance/chart/{s}.SA?range=1d&interval=1d"
        for s in PAPEIS
    )


def test_concentracao_setorial_plano_com_chart_fora_mantem_a_variacao(
    yahoo, monkeypatch
):
    """Sem o `chart`, o setor de destaque sai do spark; o volume fica de fora."""
    monkeypatch.setattr(concentracao_setorial, "TICKERS", list(PAPEIS))
    yahoo["spark"] = _plano(PAPEIS)
    yahoo["chart"] = False

    dados = concentracao_setorial.fetch_yfinance()

    assert dados is not None
    variacoes, volumes = dados
    assert variacoes["PETR4"] == pytest.approx((40.0 - 39.0) / 39.0 * 100)
    assert volumes == {}


def test_anomalias_spread_plano_completa_maxima_e_minima_pelo_chart(yahoo, monkeypatch):
    monkeypatch.setattr(radar_anomalias_spread, "CESTA_LIQUIDEZ", list(PAPEIS))

    yahoo["spark"] = _aninhado(PAPEIS)
    aninhado = json.loads(radar_anomalias_spread.fetch_yfinance().alertas_json)
    assert _charts(yahoo) == []
    assert aninhado, "o cenário tem de acender o radar"

    yahoo["urls"].clear()
    yahoo["spark"] = _plano(PAPEIS)
    plano = json.loads(radar_anomalias_spread.fetch_yfinance().alertas_json)

    assert plano == aninhado
    assert [a["ticker"] for a in plano] == ["PETR4", "ITUB4"]
    assert len(_charts(yahoo)) == len(PAPEIS)


def test_anomalias_spread_plano_com_chart_fora_nao_inventa_alerta(yahoo, monkeypatch):
    monkeypatch.setattr(radar_anomalias_spread, "CESTA_LIQUIDEZ", list(PAPEIS))
    yahoo["spark"] = _plano(PAPEIS)
    yahoo["chart"] = False

    dados = radar_anomalias_spread.fetch_yfinance()

    assert dados is not None
    assert json.loads(dados.alertas_json) == []


def test_concentracao_ordens_le_os_negocios_do_mt5_e_nao_os_inventa(yahoo, monkeypatch):
    monkeypatch.setattr(concentracao_ordens, "TICKERS", ["PETR4"])
    monkeypatch.setattr(concentracao_ordens.mt5, "configurado", lambda: True)

    yahoo["spark"] = _aninhado({"PETR4": (*PAPEIS["PETR4"], 2000)})
    resultados = concentracao_ordens.fetch_mt5()
    assert resultados == [
        {
            "symbol": "PETR4",
            "regularMarketVolume": 1_000_000,
            "regularMarketPrice": 40.0,
            "regularMarketTrades": 2000,
        }
    ]
    assert concentracao_ordens.calcular(resultados)[0]["trades"] == 2000

    yahoo["spark"] = _plano({"PETR4": PAPEIS["PETR4"]})
    assert concentracao_ordens.calcular(concentracao_ordens.fetch_mt5() or []) == []
    assert _charts(yahoo) == []


def test_valor_do_dia_prefere_o_meta_e_cai_na_ultima_barra():
    item = {
        "meta": {"regularMarketVolume": 10},
        "indicators": {"quote": [{"volume": [5, 7, None]}]},
    }
    assert valor_do_dia(item, "regularMarketVolume", "volume") == 10
    item["meta"] = {}
    assert valor_do_dia(item, "regularMarketVolume", "volume") == 7
    assert valor_do_dia({}, "regularMarketVolume", "volume") is None
