"""Aceite da spec 211: o /sistema acusa spark do Yahoo em formato não lido.

Sem internet: respx responde por `query1` e `query2` do Yahoo, o MetaTrader 5
não está configurado, a pausa entre pedidos é zero, o relógio do
`registro_fontes` é fixado em cada leitura e o cache de séries é um dublê vazio.
"""

from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest
import respx

from app.collectors import registro_fontes, utils
from app.services import sistema
from devagent.aceite import exigir_spec_done

SPARK = r"https://query[12]\.finance\.yahoo\.com/v8/finance/spark.*"

PLANO = {
    "PETR4.SA": {
        "timestamp": [1764590400, 1764676800],
        "close": [36.10, 36.42],
        "chartPreviousClose": 35.90,
    },
    "VALE3.SA": {"timestamp": [1764590400, 1764676800], "close": [61.0, 61.5]},
}
NOVO = {
    "PETR4.SA": {"t": [1764590400, 1764676800], "c": [36.10, 36.42]},
    "VALE3.SA": {"t": [1764590400, 1764676800], "c": [61.0, 61.5]},
}
FORMA_NOVA = "PETR4.SA, VALE3.SA → t, c"


@pytest.fixture(autouse=True)
def spec_done():
    exigir_spec_done("211")


@pytest.fixture
def ambiente(monkeypatch):
    registro_fontes.limpar()
    monkeypatch.delenv("MT5_API_URL", raising=False)
    monkeypatch.setattr(utils, "MIN_DELAY", 0)
    monkeypatch.setattr(utils.time, "sleep", lambda s: None)
    import app.database

    monkeypatch.setattr(app.database, "get_historico_diario", lambda *a, **k: {})
    monkeypatch.setattr(app.database, "save_historico_diario", lambda *a, **k: None)
    yield
    registro_fontes.limpar()


def _ler(monkeypatch, corpo: dict, hora_utc: tuple[int, int]) -> tuple[list, datetime]:
    agora = datetime(2026, 12, 4, *hora_utc, tzinfo=timezone.utc)
    monkeypatch.setattr(registro_fontes, "_agora", lambda: agora)
    with respx.mock:
        respx.get(url__regex=SPARK).mock(return_value=httpx.Response(200, json=corpo))
        with httpx.Client() as client:
            itens = utils.fetch_historico_diario_yfinance_spark(
                ["PETR4.SA", "VALE3.SA"], "1mo", "1d", client
            )
    return itens, agora


def _item_yahoo(agora: datetime):
    itens = sistema.verificar_integracoes(registro_fontes.fontes(), None, {}, agora)
    return next(i for i in itens if i.nome == "Yahoo Finance")


def _seguidos() -> int:
    return registro_fontes.fontes()["Yahoo Finance"].nao_lidos_seguidos


def test_quatro_leituras_do_exemplo(monkeypatch, ambiente):
    # 1. 09h00 BRT: formato plano, lido.
    itens, agora = _ler(monkeypatch, PLANO, (12, 0))
    assert len(itens) == 2
    assert _seguidos() == 0

    # 2. 09h02 BRT: formato que o leitor não conhece.
    itens, agora = _ler(monkeypatch, NOVO, (12, 2))
    assert itens == []
    assert _seguidos() == 1
    fonte = registro_fontes.fontes()["Yahoo Finance"]
    assert fonte.primeiro_nao_lido == agora
    assert fonte.forma_nao_lida == FORMA_NOVA
    assert fonte.sucessos == 2 and fonte.falhas == 0
    item = _item_yahoo(agora)
    assert item.nivel == sistema.ATENCAO
    assert item.detalhe == (
        "cotações e séries diárias. O /v8/finance/spark respondeu às 09:02:00 "
        f"num formato que o sistema não lê (forma: {FORMA_NOVA}); os radares "
        "que leem o spark ficam vazios sem erro."
    )
    assert item.resumo == "2 de 2 chamadas ok · última ok agora há pouco"

    # 3. 09h04 e 09h06 BRT: mesma resposta, a sequência chega a 3.
    _ler(monkeypatch, NOVO, (12, 4))
    _, agora = _ler(monkeypatch, NOVO, (12, 6))
    assert _seguidos() == 3
    assert registro_fontes.fontes()["Yahoo Finance"].primeiro_nao_lido == datetime(
        2026, 12, 4, 12, 2, tzinfo=timezone.utc
    )
    item = _item_yahoo(agora)
    assert item.nivel == sistema.PROBLEMA
    assert "3 vezes seguidas, desde 09:02:00" in item.detalhe
    assert f"forma: {FORMA_NOVA}" in item.detalhe
    assert item.quando == agora.isoformat()

    # 4. 09h10 BRT: volta o formato plano.
    itens, agora = _ler(monkeypatch, PLANO, (12, 10))
    assert len(itens) == 2
    assert _seguidos() == 0
    item = _item_yahoo(agora)
    assert item.nivel == sistema.OK
    assert "formato" not in item.detalhe
    assert item.resumo.startswith("5 de 5 chamadas ok")


@pytest.mark.parametrize(
    ("corpo", "classe", "forma"),
    [
        ([1, 2], utils.NAO_LIDO, "list"),
        ({"a": 1, "b": 2, "c": 3, "d": 4}, utils.NAO_LIDO, "a, b, c …"),
        ({"spark": {"resultado": []}}, utils.NAO_LIDO, "spark → resultado"),
        ({"spark": {"result": None, "error": {"code": "Not Found"}}}, utils.LIDO, None),
        ({"PETR4.SA": {"timestamp": [], "close": []}}, utils.LIDO, None),
        ({}, utils.VAZIO, None),
    ],
)
def test_formas(ambiente, corpo, classe, forma):
    assert utils.classificar_spark(corpo) == classe
    resposta = httpx.Response(200, json=corpo)
    utils.itens_do_spark(corpo, resposta)
    fonte = registro_fontes.fontes().get("Yahoo Finance")
    if classe == utils.NAO_LIDO:
        assert utils.forma_da_resposta(corpo) == forma
        assert fonte.nao_lidos_seguidos == 1
        assert fonte.forma_nao_lida == forma
    elif classe == utils.VAZIO:
        assert fonte is None
    else:
        assert fonte.nao_lidos_seguidos == 0


def test_forma_com_mais_de_cinco_chaves_internas(ambiente):
    corpo = {"X": {k: 1 for k in "abcdef"}}
    assert utils.forma_da_resposta(corpo) == "X → a, b, c, d, e …"


def test_resposta_do_mt5_nao_e_classificada(ambiente):
    mt5_novo = httpx.Response(200, json=NOVO, headers={"X-Fonte": "mt5"})
    utils.itens_do_spark(NOVO, mt5_novo)
    assert "Yahoo Finance" not in registro_fontes.fontes()

    utils.itens_do_spark(NOVO, httpx.Response(200, json=NOVO))
    assert _seguidos() == 1
    mt5_plano = httpx.Response(200, json=PLANO, headers={"X-Fonte": "mt5"})
    utils.itens_do_spark(PLANO, mt5_plano)
    assert _seguidos() == 1


def test_sem_resposta_nao_anota(ambiente):
    utils.itens_do_spark(NOVO)
    utils.itens_do_spark(PLANO)
    assert registro_fontes.fontes() == {}


def test_forma_corta_e_mascara(ambiente):
    longa = "x" * 60
    assert utils.forma_da_resposta({longa: 1}) == "x" * 30
    utils.itens_do_spark({"token=abc123": 1}, httpx.Response(200, json={}))
    forma = registro_fontes.fontes()["Yahoo Finance"].forma_nao_lida
    assert "abc123" not in forma
    assert forma == "token=***"
