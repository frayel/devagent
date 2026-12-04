"""Os radares de exaustão com o spark plano do Yahoo (issue #1104).

Desde 03/12/2026 o Yahoo responde o `/v8/finance/spark` só com fechamentos.
`radar_exaustao_alta` (abertura e máxima), `exaustao_queda` (abertura e volume)
e `exaustao_tendencia` (volume) pulavam todo papel buscado no Yahoo, e o card
dizia "sem exaustão" sem ter avaliado nenhum. Agora o papel que veio sem esses
campos é completado pelo `chart`, um símbolo por chamada.
"""

import json

import httpx
import pytest

from app.collectors import exaustao_queda, exaustao_tendencia, radar_exaustao_alta
from app.collectors.utils import completar_pelo_chart


def _quote(closes, opens=None, highs=None, volumes=None):
    n = len(closes)
    return {
        "close": closes,
        "open": opens or list(closes),
        "high": highs or [c * 1.001 for c in closes],
        "low": [c * 0.999 for c in closes],
        "volume": volumes or [1000] * n,
    }


def _spark_plano(simbolo, closes):
    """Resposta do spark do Yahoo desde 03/12/2026: só fechamentos."""
    return {
        f"{simbolo}.SA": {
            "timestamp": list(range(len(closes))),
            "symbol": f"{simbolo}.SA",
            "close": closes,
            "chartPreviousClose": closes[0],
        }
    }


def _chart(simbolo, quote):
    return {
        "chart": {
            "result": [
                {
                    "meta": {"symbol": f"{simbolo}.SA"},
                    "timestamp": list(range(len(quote["close"]))),
                    "indicators": {"quote": [quote]},
                }
            ],
            "error": None,
        }
    }


@pytest.fixture
def yahoo(monkeypatch):
    """Spark plano e `chart` completo, cada um na sua URL; cache vazio."""
    estado: dict = {"spark": {}, "chart": None, "urls": []}

    def fetch_with_retry(url, client=None, **k):
        estado["urls"].append(url)
        if "/spark" in url:
            return httpx.Response(200, json=estado["spark"])
        if estado["chart"] is None:
            raise httpx.ConnectError("fora do ar")
        return httpx.Response(200, json=estado["chart"])

    monkeypatch.setattr("app.database.get_historico_diario", lambda *a, **k: {})
    monkeypatch.setattr("app.database.is_simbolo_suspenso", lambda *a: False)
    monkeypatch.setattr("app.database.registrar_falha_simbolo", lambda *a, **k: None)
    monkeypatch.setattr("app.collectors.utils.fetch_with_retry", fetch_with_retry)
    return estado


def _so(monkeypatch, modulo, simbolo):
    monkeypatch.setattr(f"{modulo.__name__}.TICKERS", [simbolo])


def _alertas(data):
    return [a["ticker"] for a in json.loads(data.alertas_json)]


# Abriu em gap, foi a 108 e devolveu até 102,5.
_EXAUSTAO_ALTA = _quote([100.0, 102.5], opens=[100.0, 104.0], highs=[100.0, 108.0])


def test_exaustao_alta_completa_pelo_chart_o_papel_do_spark_plano(yahoo, monkeypatch):
    _so(monkeypatch, radar_exaustao_alta, "PRIO3")
    yahoo["spark"] = _spark_plano("PRIO3", _EXAUSTAO_ALTA["close"])
    yahoo["chart"] = _chart("PRIO3", _EXAUSTAO_ALTA)

    data = radar_exaustao_alta.fetch_yfinance()

    assert _alertas(data) == ["PRIO3"]
    chart = [u for u in yahoo["urls"] if "/chart/" in u]
    assert chart == [
        "https://query2.finance.yahoo.com/v8/finance/chart/PRIO3.SA?range=5d&interval=1d"
    ]


def test_exaustao_alta_sem_papel_avaliado_nao_diz_sem_exaustao(yahoo, monkeypatch):
    # O spark só tem fechamentos e o chart está fora do ar: nenhum papel foi
    # avaliado, então o radar não grava um "sem exaustão hoje".
    _so(monkeypatch, radar_exaustao_alta, "PRIO3")
    yahoo["spark"] = _spark_plano("PRIO3", _EXAUSTAO_ALTA["close"])

    assert radar_exaustao_alta.fetch_yfinance() is None


def test_exaustao_tendencia_completa_pelo_chart(yahoo, monkeypatch):
    _so(monkeypatch, exaustao_tendencia, "VALE3")
    quote = _quote([10.0, 10.5, 11.0, 11.5], volumes=[4000, 3000, 2000, 1000])
    yahoo["spark"] = _spark_plano("VALE3", quote["close"])
    yahoo["chart"] = _chart("VALE3", quote)

    assert _alertas(exaustao_tendencia.fetch_yfinance()) == ["VALE3"]


def test_exaustao_queda_completa_pelo_chart(yahoo, monkeypatch):
    _so(monkeypatch, exaustao_queda, "ITUB4")
    quote = _quote(
        [20.0] * 18 + [19.0, 18.0, 17.0, 16.0, 16.5],
        opens=[20.0] * 18 + [19.5, 18.5, 17.5, 16.5, 15.5],
        volumes=[1000] * 22 + [50000],
    )
    yahoo["spark"] = _spark_plano("ITUB4", quote["close"])
    yahoo["chart"] = _chart("ITUB4", quote)

    assert _alertas(exaustao_queda.fetch_yfinance()) == ["ITUB4"]


def test_item_completo_nao_chama_o_chart(yahoo):
    item = {"symbol": "PETR4.SA", "indicators": {"quote": [_quote([1.0, 2.0])]}}

    assert completar_pelo_chart(
        [item], ("open", "high", "close"), "5d", "1d", httpx.Client()
    ) == [item]
    assert yahoo["urls"] == []


def test_chart_sem_resultado_deixa_o_item_como_veio(yahoo):
    yahoo["chart"] = {"chart": {"result": None, "error": {"code": "Not Found"}}}
    item = {"symbol": "PETR4.SA", "indicators": {"quote": [{"close": [1.0, 2.0]}]}}

    assert completar_pelo_chart(
        [item], ("open", "high", "close"), "5d", "1d", httpx.Client()
    ) == [item]
