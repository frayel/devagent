"""Aceite da spec 210: o Clima Global guarda a leitura da abertura do pregão.

Sem rede: o Yahoo é mockado por `respx`, o banco é o temporário do
`conftest.py` e o relógio do coletor e da página é fixado. As leituras são as
do exemplo da spec (pregão de 03/12/2026, BRT = UTC−3).
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import pytest
import respx
from fastapi.testclient import TestClient

import app.collectors.clima_global as clima_global
from app.banco import gravar_snapshot, ler_snapshot
from devagent.aceite import exigir_spec_done

BRT = timezone(timedelta(hours=-3))
DIA = datetime(2026, 12, 3).date()
ES = re.compile(r"https://query[12]\.finance\.yahoo\.com/v8/finance/chart/ES=F.*")
VIX = re.compile(r"https://query[12]\.finance\.yahoo\.com/v8/finance/chart/\^VIX.*")

# (hora BRT, fechamentos do ES=F, fechamentos do ^VIX)
LEITURA_0950 = (
    datetime(2026, 12, 3, 9, 50, tzinfo=BRT),
    [5000.0, 5010.0],
    [15.0, 14.85],
)
LEITURA_1005 = (
    datetime(2026, 12, 3, 10, 5, tzinfo=BRT),
    [5000.0, 5012.5],
    [15.0, 14.7],
)
LEITURA_1420 = (
    datetime(2026, 12, 3, 14, 20, tzinfo=BRT),
    [5000.0, 4960.0],
    [15.0, 15.75],
)
LEITURA_1600 = (
    datetime(2026, 12, 3, 16, 0, tzinfo=BRT),
    [5000.0, 5030.0],
    [15.0, 14.0],
)


def test_aceite_210_spec_done():
    exigir_spec_done("210")


def _chart(fechamentos: list[float]) -> dict:
    return {
        "chart": {
            "result": [
                {
                    "meta": {"chartPreviousClose": fechamentos[0]},
                    "indicators": {"quote": [{"close": fechamentos}]},
                }
            ]
        }
    }


def _relogio(monkeypatch, alvo: str, quando: datetime) -> None:
    class Relogio(datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[override]
            return quando if tz is None else quando.astimezone(tz)

    monkeypatch.setattr(alvo, Relogio)


def _ler(monkeypatch, leitura) -> None:
    quando, es, vix = leitura
    _relogio(monkeypatch, "app.collectors.clima_global.datetime", quando)
    with respx.mock:
        respx.get(ES).respond(json=_chart(es))
        respx.get(VIX).respond(json=_chart(vix))
        assert clima_global.collect_and_save() is True


def _snapshot(dia=DIA) -> dict:
    payload = ler_snapshot("clima_global", dia)
    assert payload is not None
    return payload


def _tres_leituras(monkeypatch) -> None:
    for leitura in (LEITURA_0950, LEITURA_1005, LEITURA_1420):
        _ler(monkeypatch, leitura)


def test_tres_leituras_guardam_a_abertura_das_10h05(setup_db, monkeypatch):
    _tres_leituras(monkeypatch)
    payload = _snapshot()
    assert payload["status"] == "Aversão a Risco"
    abertura = payload["abertura"]
    assert abertura["status"] == "Neutro"
    assert abertura["sp500_pct"] == pytest.approx(0.25)
    assert abertura["vix_pct"] == pytest.approx(-2.0)
    assert datetime.fromisoformat(abertura["timestamp"]) == datetime(
        2026, 12, 3, 13, 5, tzinfo=timezone.utc
    )


def test_so_a_leitura_antes_das_10h_deixa_abertura_nula(setup_db, monkeypatch):
    _ler(monkeypatch, LEITURA_0950)
    assert _snapshot()["abertura"] is None


def test_leitura_posterior_nao_muda_a_abertura(setup_db, monkeypatch):
    _tres_leituras(monkeypatch)
    antes = _snapshot()["abertura"]
    _ler(monkeypatch, LEITURA_1600)
    depois = _snapshot()
    assert depois["abertura"] == antes
    assert depois["status"] == "Apetite a Risco"


def test_outro_pregao_comeca_abertura_nova(setup_db, monkeypatch):
    _tres_leituras(monkeypatch)
    outro = (datetime(2026, 12, 4, 10, 30, tzinfo=BRT), [5000.0, 5010.0], [15.0, 14.85])
    _ler(monkeypatch, outro)
    abertura = _snapshot(datetime(2026, 12, 4).date())["abertura"]
    assert datetime.fromisoformat(abertura["timestamp"]) == datetime(
        2026, 12, 4, 13, 30, tzinfo=timezone.utc
    )
    assert _snapshot()["abertura"]["status"] == "Neutro"


@pytest.fixture
def pagina(monkeypatch):
    """`/` e `/api/snapshot` às 14h30 BRT de 03/12/2026, pregão aberto."""

    class Mercado:
        def mercado_aberto(self, dt):
            return True

        def pregao_corrente(self, dt):
            return DIA

        def ultimo_pregao_fechado(self, dt):
            return datetime(2026, 12, 2).date()

    monkeypatch.setattr("app.main.calendario", Mercado())
    monkeypatch.setattr(
        "app.main.obter_pregoes_disponiveis", lambda *a, **k: ["2026-12-03"]
    )
    monkeypatch.delenv("CONSULTOR_SENHA", raising=False)
    _relogio(
        monkeypatch, "app.main.datetime", datetime(2026, 12, 3, 14, 30, tzinfo=BRT)
    )
    from app.main import app

    return TestClient(app)


def _card(html: str) -> str:
    inicio = html.index("painel-clima-global")
    return html[inicio : html.index("</section>", inicio)]


def test_card_mostra_a_virada_desde_a_abertura(setup_db, monkeypatch, pagina):
    _tres_leituras(monkeypatch)
    resposta = pagina.get("/")
    assert resposta.status_code == 200
    card = _card(resposta.text)
    assert "Na abertura (10h05)" in card
    assert "Neutro" in card
    assert "agora (14h20)" in card
    assert '<span class="texto-baixa">Defensivo</span>' in card


def test_card_sem_virada(setup_db, monkeypatch, pagina):
    _ler(monkeypatch, LEITURA_1005)
    mesmo_estado = (
        datetime(2026, 12, 3, 14, 20, tzinfo=BRT),
        [5000.0, 5010.0],
        [15.0, 14.85],
    )
    _ler(monkeypatch, mesmo_estado)
    card = _card(pagina.get("/").text)
    assert "Desde a abertura (10h05): Neutro, sem virada" in card
    assert "Na abertura (" not in card


def test_linha_some_quando_a_abertura_e_a_leitura_atual(setup_db, monkeypatch, pagina):
    _ler(monkeypatch, LEITURA_1005)
    card = _card(pagina.get("/").text)
    assert "Na abertura (" not in card
    assert "Desde a abertura" not in card


def test_snapshot_no_formato_anterior_nao_mostra_a_linha(setup_db, pagina):
    gravar_snapshot(
        "clima_global",
        DIA,
        "ao_vivo",
        "yfinance",
        {
            "timestamp": "2026-12-03T17:20:00+00:00",
            "sp500_pct": -0.8,
            "vix_pct": 5.0,
            "status": "Aversão a Risco",
            "fonte": "yfinance",
        },
    )
    resposta = pagina.get("/")
    assert resposta.status_code == 200
    card = _card(resposta.text)
    assert "Defensivo" in card
    assert "Na abertura (" not in card
    assert "Desde a abertura" not in card
    assert (
        pagina.get("/api/snapshot").json()["paineis"]["clima_global"]["abertura"]
        is None
    )


def test_api_snapshot_publica_a_abertura(setup_db, monkeypatch, pagina):
    _tres_leituras(monkeypatch)
    clima = pagina.get("/api/snapshot").json()["paineis"]["clima_global"]
    assert clima["abertura"]["status"] == "Neutro"
    assert clima["abertura"]["coletado_em"] == "03/12/2026 10:05:00 BRT"
    assert clima["abertura"]["sp500_pct"] == pytest.approx(0.25)
    assert clima["coletado_em"] == "03/12/2026 14:20:00 BRT"


def test_pregao_passado_usa_no_fechamento(setup_db, monkeypatch, pagina):
    monkeypatch.setattr(
        "app.main.obter_pregoes_disponiveis",
        lambda *a, **k: ["2026-12-03", "2026-12-02"],
    )
    gravar_snapshot(
        "clima_global",
        datetime(2026, 12, 2).date(),
        "fechado",
        "yfinance",
        {
            "timestamp": "2026-12-02T21:15:00+00:00",
            "sp500_pct": -0.8,
            "vix_pct": 5.0,
            "status": "Aversão a Risco",
            "fonte": "yfinance",
            "abertura": {
                "timestamp": "2026-12-02T13:02:00+00:00",
                "sp500_pct": 0.1,
                "vix_pct": -0.5,
                "status": "Neutro",
            },
        },
    )
    card = _card(pagina.get("/?data=2026-12-02").text)
    assert "Na abertura (10h02)" in card
    assert "no fechamento (18h15)" in card
    assert "agora (" not in card
