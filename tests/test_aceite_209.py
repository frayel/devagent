"""Aceite da spec 209: o servidor MT5 do projeto com pausa própria entre pedidos.

Sem rede (respx) e com relógio falso: `time.time` devolve o relógio e
`time.sleep` soma o sono e o avança. Cada teste começa sem pedido anterior.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import respx

from app.collectors import highlights, mt5, utils
from app.collectors.utils import fetch_with_retry
from devagent.aceite import exigir_spec_done
from tests.test_mt5 import BASE, CHAVE, RATES, barras_diarias

RAIZ = Path(__file__).resolve().parent.parent
YAHOO_QUERY2 = (
    "https://query2.finance.yahoo.com/v8/finance/chart/PETR4.SA?range=2d&interval=1d"
)


def test_aceite_209_spec_done():
    exigir_spec_done("209")


class Relogio:
    def __init__(self) -> None:
        self.agora = 1_000_000.0
        self.dormido = 0.0

    def time(self) -> float:
        return self.agora

    def sleep(self, segundos: float) -> None:
        self.dormido += segundos
        self.agora += segundos

    def avancar(self, segundos: float) -> None:
        self.agora += segundos


@pytest.fixture
def relogio(monkeypatch):
    r = Relogio()
    monkeypatch.setattr(utils, "_last_request_time", {})
    monkeypatch.setattr(utils, "_request_counter", 0)
    monkeypatch.setattr(utils.time, "time", r.time)
    monkeypatch.setattr(utils.time, "sleep", r.sleep)
    return r


@pytest.fixture
def mt5_de_teste(monkeypatch):
    monkeypatch.setenv("MT5_API_URL", BASE + "/")
    monkeypatch.setenv("MT5_API_KEY", CHAVE)


def _rates(router: respx.MockRouter) -> respx.Route:
    def responder(request: httpx.Request) -> httpx.Response:
        dados = barras_diarias(20)
        return httpx.Response(200, json={"data": dados, "count": len(dados)})

    return router.get(RATES).mock(side_effect=responder)


def _yahoo(router: respx.MockRouter) -> respx.Route:
    corpo = {"chart": {"result": [{"timestamp": [1], "indicators": {"quote": [{}]}}]}}
    return router.route(host__regex=r"query[12]\.finance\.yahoo\.com").mock(
        return_value=httpx.Response(200, json=corpo)
    )


def _duas_chamadas_mt5(relogio: Relogio) -> None:
    mt5._baixar_barras("PETR4", "D1", 20)
    relogio.avancar(0.2)
    mt5._baixar_barras("VALE3", "D1", 20)


def test_mt5_espera_meio_segundo(relogio, mt5_de_teste):
    with respx.mock(assert_all_called=False) as router:
        rota = _rates(router)
        _duas_chamadas_mt5(relogio)
    assert rota.call_count == 2
    assert relogio.dormido == pytest.approx(0.3)


def test_yahoo_continua_com_dois_segundos(relogio):
    assert not mt5.configurado()
    with respx.mock as router:
        rota = _yahoo(router)
        fetch_with_retry(YAHOO_QUERY2)
        relogio.avancar(0.2)
        fetch_with_retry(YAHOO_QUERY2)
    assert rota.call_count == 2
    assert relogio.dormido == pytest.approx(1.8)


def test_dominios_independentes(relogio, mt5_de_teste):
    with respx.mock(assert_all_called=False) as router:
        _rates(router)
        rota_yahoo = _yahoo(router)
        mt5._baixar_barras("PETR4", "D1", 20)
        relogio.avancar(0.2)
        # GSPC não tem símbolo no MT5: vai ao Yahoo.
        fetch_with_retry(
            "https://query2.finance.yahoo.com/v8/finance/chart/%5EGSPC?range=2d&interval=1d"
        )
    assert rota_yahoo.call_count == 1
    assert relogio.dormido == 0.0


def test_trinta_acoes_em_no_maximo_quinze_segundos(relogio, mt5_de_teste):
    with respx.mock(assert_all_called=False) as router:
        rota = _rates(router)
        rota_yahoo = _yahoo(router)
        dados = highlights.fetch_yfinance()
    assert dados is not None
    assert rota.call_count == len(highlights.TICKERS) == 30
    assert rota_yahoo.call_count == 0
    assert relogio.dormido <= 15.0
    assert relogio.dormido == pytest.approx(29 * mt5.INTERVALO)


def test_constante_unica_e_zeravel(relogio, mt5_de_teste, monkeypatch):
    assert mt5.INTERVALO == 0.5
    monkeypatch.setattr(mt5, "INTERVALO", 0.0)
    with respx.mock(assert_all_called=False) as router:
        _rates(router)
        _duas_chamadas_mt5(relogio)
    assert relogio.dormido == 0.0


def test_regra_escrita_mudou():
    adrs = list((RAIZ / "docs" / "decisions").glob("010-*.md"))
    assert len(adrs) == 1
    assert "209" in adrs[0].read_text(encoding="utf-8")
    for arquivo in ("PRODUTO.md", "docs/context/fontes-de-dados.md"):
        assert "ADR 010" in (RAIZ / arquivo).read_text(encoding="utf-8"), arquivo
