"""`fetch_historico_diario_yfinance_spark` devolve um formato só (BACKLOG, *Correções*).

Antes, o item buscado vinha aninhado (`response[0].indicators`) e o do cache de
séries vinha plano (`indicators` no próprio item). `faca_caindo`,
`exaustao_tendencia` e `exaustao_queda` liam só o aninhado e descartavam em
silêncio os papéis do cache; `assimetria_risco_retorno` lia só o plano e
descartava os buscados. Cada teste passa pelo helper real, com a rede e o cache
simulados, e confere que o consumidor enxerga o papel venha ele de onde vier.
"""

import json

import httpx
import pytest

from app.collectors import (
    assimetria_risco_retorno,
    exaustao_queda,
    exaustao_tendencia,
    faca_caindo,
    fator_mola,
    radar_exaustao_alta,
)
from app.collectors.utils import (
    fetch_historico_diario_yfinance_spark,
    itens_do_spark,
)


def _quote(closes, opens=None, highs=None, volumes=None):
    n = len(closes)
    return {
        "close": closes,
        "open": opens or list(closes),
        "high": highs or [c * 1.001 for c in closes],
        "low": [c * 0.999 for c in closes],
        "volume": volumes or [1000] * n,
    }


def _item_cache(simbolo, quote):
    """Formato de `app.database.get_historico_diario`."""
    n = len(quote["close"])
    return {
        "symbol": simbolo,
        "timestamp": list(range(n)),
        "indicators": {"quote": [quote]},
        "metadata": {},
    }


def _resposta_aninhada(simbolo, quote, meta=None):
    """Formato que o MetaTrader 5 monta para o `/v8/finance/spark`."""
    bloco = {
        "meta": meta or {"symbol": simbolo},
        "timestamp": list(range(len(quote["close"]))),
        "indicators": {"quote": [quote]},
    }
    return {"spark": {"result": [{"symbol": simbolo, "response": [bloco]}]}}


@pytest.fixture
def fonte(monkeypatch):
    """Configura o que o cache tem e o que a rede devolve para o helper."""
    estado: dict = {"cache": {}, "rede": None, "urls": []}

    def get_historico_diario(simbolos, *a, **k):
        return {s: v for s, v in estado["cache"].items() if s in simbolos}

    def fetch_with_retry(url, client=None, **k):
        estado["urls"].append(url)
        return httpx.Response(200, json=estado["rede"] or {})

    monkeypatch.setattr("app.database.get_historico_diario", get_historico_diario)
    monkeypatch.setattr("app.database.is_simbolo_suspenso", lambda *a: False)
    monkeypatch.setattr("app.database.registrar_falha_simbolo", lambda *a, **k: None)
    monkeypatch.setattr("app.collectors.utils.fetch_with_retry", fetch_with_retry)
    return estado


def _so(monkeypatch, modulo, simbolo):
    monkeypatch.setattr(f"{modulo.__name__}.TICKERS", [simbolo])


# --- o helper ---------------------------------------------------------------


def test_item_buscado_e_item_do_cache_saem_no_mesmo_formato(fonte):
    quote = _quote([10.0, 11.0])
    fonte["cache"] = {"PETR4": _item_cache("PETR4", quote)}
    fonte["rede"] = _resposta_aninhada("VALE3.SA", quote)

    itens = fetch_historico_diario_yfinance_spark(
        ["PETR4", "VALE3"], "5d", "1d", httpx.Client()
    )

    assert len(itens) == 2
    for item in itens:
        assert "response" not in item
        assert item["indicators"]["quote"][0]["close"] == [10.0, 11.0]


def test_formato_plano_do_yahoo_vira_item_so_com_fechamentos(fonte):
    # Resposta real do query1 em 03/12/2026, recortada.
    fonte["rede"] = {
        "PETR4.SA": {
            "timestamp": [1796216400, 1796302800],
            "symbol": "PETR4.SA",
            "close": [41.81, 41.33],
            "chartPreviousClose": 43.19,
            "previousClose": None,
            "dataGranularity": 300,
        }
    }

    itens = fetch_historico_diario_yfinance_spark(["PETR4"], "5d", "1d", httpx.Client())

    assert itens == [
        {
            "symbol": "PETR4.SA",
            "timestamp": [1796216400, 1796302800],
            "indicators": {"quote": [{"close": [41.81, 41.33]}]},
            "meta": {"chartPreviousClose": 43.19},
        }
    ]


def test_spark_vazio_ou_com_erro_nao_vira_item():
    assert itens_do_spark({"spark": {"result": None, "error": "x"}}) == []
    assert itens_do_spark({"spark": {"result": [None]}}) == []
    # Item sem série passa só com o símbolo; o consumidor o pula.
    assert itens_do_spark({"spark": {"result": [{"symbol": "X"}]}}) == [{"symbol": "X"}]
    assert itens_do_spark({"chart": {"result": None}}) == []
    assert itens_do_spark({}) == []


# --- um teste por consumidor, pelo cache e pela rede ------------------------

_CAINDO = _quote([10.0, 9.0, 8.0, 7.0])


@pytest.mark.parametrize("origem", ["cache", "rede"])
def test_faca_caindo_ve_o_papel(fonte, monkeypatch, origem):
    _so(monkeypatch, faca_caindo, "PETR4")
    if origem == "cache":
        fonte["cache"] = {"PETR4": _item_cache("PETR4", _CAINDO)}
    else:
        fonte["rede"] = _resposta_aninhada("PETR4.SA", _CAINDO)

    data = faca_caindo.fetch_yfinance()

    assert [a["ticker"] for a in json.loads(data.alertas_json)] == ["PETR4"]


def test_faca_caindo_le_o_formato_plano_do_yahoo(fonte, monkeypatch):
    _so(monkeypatch, faca_caindo, "PETR4")
    fonte["rede"] = {"PETR4.SA": {"timestamp": [1, 2, 3, 4], "close": _CAINDO["close"]}}

    data = faca_caindo.fetch_yfinance()

    assert [a["ticker"] for a in json.loads(data.alertas_json)] == ["PETR4"]


# Alta com volume minguando em 3 pregões seguidos.
_EXAUSTAO = _quote([10.0, 10.5, 11.0, 11.5], volumes=[4000, 3000, 2000, 1000])


@pytest.mark.parametrize("origem", ["cache", "rede"])
def test_exaustao_tendencia_ve_o_papel(fonte, monkeypatch, origem):
    _so(monkeypatch, exaustao_tendencia, "VALE3")
    if origem == "cache":
        fonte["cache"] = {"VALE3": _item_cache("VALE3", _EXAUSTAO)}
    else:
        fonte["rede"] = _resposta_aninhada("VALE3.SA", _EXAUSTAO)

    data = exaustao_tendencia.fetch_yfinance()

    assert [a["ticker"] for a in json.loads(data.alertas_json)] == ["VALE3"]


def _queda_com_recuperacao():
    # 18 pregões de lado, 4 de queda, e hoje abre abaixo de ontem e fecha acima
    # da abertura, com volume acima da média.
    closes = [20.0] * 18 + [19.0, 18.0, 17.0, 16.0, 16.5]
    opens = [20.0] * 18 + [19.5, 18.5, 17.5, 16.5, 15.5]
    volumes = [1000] * 22 + [50000]
    return _quote(closes, opens=opens, volumes=volumes)


@pytest.mark.parametrize("origem", ["cache", "rede"])
def test_exaustao_queda_ve_o_papel(fonte, monkeypatch, origem):
    _so(monkeypatch, exaustao_queda, "ITUB4")
    quote = _queda_com_recuperacao()
    if origem == "cache":
        fonte["cache"] = {"ITUB4": _item_cache("ITUB4", quote)}
    else:
        fonte["rede"] = _resposta_aninhada("ITUB4.SA", quote)

    data = exaustao_queda.fetch_yfinance()

    assert [a["ticker"] for a in json.loads(data.alertas_json)] == ["ITUB4"]


def _perto_da_minima():
    # 30 pregões: topo em 115 (13,9% acima), hoje a 1% da mínima de 100.
    return _quote([115.0] + [105.0] * 27 + [100.0, 101.0])


@pytest.mark.parametrize("origem", ["cache", "rede"])
def test_assimetria_ve_o_papel(fonte, monkeypatch, origem):
    monkeypatch.setattr(assimetria_risco_retorno, "TICKERS", ["WEGE3"])
    salvo = {}
    monkeypatch.setattr(
        assimetria_risco_retorno,
        "save_assimetria_risco_retorno_data",
        lambda d: salvo.setdefault("d", d),
    )
    if origem == "cache":
        fonte["cache"] = {"WEGE3": _item_cache("WEGE3", _perto_da_minima())}
    else:
        fonte["rede"] = _resposta_aninhada("WEGE3.SA", _perto_da_minima())

    assert assimetria_risco_retorno.collect_and_save() is True

    assert [a["ticker"] for a in json.loads(salvo["d"].alertas_json)] == ["WEGE3"]


def test_fator_mola_le_o_meta_do_item_buscado(fonte, monkeypatch):
    _so(monkeypatch, fator_mola, "BBAS3")
    fonte["rede"] = _resposta_aninhada(
        "BBAS3.SA",
        _quote([22.0]),
        meta={"regularMarketPrice": 22.0, "regularMarketDayLow": 20.0},
    )

    data = fator_mola.fetch_yfinance()

    assert [a["ticker"] for a in json.loads(data.top3_json)] == ["BBAS3"]


def test_fator_mola_sem_meta_fica_de_fora_sem_inventar_minima(fonte, monkeypatch):
    # O cache de séries não guarda preço e mínima do dia ao vivo.
    _so(monkeypatch, fator_mola, "BBAS3")
    fonte["cache"] = {"BBAS3": _item_cache("BBAS3", _quote([22.0]))}

    data = fator_mola.fetch_yfinance()

    assert json.loads(data.top3_json) == []


# Abriu em gap, foi a 108 e devolveu até 102,5 (o mesmo caso do teste do radar).
_EXAUSTAO_ALTA = _quote([100.0, 102.5], opens=[100.0, 104.0], highs=[100.0, 108.0])


@pytest.mark.parametrize("origem", ["cache", "rede"])
def test_exaustao_alta_ve_o_papel(fonte, monkeypatch, origem):
    _so(monkeypatch, radar_exaustao_alta, "PRIO3")
    if origem == "cache":
        fonte["cache"] = {"PRIO3": _item_cache("PRIO3", _EXAUSTAO_ALTA)}
    else:
        fonte["rede"] = _resposta_aninhada("PRIO3.SA", _EXAUSTAO_ALTA)

    data = radar_exaustao_alta.fetch_yfinance()

    assert [a["ticker"] for a in json.loads(data.alertas_json)] == ["PRIO3"]
