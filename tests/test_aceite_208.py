"""Aceite da spec 208: uma alternância só entre query1 e query2 do Yahoo.

Sem rede: o Yahoo é um transporte falso que conta o domínio de cada pedido, o
MT5 não está configurado (salvo onde o teste o liga) e o relógio é falso.
"""

from __future__ import annotations

import asyncio
import re
import threading
from collections import Counter
from pathlib import Path

import httpx
import pytest

from app.collectors import mt5, utils
from devagent.aceite import exigir_spec_done

RAIZ = Path(__file__).resolve().parent.parent
COLETORES = RAIZ / "app" / "collectors"
URL = "https://query1.finance.yahoo.com/v8/finance/chart/PETR4.SA?range=2d&interval=1d"


def test_aceite_208_spec_done():
    exigir_spec_done("208")


@pytest.fixture
def sem_espera(monkeypatch):
    """Zera o estado global e tira o sono do caminho."""
    monkeypatch.setattr(utils, "_request_counter", 0)
    monkeypatch.setattr(utils, "_last_request_time", {})
    monkeypatch.setattr(utils.time, "sleep", lambda s: None)


def _corpo_chart() -> dict:
    return {
        "chart": {
            "result": [
                {
                    "timestamp": [1, 2],
                    "indicators": {
                        "quote": [
                            {
                                "high": [10.5, 11.0],
                                "close": [10.2, 10.0],
                                "volume": [1000, 2000],
                            }
                        ]
                    },
                }
            ]
        }
    }


@pytest.fixture
def yahoo(monkeypatch, sem_espera):
    """Desvia os pedidos síncronos e assíncronos e conta os domínios."""
    dominios: Counter[str] = Counter()

    def responder(request):
        dominios[request.url.host] += 1
        return httpx.Response(200, json=_corpo_chart(), request=request)

    monkeypatch.setattr(httpx.Client, "send", lambda self, req, *a, **k: responder(req))

    async def enviar_async(self, req, *a, **k):
        return responder(req)

    monkeypatch.setattr(httpx.AsyncClient, "send", enviar_async)
    monkeypatch.setattr(
        httpx, "get", lambda url, **k: responder(httpx.Request("GET", url))
    )
    return dominios


def test_trinta_pedidos_sincronos_dividem_quinze_e_quinze(yahoo):
    for _ in range(30):
        utils.fetch_with_retry(URL)
    assert yahoo == {"query1.finance.yahoo.com": 15, "query2.finance.yahoo.com": 15}


def test_trinta_pedidos_assincronos_dividem_quinze_e_quinze(yahoo):
    async def rodar():
        async with httpx.AsyncClient() as client:
            for _ in range(30):
                await utils.async_fetch_with_retry(URL, client=client)

    asyncio.run(rodar())
    assert yahoo == {"query1.finance.yahoo.com": 15, "query2.finance.yahoo.com": 15}


def test_query2_escrito_a_mao_passa_direto_e_nao_gira_o_contador(yahoo):
    utils.fetch_with_retry(URL.replace("query1", "query2"))
    assert utils._request_counter == 0
    assert yahoo == {"query2.finance.yahoo.com": 1}


def test_um_coletor_com_as_trinta_acoes_divide_quinze_e_quinze(yahoo):
    from app.collectors import falso_rompimento
    from app.collectors.highlights import TICKERS

    assert len(TICKERS) == 30
    falso_rompimento.fetch_yfinance()
    assert yahoo == {"query1.finance.yahoo.com": 15, "query2.finance.yahoo.com": 15}


def test_nenhum_coletor_alterna_o_subdominio_pelo_indice():
    padrao = re.compile(r"\"query[12]\" if")
    culpados = [
        arquivo.name
        for arquivo in sorted(COLETORES.glob("*.py"))
        if arquivo.name != "utils.py" and padrao.search(arquivo.read_text())
    ]
    assert culpados == []


def test_resposta_do_mt5_nao_gira_o_contador(monkeypatch, sem_espera):
    resposta = httpx.Response(
        200, json=_corpo_chart(), request=httpx.Request("GET", URL)
    )
    monkeypatch.setattr(mt5, "interceptar", lambda url: resposta)
    monkeypatch.setattr(utils, "_request_counter", 7)
    for _ in range(10):
        assert utils.fetch_with_retry(URL) is resposta
    assert utils._request_counter == 7


class RelogioFalso:
    def __init__(self, agora: float) -> None:
        self.agora = agora
        self.sonos: list[float] = []

    def time(self) -> float:
        return self.agora

    def sleep(self, segundos: float) -> None:
        self.sonos.append(segundos)


@pytest.fixture
def relogio(monkeypatch):
    falso = RelogioFalso(10.0)
    monkeypatch.setattr(utils, "_last_request_time", {})
    monkeypatch.setattr(utils.time, "time", falso.time)
    monkeypatch.setattr(utils.time, "sleep", falso.sleep)
    return falso


def test_duas_threads_ao_mesmo_tempo_ficam_a_dois_segundos(relogio):
    reservas: list[float] = []
    largada = threading.Barrier(2)

    def pedir():
        largada.wait()
        utils._enforce_rate_limit("exemplo.com")

    class Registro(dict):
        def __setitem__(self, chave, valor):
            reservas.append(valor)
            super().__setitem__(chave, valor)

    utils._last_request_time = Registro()
    threads = [threading.Thread(target=pedir) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(reservas) == 2
    assert abs(reservas[1] - reservas[0]) >= utils.MIN_DELAY


def test_uma_thread_mantem_a_espera_de_hoje(relogio):
    utils._enforce_rate_limit("exemplo.com")
    assert relogio.sonos == []

    relogio.agora = 11.0
    utils._enforce_rate_limit("exemplo.com")
    assert relogio.sonos == [pytest.approx(1.0)]


def test_pedido_dois_segundos_depois_nao_dorme(relogio):
    utils._enforce_rate_limit("exemplo.com")
    relogio.agora = 13.0
    utils._enforce_rate_limit("exemplo.com")
    assert relogio.sonos == []


def test_exemplo_da_spec_reserva_doze_e_catorze(relogio):
    utils._last_request_time["exemplo.com"] = 10.0
    relogio.agora = 10.5
    utils._enforce_rate_limit("exemplo.com")
    relogio.agora = 10.6
    utils._enforce_rate_limit("exemplo.com")
    assert utils._last_request_time["exemplo.com"] == pytest.approx(14.0)
    assert relogio.sonos == [pytest.approx(1.5), pytest.approx(3.4)]
