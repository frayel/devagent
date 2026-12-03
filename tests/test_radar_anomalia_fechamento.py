import json
from datetime import date, datetime, timedelta, timezone

import pytest

from app.collectors import radar_anomalia_fechamento as coletor
from app.collectors.radar_anomalia_fechamento import (
    anomalia_do_ultimo_pregao,
    collect_and_save,
)
from app.database import get_latest_radar_anomalia_fechamento_data
from app.services.radar_anomalia_fechamento import get_radar_anomalia_fechamento_view

BRT = timezone(timedelta(hours=-3))


@pytest.fixture(autouse=True)
def _sem_memo():
    coletor._memo.clear()
    yield
    coletor._memo.clear()


def _ts(dia: date, hora: int, minuto: int) -> int:
    return int(
        datetime(dia.year, dia.month, dia.day, hora, minuto, tzinfo=BRT).timestamp()
    )


def _bloco(simbolo: str, barras: list[tuple[date, int, int, float]]) -> dict:
    return {
        "meta": {"symbol": simbolo},
        "timestamp": [_ts(d, h, m) for d, h, m, _ in barras],
        "indicators": {"quote": [{"close": [c for *_, c in barras]}]},
    }


ONTEM = date(2026, 12, 2)
HOJE = date(2026, 12, 3)


def _pregao_de_ontem(antes: float, leilao: float, final: float) -> list:
    # Formato real do Yahoo em 02/12: a barra das 16:55 é o leilão e a das
    # 17:00, com volume zero, repete o preço final.
    return [
        (ONTEM, 16, 45, antes - 0.05),
        (ONTEM, 16, 50, antes),
        (ONTEM, 16, 55, leilao),
        (ONTEM, 17, 0, final),
    ]


class _Resposta:
    def __init__(self, corpo):
        self._corpo = corpo

    def json(self):
        return self._corpo


def _fetch_falso(blocos: dict[str, dict], urls: list[str]):
    def fetch(url, client=None, **_):
        urls.append(url)
        simbolo = url.split("/chart/")[1].split("?")[0]
        bloco = blocos.get(simbolo)
        return _Resposta({"chart": {"result": [bloco] if bloco else None}})

    return fetch


def _congelar_hoje(monkeypatch, dia: date):
    class _Agora(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(dia.year, dia.month, dia.day, 11, 0, tzinfo=BRT).astimezone(
                tz
            )

    monkeypatch.setattr(coletor, "datetime", _Agora)


def test_compara_1650_com_o_fechamento_final_de_ontem():
    barras = _pregao_de_ontem(antes=10.0, leilao=10.6, final=10.6)
    # Barras de hoje não entram: o leilão é o do último pregão encerrado.
    barras += [(HOJE, 10, 0, 12.0), (HOJE, 10, 5, 12.5)]
    alerta = anomalia_do_ultimo_pregao(_bloco("PETR4.SA", barras), HOJE)
    assert alerta == {
        "ticker": "PETR4",
        "diferenca_pct": pytest.approx(6.0),
        "preco_antes": 10.0,
        "fechamento": 10.6,
    }


def test_as_duas_ultimas_barras_nao_sao_o_leilao():
    # O cálculo antigo comparava as duas últimas barras da série: 16:55 contra
    # 17:00, o leilão contra ele mesmo. A anomalia de 16:50 sumia.
    alerta = anomalia_do_ultimo_pregao(
        _bloco("VALE3.SA", _pregao_de_ontem(antes=50.0, leilao=51.0, final=51.0)), HOJE
    )
    assert alerta["diferenca_pct"] == pytest.approx(2.0)


def test_sem_barra_das_1650_nao_inventa_anomalia():
    bloco = _bloco("ITUB4.SA", [(ONTEM, 17, 0, 30.0), (ONTEM, 17, 5, 31.0)])
    assert anomalia_do_ultimo_pregao(bloco, HOJE) is None


def test_um_simbolo_por_chamada_e_grava_o_radar(monkeypatch):
    _congelar_hoje(monkeypatch, HOJE)
    urls: list[str] = []
    blocos = {
        "PETR4.SA": _bloco("PETR4.SA", _pregao_de_ontem(10.0, 10.5, 10.5)),
        "VALE3.SA": _bloco("VALE3.SA", _pregao_de_ontem(50.0, 50.1, 50.1)),
    }
    monkeypatch.setattr(coletor, "fetch_with_retry", _fetch_falso(blocos, urls))

    assert collect_and_save() is True

    assert urls and all("," not in u.split("/chart/")[1] for u in urls)
    assert len(urls) == len(coletor.TICKERS)
    data = get_latest_radar_anomalia_fechamento_data()
    alertas = json.loads(data.alertas_json)
    assert [a["ticker"] for a in alertas] == ["PETR4"]
    view = get_radar_anomalia_fechamento_view()
    assert view["fonte"] == "yfinance"
    assert view["alertas"][0]["preco_antes"] == 10.0


def test_sem_anomalia_grava_lista_vazia(monkeypatch):
    # Antes, sem anomalia, nada era gravado e o card ficava "indisponível".
    _congelar_hoje(monkeypatch, HOJE)
    blocos = {"PETR4.SA": _bloco("PETR4.SA", _pregao_de_ontem(10.0, 10.01, 10.01))}
    monkeypatch.setattr(coletor, "fetch_with_retry", _fetch_falso(blocos, []))

    assert collect_and_save() is True
    assert get_radar_anomalia_fechamento_view()["alertas"] == []


def test_ninguem_respondeu_nao_grava(monkeypatch):
    _congelar_hoje(monkeypatch, HOJE)
    monkeypatch.setattr(coletor, "fetch_with_retry", _fetch_falso({}, []))
    assert collect_and_save() is False


def test_rodada_seguinte_do_dia_nao_busca_de_novo(monkeypatch):
    _congelar_hoje(monkeypatch, HOJE)
    urls: list[str] = []
    blocos = {
        t: _bloco(t, _pregao_de_ontem(10.0, 10.5, 10.5))
        for t in (f"{x}.SA" for x in coletor.TICKERS)
    }
    monkeypatch.setattr(coletor, "fetch_with_retry", _fetch_falso(blocos, urls))

    assert collect_and_save() is True
    chamadas = len(urls)
    assert collect_and_save() is True
    assert len(urls) == chamadas


def test_rodada_com_falha_busca_de_novo(monkeypatch):
    _congelar_hoje(monkeypatch, HOJE)
    urls: list[str] = []
    blocos = {"PETR4.SA": _bloco("PETR4.SA", _pregao_de_ontem(10.0, 10.5, 10.5))}
    monkeypatch.setattr(coletor, "fetch_with_retry", _fetch_falso(blocos, urls))

    assert collect_and_save() is True
    chamadas = len(urls)
    assert collect_and_save() is True
    assert len(urls) == 2 * chamadas


def test_radar_anomalia_fechamento_vazio():
    from app.banco import get_connection as get_banco_connection

    conn, _ = get_banco_connection()
    cursor = conn.cursor()
    cursor.execute(
        "DELETE FROM snapshots_paineis WHERE painel = 'radar_anomalia_fechamento'"
    )
    conn.commit()
    conn.close()
    view = get_radar_anomalia_fechamento_view()
    assert view == {}
