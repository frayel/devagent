"""O spark grava no cache de séries, e o cache só responde pela janela que cobre.

*Correções* do BACKLOG: `series_diarias` guarda barras por papel e pregão, sem
a janela do pedido que as gravou. Antes, o spark não gravava nada (o item
aninhado não tinha `indicators` no topo), e gravar sem conferir a janela
deixaria os 10 pregões do `faca_caindo` responderem ao pedido de 3 meses da
`assimetria_risco_retorno`, que descarta série com menos de 30 pregões.

Os testes usam o banco SQLite do teste e o relógio real: as datas das barras
saem do calendário da B3 a partir do pregão mais novo que a série pode ter.
"""

from datetime import datetime, timedelta, timezone

import httpx
import pytest

import app.database as db
from app.banco import gravar_serie
from app.calendario import pregao_anterior
from app.collectors.utils import (
    fetch_historico_diario_yfinance_chart,
    fetch_historico_diario_yfinance_spark,
)


def _pregoes(n: int) -> list:
    """Os `n` pregões mais novos que uma série diária pode trazer agora."""
    d = db._ultimo_pregao_da_serie(datetime.now(timezone.utc))
    datas = [d]
    for _ in range(n - 1):
        d = pregao_anterior(d)
        datas.append(d)
    return sorted(datas)


def _ts(d) -> int:
    return int(datetime(d.year, d.month, d.day, 13, tzinfo=timezone.utc).timestamp())


def _spark_plano(simbolo: str, datas: list) -> dict:
    """Formato que o Yahoo devolve desde 03/12/2026: só fechamentos."""
    return {
        f"{simbolo}.SA": {
            "symbol": f"{simbolo}.SA",
            "timestamp": [_ts(d) for d in datas],
            "close": [10.0 + i for i in range(len(datas))],
        }
    }


@pytest.fixture
def rede(monkeypatch):
    estado: dict = {"resposta": {}, "urls": []}

    def fetch_with_retry(url, client=None, **k):
        estado["urls"].append(url)
        return httpx.Response(200, json=estado["resposta"])

    db._historico_diario_cache.clear()
    monkeypatch.setattr("app.collectors.utils.fetch_with_retry", fetch_with_retry)
    monkeypatch.setattr("app.database.is_simbolo_suspenso", lambda *a: False)
    monkeypatch.setattr("app.database.registrar_falha_simbolo", lambda *a, **k: None)
    yield estado
    db._historico_diario_cache.clear()


def test_spark_grava_e_o_mesmo_pedido_sai_do_cache(rede):
    datas = _pregoes(10)
    rede["resposta"] = _spark_plano("PETR4", datas)

    primeiro = fetch_historico_diario_yfinance_spark(
        ["PETR4"], "10d", "1d", httpx.Client()
    )
    segundo = fetch_historico_diario_yfinance_spark(
        ["PETR4"], "10d", "1d", httpx.Client()
    )

    assert len(rede["urls"]) == 1
    assert segundo[0]["symbol"] == "PETR4"
    assert (
        segundo[0]["indicators"]["quote"][0]["close"]
        == primeiro[0]["indicators"]["quote"][0]["close"]
    )


def test_janela_curta_gravada_nao_responde_ao_pedido_longo(rede):
    rede["resposta"] = _spark_plano("PETR4", _pregoes(10))
    fetch_historico_diario_yfinance_spark(["PETR4"], "10d", "1d", httpx.Client())

    rede["resposta"] = _spark_plano("PETR4", _pregoes(60))
    itens = fetch_historico_diario_yfinance_spark(
        ["PETR4"], "3mo", "1d", httpx.Client()
    )

    assert len(rede["urls"]) == 2
    assert "range=3mo" in rede["urls"][1]
    assert len(itens[0]["indicators"]["quote"][0]["close"]) == 60


def test_janela_longa_gravada_responde_ao_pedido_curto_so_com_a_janela(rede):
    rede["resposta"] = _spark_plano("PETR4", _pregoes(70))
    fetch_historico_diario_yfinance_spark(["PETR4"], "3mo", "1d", httpx.Client())

    itens = fetch_historico_diario_yfinance_spark(
        ["PETR4"], "10d", "1d", httpx.Client()
    )

    assert len(rede["urls"]) == 1
    assert len(itens[0]["indicators"]["quote"][0]["close"]) == 10


def test_serie_com_pregao_faltando_nao_cobre():
    datas = _pregoes(10)
    barras = [{"data": d.isoformat(), "close": 10.0} for d in datas]
    primeiro = datas[0]

    assert db.serie_cobre("PETR4", barras, primeiro)
    assert not db.serie_cobre("PETR4", barras[:4] + barras[5:], primeiro)
    assert not db.serie_cobre("PETR4", barras[1:], primeiro)
    assert not db.serie_cobre("PETR4", barras, None)
    # Índice estrangeiro não segue o calendário da B3: só o começo conta.
    assert db.serie_cobre("^GSPC", barras[:4] + barras[5:], primeiro)


def test_fechamento_do_spark_nao_responde_ao_chart(rede):
    """O `chart` lê abertura, máxima e volume, que o spark plano não grava."""
    datas = _pregoes(5)
    gravar_serie("VALE3", [{"data": d.isoformat(), "close": 50.0} for d in datas])
    rede["resposta"] = {
        "chart": {
            "result": [
                {
                    "timestamp": [_ts(d) for d in datas],
                    "indicators": {
                        "quote": [
                            {
                                "close": [51.0] * 5,
                                "open": [50.0] * 5,
                                "high": [52.0] * 5,
                                "low": [49.0] * 5,
                                "volume": [1000] * 5,
                            }
                        ]
                    },
                }
            ]
        }
    }

    item = fetch_historico_diario_yfinance_chart("VALE3", "5d", "1d", httpx.Client())

    assert len(rede["urls"]) == 1
    assert item["indicators"]["quote"][0]["low"] == [49.0] * 5
    # Com o OHLC gravado pelo `chart`, o próximo pedido sai do cache.
    fetch_historico_diario_yfinance_chart("VALE3", "5d", "1d", httpx.Client())
    assert len(rede["urls"]) == 1


def test_barra_sem_ohlc_vira_none_e_nao_zero():
    hoje = datetime.now(timezone.utc).date()
    ontem = hoje - timedelta(days=1)
    gravar_serie(
        "ITSA4",
        [
            {
                "data": ontem.isoformat(),
                "close": 10.0,
                "open": 9.0,
                "high": 11.0,
                "low": 8.0,
                "volume": 100,
            },
            {"data": hoje.isoformat(), "close": 10.5},
        ],
    )
    db._historico_diario_cache.clear()

    quote = db.get_historico_diario(["ITSA4"], "5d", "1d", max_age_minutes=10**6)[
        "ITSA4"
    ]["indicators"]["quote"][0]

    assert quote["low"] == [8.0, None]


def test_quem_le_o_meta_nao_passa_pelo_cache(rede, monkeypatch):
    chamadas = []
    monkeypatch.setattr(
        "app.database.get_historico_diario",
        lambda *a, **k: chamadas.append(a) or {},
    )
    rede["resposta"] = _spark_plano("BBAS3", _pregoes(1))

    fetch_historico_diario_yfinance_spark(
        ["BBAS3"], "1d", "1d", httpx.Client(), usar_cache=False
    )

    assert chamadas == []
    assert len(rede["urls"]) == 1
