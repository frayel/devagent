"""Barra diária defasada do MT5 não vira cotação do dia.

Em 26/11/2026, às 12:05 BRT, com o pregão aberto, o terminal MT5 devolvia
como última barra diária a de 25/11. O card do Ibovespa mostrou 166.685
(fechamento de 25/11) enquanto o índice estava em 173.450, e a auditoria
reprovou `ibov.confere_com_fonte` (diferença de 3,86%). Passada a folga depois
da abertura, a série diária que não chega ao pregão do dia é recusada e a
coleta segue para o Yahoo.
"""

from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx
import pytest
import respx

from app.collectors import mt5, registro_fontes, utils
from app.collectors.utils import fetch_with_retry

BASE = "http://mt5.teste:8000/api/v1"
RATES = f"{BASE}/rates/from-pos"
BRT = timezone(timedelta(hours=-3))
URL_IBOV = (
    "https://query2.finance.yahoo.com/v8/finance/chart/%5EBVSP?range=1mo&interval=1d"
)


def em(dia: int, hora: int, minuto: int = 0, mes: int = 11) -> datetime:
    return datetime(2026, mes, dia, hora, minuto, tzinfo=BRT)


@pytest.fixture
def mt5_ligado(monkeypatch):
    monkeypatch.setenv("MT5_API_URL", BASE)
    monkeypatch.setenv("MT5_API_KEY", "chave")
    monkeypatch.setattr(utils, "MIN_DELAY", 0.0)
    monkeypatch.setattr(mt5, "INTERVALO", 0.0)
    monkeypatch.setattr(mt5, "CONFERIR_DEFASAGEM", True)


def relogio(monkeypatch, agora: datetime) -> None:
    monkeypatch.setattr(mt5, "_agora", lambda: agora)


def barras_ate(ultimo: date, n: int = 30) -> list[dict]:
    dias: list[date] = []
    d = ultimo
    while len(dias) < n:
        if d.weekday() < 5:
            dias.append(d)
        d -= timedelta(days=1)
    dias.reverse()
    return [
        {
            "time": datetime.combine(d, datetime.min.time()).isoformat(),
            "open": 160000.0 + i,
            "high": 160000.5 + i,
            "low": 159999.5 + i,
            "close": 160000.25 + i,
            "tick_volume": 10,
            "real_volume": 1000,
        }
        for i, d in enumerate(dias)
    ]


def barras_m15(dia: date, ate: str, desde: str = "10:00") -> list[dict]:
    """Barras M15 do dia no relógio do servidor (BRT), de `desde` até `ate`."""
    inicio = datetime.combine(dia, datetime.strptime(desde, "%H:%M").time())
    fim = datetime.combine(dia, datetime.strptime(ate, "%H:%M").time())
    lista = []
    hora = inicio
    while hora <= fim:
        lista.append(
            {
                "time": hora.isoformat(),
                "open": 176400.0,
                "high": 176410.0,
                "low": 176390.0,
                "close": 176407.0,
                "tick_volume": 10,
                "real_volume": 1000,
            }
        )
        hora += timedelta(minutes=15)
    return lista


def servidor(diarias: list[dict], m15: list[dict]):
    """Rota da mt5api que responde conforme o timeframe pedido."""

    def responder(request: httpx.Request) -> httpx.Response:
        dados: list[dict[str, Any]] = (
            m15 if request.url.params.get("timeframe") == "M15" else diarias
        )
        return httpx.Response(200, json={"data": dados})

    return respx.get(RATES).mock(side_effect=responder)


@pytest.mark.parametrize(
    "agora, esperado",
    [
        (em(26, 12, 5), date(2026, 11, 26)),  # pregão aberto
        (em(26, 10, 15), date(2026, 11, 26)),  # fim da folga
        (em(26, 10, 14), date(2026, 11, 25)),  # barra do dia ainda pode faltar
        (em(26, 8, 0), date(2026, 11, 25)),  # antes da abertura
        (em(26, 20, 0), date(2026, 11, 26)),  # depois do fechamento
        (em(28, 11, 0), date(2026, 11, 27)),  # sábado: sexta
        (em(23, 9, 0), date(2026, 11, 19)),  # segunda cedo, depois do feriado de 20/11
    ],
)
def test_pregao_esperado(agora, esperado):
    assert mt5.pregao_esperado(agora) == esperado


def test_defasagem_texto():
    assert mt5.defasagem(date(2026, 11, 26), em(26, 12, 5)) is None
    assert mt5.defasagem(date(2026, 11, 25), em(26, 12, 5)) == (
        "barra diária defasada (última 25/11/2026; pregão esperado 26/11/2026)"
    )


@respx.mock
def test_barra_de_ontem_com_pregao_aberto_vai_para_o_yahoo(mt5_ligado, monkeypatch):
    relogio(monkeypatch, em(26, 12, 5))
    rota = respx.get(RATES).mock(
        return_value=httpx.Response(200, json={"data": barras_ate(date(2026, 11, 25))})
    )
    yahoo = respx.get(url__regex=r"https://query[12]\.finance\.yahoo\.com.*").mock(
        return_value=httpx.Response(200, json={"chart": {"result": [], "error": None}})
    )

    resp = fetch_with_retry(URL_IBOV)

    assert rota.called
    assert yahoo.called
    assert resp.headers.get("X-Fonte") != "mt5"
    fonte = registro_fontes.fontes()[registro_fontes.MT5]
    assert "barra diária defasada" in (fonte.ultimo_erro or "")
    assert fonte.graves[-1] is False

    # O símbolo fica em pausa: a rodada seguinte não pede as barras de novo.
    mt5._cache.clear()
    fetch_with_retry(URL_IBOV)
    assert rota.call_count == 1


@respx.mock
def test_barra_do_dia_continua_no_mt5(mt5_ligado, monkeypatch):
    relogio(monkeypatch, em(26, 12, 5))
    servidor(barras_ate(date(2026, 11, 26)), barras_m15(date(2026, 11, 26), "11:45"))
    yahoo = respx.get(url__regex=r"https://query[12]\.finance\.yahoo\.com.*")

    resp = fetch_with_retry(URL_IBOV)

    assert not yahoo.called
    assert resp.headers["X-Fonte"] == "mt5"
    meta = resp.json()["chart"]["result"][0]["meta"]
    assert meta["regularMarketPrice"] == 160000.25 + 29


@respx.mock
def test_antes_da_folga_a_barra_de_ontem_vale(mt5_ligado, monkeypatch):
    relogio(monkeypatch, em(26, 9, 30))
    respx.get(RATES).mock(
        return_value=httpx.Response(200, json={"data": barras_ate(date(2026, 11, 25))})
    )
    yahoo = respx.get(url__regex=r"https://query[12]\.finance\.yahoo\.com.*")

    resp = fetch_with_retry(URL_IBOV)

    assert not yahoo.called
    assert resp.headers["X-Fonte"] == "mt5"


@respx.mock
def test_ibovespa_com_mt5_parado_grava_o_valor_do_yahoo(mt5_ligado, monkeypatch):
    """Ponta a ponta no coletor: o card leva o valor do dia, não o de ontem."""
    from app.collectors import ibovespa
    from app.database import get_latest_ibovespa_data

    relogio(monkeypatch, em(26, 12, 5))
    respx.get(RATES).mock(
        return_value=httpx.Response(200, json={"data": barras_ate(date(2026, 11, 25))})
    )
    datas = [date(2026, 11, d) for d in (19, 23, 24, 25, 26)]
    fechamentos = [166376.0, 164796.0, 164090.0, 166685.0, 173450.1]
    corpo = {
        "chart": {
            "result": [
                {
                    "meta": {
                        "symbol": "^BVSP",
                        "regularMarketPrice": 173450.1,
                        "regularMarketTime": int(em(26, 11, 51).timestamp()),
                        "chartPreviousClose": 167538.0,
                        "previousClose": 166685.0,
                    },
                    "timestamp": [
                        int(
                            datetime(
                                d.year, d.month, d.day, 13, tzinfo=timezone.utc
                            ).timestamp()
                        )
                        for d in datas
                    ],
                    "indicators": {"quote": [{"close": fechamentos}]},
                }
            ],
            "error": None,
        }
    }
    respx.get(url__regex=r"https://query[12]\.finance\.yahoo\.com.*").mock(
        return_value=httpx.Response(200, json=corpo)
    )

    assert ibovespa.collect_and_save()
    dado = get_latest_ibovespa_data()
    assert dado is not None
    assert dado.current_price == pytest.approx(173450.1)
    assert dado.fonte != "mt5"


# --------------------------------------------------------------------------
# Terminal parado no meio do pregão (auditoria de 01/12/2026)
#
# O terminal parou de atualizar por volta das 13h30 BRT. A barra D1 do dia já
# existia, então `defasagem` aceitava a série, e o card do Ibovespa mostrou até
# depois do fechamento 176.407 (-1,09%) contra 174.680 (-2,06%) do Yahoo.
# --------------------------------------------------------------------------


def fim(dia: int, hora: int, minuto: int = 0) -> datetime:
    return em(dia, hora, minuto, mes=12)


@pytest.mark.parametrize(
    "ultima_intradia, agora, recusa",
    [
        (fim(1, 13, 45), fim(1, 18, 0), True),  # o caso de 01/12
        (fim(1, 13, 45), fim(1, 14, 15), False),  # 30 min: dentro da folga
        (fim(1, 13, 45), fim(1, 14, 16), True),  # passou da folga
        (fim(1, 17, 0), fim(1, 22, 0), False),  # foi até o fechamento
        (fim(1, 16, 30), fim(1, 22, 0), False),  # 30 min antes do fechamento
        (fim(1, 16, 15), fim(1, 22, 0), True),  # parou antes do fim do pregão
        (None, fim(1, 18, 0), False),  # sem barra intradiária: não há como julgar
        (fim(1, 9, 0), fim(1, 10, 10), False),  # antes da folga da abertura
    ],
)
def test_parada_intradia(ultima_intradia, agora, recusa):
    motivo = mt5.parada_intradia(date(2026, 12, 1), ultima_intradia, agora)
    assert (motivo is not None) is recusa


def test_parada_intradia_texto_e_outro_dia():
    assert mt5.parada_intradia(date(2026, 12, 1), fim(1, 13, 45), fim(1, 18, 0)) == (
        "terminal parado no pregão (última barra intradiária termina às 13:45 "
        "BRT de 01/12/2026)"
    )
    # Barra diária de um pregão anterior é com `defasagem`, não com esta regra.
    assert (
        mt5.parada_intradia(date(2026, 11, 30), fim(1, 13, 45), fim(1, 18, 0)) is None
    )
    # Sábado: a série de sexta não é julgada pela barra intradiária.
    assert mt5.parada_intradia(date(2026, 12, 5), fim(5, 9, 0), fim(5, 18, 0)) is None


@respx.mock
def test_terminal_parado_as_13h30_vai_para_o_yahoo(mt5_ligado, monkeypatch):
    relogio(monkeypatch, fim(1, 18, 0))
    rota = servidor(
        barras_ate(date(2026, 12, 1)), barras_m15(date(2026, 12, 1), "13:30")
    )
    yahoo = respx.get(url__regex=r"https://query[12]\.finance\.yahoo\.com.*").mock(
        return_value=httpx.Response(200, json={"chart": {"result": [], "error": None}})
    )

    resp = fetch_with_retry(URL_IBOV)

    assert yahoo.called
    assert resp.headers.get("X-Fonte") != "mt5"
    fonte = registro_fontes.fontes()[registro_fontes.MT5]
    assert "terminal parado no pregão" in (fonte.ultimo_erro or "")
    assert "13:45" in (fonte.ultimo_erro or "")
    assert fonte.graves[-1] is False

    # O símbolo fica em pausa: a rodada seguinte não pede as barras de novo.
    chamadas = rota.call_count
    mt5._cache.clear()
    fetch_with_retry(URL_IBOV)
    timeframes = [c.request.url.params.get("timeframe") for c in rota.calls]
    assert timeframes[chamadas:].count("D1") == 0


@respx.mock
def test_terminal_em_dia_apos_o_fechamento_continua_no_mt5(mt5_ligado, monkeypatch):
    relogio(monkeypatch, fim(1, 18, 0))
    servidor(barras_ate(date(2026, 12, 1)), barras_m15(date(2026, 12, 1), "16:45"))
    yahoo = respx.get(url__regex=r"https://query[12]\.finance\.yahoo\.com.*")

    resp = fetch_with_retry(URL_IBOV)

    assert not yahoo.called
    assert resp.headers["X-Fonte"] == "mt5"


@respx.mock
def test_referencia_intradia_e_pedida_uma_vez_para_varios_simbolos(
    mt5_ligado, monkeypatch
):
    """O Ibovespa em M15 serve de termômetro do terminal, com o cache curto."""
    relogio(monkeypatch, fim(1, 12, 0))
    rota = servidor(
        barras_ate(date(2026, 12, 1)), barras_m15(date(2026, 12, 1), "11:45")
    )

    for simbolo in ("PETR4", "VALE3", "ITUB4"):
        mt5.barras(simbolo, "D1")

    pedidos = [
        (c.request.url.params.get("symbol"), c.request.url.params.get("timeframe"))
        for c in rota.calls
    ]
    assert pedidos.count(("IBOV", "M15")) == 1
    assert len(pedidos) == 4


@respx.mock
def test_sem_m15_para_conferir_o_sistema_diz(mt5_ligado, monkeypatch):
    """Em 03/12/2026 o terminal parou por volta das 13h50 BRT, a série diária
    passou e o card do Ibovespa mostrou 171.687 (−0,54%) depois do fechamento,
    contra 170.722 (−1,10%) no Yahoo, com o /sistema dizendo "80 de 80 chamadas
    ok". Quando a barra M15 de referência não vem, a série continua passando
    (fix de 02/12), mas a conferência que não aconteceu fica registrada no item
    *MetaTrader 5*, uma vez por pausa do símbolo de referência."""
    relogio(monkeypatch, fim(3, 18, 0))
    diarias = barras_ate(date(2026, 12, 3))

    def responder(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("timeframe") == "M15":
            return httpx.Response(503, json={"detail": "sem histórico"})
        return httpx.Response(200, json={"data": diarias})

    respx.get(RATES).mock(side_effect=responder)
    antes = registro_fontes.fontes().get(registro_fontes.MT5)
    falhas, sucessos = (antes.falhas, antes.sucessos) if antes else (0, 0)

    for simbolo in ("IBOV", "PETR4", "VALE3"):
        mt5.barras(simbolo, "D1")

    fonte = registro_fontes.fontes()[registro_fontes.MT5]
    assert fonte.falhas - falhas == 1
    assert fonte.sucessos - sucessos == 3
    assert "sem barra M15 de IBOV" in (fonte.ultimo_erro or "")
    assert "HTTP 503" in (fonte.ultimo_erro or "")
    assert not any(fonte.graves[-4:])


@respx.mock
def test_conferencia_feita_nao_registra_falha(mt5_ligado, monkeypatch):
    relogio(monkeypatch, fim(3, 18, 0))
    servidor(barras_ate(date(2026, 12, 3)), barras_m15(date(2026, 12, 3), "16:45"))
    antes = registro_fontes.fontes().get(registro_fontes.MT5)
    falhas = antes.falhas if antes else 0

    mt5.barras("PETR4", "D1")

    assert registro_fontes.fontes()[registro_fontes.MT5].falhas == falhas
