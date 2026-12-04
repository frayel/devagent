"""Os coletores que pedem abertura, máxima, mínima ou volume com o spark plano.

Desde pelo menos 03/12/2026 o Yahoo responde o `/v8/finance/spark` só com
fechamentos (`{"PETR4.SA": {"timestamp": [...], "close": [...]}}`). A Armadilha
de Abertura, os Compradores de Fundo, a Volatilidade Silenciosa, o Short
Squeeze e os Alertas de Volume liam `spark.result` direto e, quando o
MetaTrader 5 não atendia, gravavam o painel vazio (BACKLOG, *Correções*). Agora
leem pelo `itens_do_spark` e completam pelo `chart` o papel que veio sem os
campos (`completar_pelo_chart`, como a #1104 fez nos radares de exaustão).
"""

from __future__ import annotations

import json

import httpx
import pytest

from app.collectors import (
    armadilha_abertura,
    compradores_fundo,
    radar_short_squeeze,
    volatilidade_silenciosa,
    volume_alerts,
)


def _quote(closes, opens=None, highs=None, lows=None, volumes=None):
    return {
        "close": closes,
        "open": opens or list(closes),
        "high": highs or [c * 1.001 for c in closes],
        "low": lows or [c * 0.999 for c in closes],
        "volume": volumes or [1000] * len(closes),
    }


def _spark_plano(simbolo, closes):
    return {
        f"{simbolo}.SA": {
            "timestamp": list(range(len(closes))),
            "symbol": f"{simbolo}.SA",
            "close": closes,
            "chartPreviousClose": closes[0],
        }
    }


def _spark_aninhado(simbolo, quote, preco):
    return {
        "spark": {
            "result": [
                {
                    "symbol": f"{simbolo}.SA",
                    "response": [
                        {
                            "meta": {
                                "symbol": f"{simbolo}.SA",
                                "regularMarketPrice": preco,
                            },
                            "timestamp": list(range(len(quote["close"]))),
                            "indicators": {"quote": [quote]},
                        }
                    ],
                }
            ]
        }
    }


def _chart(simbolo, quote, preco):
    return {
        "chart": {
            "result": [
                {
                    "meta": {"symbol": f"{simbolo}.SA", "regularMarketPrice": preco},
                    "timestamp": list(range(len(quote["close"]))),
                    "indicators": {"quote": [quote]},
                }
            ],
            "error": None,
        }
    }


@pytest.fixture
def yahoo(monkeypatch):
    """Spark e `chart` falsos, cada um na sua URL."""
    estado: dict = {"spark": {}, "chart": None, "urls": []}

    def fetch_with_retry(url, client=None, **k):
        estado["urls"].append(url)
        if "/spark" in url:
            return httpx.Response(200, json=estado["spark"])
        if estado["chart"] is None:
            raise httpx.ConnectError("fora do ar")
        return httpx.Response(200, json=estado["chart"])

    monkeypatch.setattr("app.collectors.utils.fetch_with_retry", fetch_with_retry)
    for modulo in (
        armadilha_abertura,
        compradores_fundo,
        radar_short_squeeze,
        volatilidade_silenciosa,
        volume_alerts,
    ):
        monkeypatch.setattr(f"{modulo.__name__}.fetch_with_retry", fetch_with_retry)
    return estado


def _so(monkeypatch, modulo, simbolo):
    monkeypatch.setattr(f"{modulo.__name__}.TICKERS", [simbolo])


def _grava(monkeypatch, modulo, nome):
    gravados: list = []
    monkeypatch.setattr(f"{modulo.__name__}.{nome}", gravados.append)
    return gravados


def _charts(yahoo):
    return [u for u in yahoo["urls"] if "/chart/" in u]


# Ontem foi a 10,10 e fechou a 10,00; hoje abriu a 10,30 (gap de 2 %) e caiu
# para 9,90.
_ARMADILHA = _quote([10.0, 9.9], opens=[9.9, 10.3], highs=[10.1, 10.4])
# Abriu a 20, foi a 19,50 (-2,5 %) e voltou a 20,10.
_FUNDO = _quote([20.1], opens=[20.0], highs=[20.2], lows=[19.5])
# Abriu a 30, oscilou entre 29 e 31 e fechou a 30,05.
_SILENCIOSA = _quote([30.05], opens=[30.0], highs=[31.0], lows=[29.0])
# Dez pregões caindo 15 % e hoje 5 % de alta com o triplo do volume.
_SQUEEZE = _quote(
    [100.0 - 1.5 * i for i in range(11)] + [85.0 * 1.05],
    volumes=[1000] * 11 + [3000],
)
# Hoje com o dobro do volume médio.
_VOLUME = _quote([50.0] * 22, volumes=[1000] * 21 + [2000])


@pytest.mark.parametrize(
    "modulo, quote, preco",
    [
        (armadilha_abertura, _ARMADILHA, 9.9),
        (compradores_fundo, _FUNDO, 20.1),
        (volatilidade_silenciosa, _SILENCIOSA, 30.05),
        (radar_short_squeeze, _SQUEEZE, _SQUEEZE["close"][-1]),
        (volume_alerts, _VOLUME, 50.0),
    ],
    ids=lambda v: getattr(v, "__name__", "").rsplit(".", 1)[-1] or None,
)
def test_spark_plano_completa_pelo_chart_e_grava_o_mesmo_que_o_aninhado(
    yahoo, monkeypatch, modulo, quote, preco
):
    _so(monkeypatch, modulo, "PETR4")

    yahoo["spark"] = _spark_aninhado("PETR4", quote, preco)
    aninhado = _coletar(monkeypatch, modulo)
    assert _charts(yahoo) == []
    assert aninhado, "o cenário tem de acender o radar"

    yahoo["urls"].clear()
    yahoo["spark"] = _spark_plano("PETR4", quote["close"])
    yahoo["chart"] = _chart("PETR4", quote, preco)
    plano = _coletar(monkeypatch, modulo)

    assert plano == aninhado
    assert len(_charts(yahoo)) == 1
    assert "/chart/PETR4.SA?" in _charts(yahoo)[0]


def test_spark_plano_com_chart_fora_do_ar_nao_inventa_alerta(yahoo, monkeypatch):
    _so(monkeypatch, armadilha_abertura, "PETR4")
    yahoo["spark"] = _spark_plano("PETR4", _ARMADILHA["close"])

    assert _coletar(monkeypatch, armadilha_abertura) == []


def _coletar(monkeypatch, modulo):
    """Os alertas que o coletor gravaria, sem horário."""
    if modulo is armadilha_abertura:
        gravados = _grava(monkeypatch, modulo, "save_armadilha_abertura_data")
        assert modulo.collect_and_save()
        return json.loads(gravados[-1].alertas_json)
    if modulo is radar_short_squeeze:
        gravados = _grava(monkeypatch, modulo, "save_radar_short_squeeze_data")
        assert modulo.collect_and_save()
        return json.loads(gravados[-1].alertas_json)
    data = modulo.fetch_yfinance()
    assert data is not None
    return json.loads(getattr(data, "alertas_json", None) or data.alerts_json)
