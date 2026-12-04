"""Os coletores que só usam fechamentos leem o spark plano do Yahoo.

Desde pelo menos 03/12/2026 o Yahoo responde o `/v8/finance/spark` como
`{"PETR4.SA": {"timestamp": [...], "close": [...], ...}}`, sem `spark.result`.
Os coletores que liam `spark.result` direto voltavam vazios quando o
MetaTrader 5 não atendia (*Correções* do BACKLOG). Aqui o Yahoo falso de
`tests/yahoo_falso.py` responde nesse formato, e cada coletor tem de gravar o
painel.
"""

from __future__ import annotations

import ast
import pathlib
from urllib.parse import urlparse

import httpx
import pytest

from app.collectors import (
    apetite_risco,
    atrasadas_rally,
    coesao,
    concentracao,
    correlacao_di,
    dolar_correlation,
    escudo_quedas,
    forca_relativa,
    highlights,
    motores_indice,
    radar_congestionamento,
    radar_inflexao,
    rotacao_capital,
    sensibilidade_juros,
    sobrevivencia_semanal,
    variacao_subita,
)
from app.collectors.utils import resultado_do_spark
from tests import yahoo_falso

COLETORES = [
    apetite_risco,
    atrasadas_rally,
    coesao,
    concentracao,
    correlacao_di,
    dolar_correlation,
    escudo_quedas,
    forca_relativa,
    highlights,
    motores_indice,
    radar_congestionamento,
    radar_inflexao,
    rotacao_capital,
    sensibilidade_juros,
    sobrevivencia_semanal,
    variacao_subita,
]

# Precisam de abertura, máxima, mínima, volume ou outro campo que o spark
# plano não traz: ficam na entrada de *Correções* do BACKLOG, para o `chart`.
AINDA_NO_SPARK_ANINHADO = {
    "armadilha_abertura",
    "compradores_fundo",
    "concentracao_ordens",
    "concentracao_setorial",
    "radar_anomalias_spread",
    "radar_short_squeeze",
    "volatilidade_silenciosa",
    "volume_alerts",
}


def _achatar(corpo: dict) -> dict:
    """O spark aninhado do Yahoo falso no formato plano de 03/12/2026."""
    plano: dict = {}
    for item in corpo["spark"]["result"]:
        bloco = item["response"][0]
        meta = bloco.get("meta", {})
        plano[item["symbol"]] = {
            "timestamp": bloco.get("timestamp", []),
            "symbol": item["symbol"],
            "close": bloco["indicators"]["quote"][0]["close"],
            "chartPreviousClose": meta.get("chartPreviousClose"),
            "previousClose": None,
            "dataGranularity": 300,
        }
    return plano


def _rodar(coletor, plano: bool) -> tuple[list[dict], int]:
    """Roda o coletor com o Yahoo falso e devolve os painéis gravados."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        return _rodar_com(coletor, plano, monkeypatch)


def _rodar_com(coletor, plano: bool, monkeypatch) -> tuple[list[dict], int]:
    import app.banco

    yahoo_falso.instalar(monkeypatch)
    original = yahoo_falso.responder
    sparks = 0

    def responder(request: httpx.Request) -> httpx.Response:
        nonlocal sparks
        resposta = original(request)
        caminho = urlparse(str(request.url)).path
        if caminho.endswith("/chart/^BVSP") or caminho.endswith("/chart/%5EBVSP"):
            # Rally de 5 % nos 5 últimos pregões: a Atrasadas do Rally só pede
            # o spark das ações quando o Ibovespa subiu mais de 2 %.
            corpo = resposta.json()
            quote = corpo["chart"]["result"][0]["indicators"]["quote"][0]
            if len(quote["close"]) >= 5:
                quote["close"][-1] = quote["close"][-5] * 1.05
            return httpx.Response(200, json=corpo, request=request)
        if "/v8/finance/spark" not in caminho:
            return resposta
        sparks += 1
        corpo = resposta.json()
        for item in corpo["spark"]["result"]:
            # No Yahoo, o preço do `meta` é o último fechamento; o falso o
            # calcula antes de mexer no fechamento do BBDC3.
            bloco = item["response"][0]
            closes = bloco["indicators"]["quote"][0]["close"]
            if item["symbol"] == "PETR4.SA" and len(closes) >= 16:
                # Queda de 10 % e alta de 3 % hoje: acende o Radar de Inflexão,
                # que com a série do falso não teria o que gravar.
                n = len(closes)
                closes[:] = [100.0 - 10.0 * i / (n - 2) for i in range(n - 1)]
                closes.append(closes[-1] * 1.03)
            validos = [c for c in closes if c]
            bloco["meta"]["regularMarketPrice"] = validos[-1]
        if plano:
            corpo = _achatar(corpo)
        return httpx.Response(200, json=corpo, request=request)

    gravados: list[dict] = []
    gravar = app.banco.gravar_snapshot

    def capturar(painel, pregao, tipo, fonte, payload, *args, **kwargs):
        gravados.append({"painel": painel, "payload": payload})
        return gravar(painel, pregao, tipo, fonte, payload, *args, **kwargs)

    monkeypatch.setattr(yahoo_falso, "responder", responder)
    monkeypatch.setattr(app.banco, "gravar_snapshot", capturar)
    assert coletor.collect_and_save() is True
    return gravados, sparks


def _sem_horario(valor):
    """O payload sem os campos de horário da coleta, que mudam entre rodadas."""
    if isinstance(valor, dict):
        return {
            k: _sem_horario(v)
            for k, v in valor.items()
            if k not in {"timestamp", "atualizado_em", "coletado_em", "collected_at"}
        }
    if isinstance(valor, list):
        return [_sem_horario(v) for v in valor]
    return valor


@pytest.mark.parametrize("coletor", COLETORES, ids=lambda m: m.__name__.rsplit(".")[-1])
def test_coletor_grava_o_mesmo_painel_com_o_spark_plano(coletor):
    aninhado, sparks = _rodar(coletor, plano=False)
    plano, _ = _rodar(coletor, plano=True)

    assert sparks, "o coletor nem pediu o spark"
    assert aninhado, "o coletor não gravou nada nem com o formato aninhado"
    assert _sem_horario(plano) == _sem_horario(aninhado)


def test_nenhum_outro_coletor_le_spark_result_direto():
    """Coletor novo ou esquecido que leia `spark.result` sem o helper reprova."""
    pasta = pathlib.Path(__file__).resolve().parent.parent / "app" / "collectors"
    leem_direto = set()
    for arquivo in pasta.glob("*.py"):
        if arquivo.stem in {"utils", "mt5", "registro_fontes"}:
            continue
        for no in ast.walk(ast.parse(arquivo.read_text())):
            if isinstance(no, ast.Constant) and no.value == "spark":
                leem_direto.add(arquivo.stem)
    # anomalia_peso já lê os dois formatos à mão.
    assert leem_direto - {"anomalia_peso"} == AINDA_NO_SPARK_ANINHADO


def test_resultado_do_spark_plano_vira_item_aninhado():
    plano = {
        "PETR4.SA": {
            "timestamp": [1796216400, 1796302800, 1796389200],
            "symbol": "PETR4.SA",
            "close": [41.81, 41.33, None],
            "chartPreviousClose": 43.19,
            "previousClose": None,
            "dataGranularity": 300,
        }
    }

    assert resultado_do_spark(plano) == [
        {
            "symbol": "PETR4.SA",
            "response": [
                {
                    "meta": {
                        "symbol": "PETR4.SA",
                        "chartPreviousClose": 43.19,
                        "regularMarketPrice": 41.33,
                        "regularMarketTime": 1796302800,
                    },
                    "timestamp": [1796216400, 1796302800, 1796389200],
                    "indicators": {"quote": [{"close": [41.81, 41.33, None]}]},
                }
            ],
        }
    ]


def test_resultado_do_spark_aninhado_passa_como_esta():
    item = {"symbol": "X.SA", "response": [{"meta": {"regularMarketPrice": 1.0}}]}
    assert resultado_do_spark({"spark": {"result": [item, None]}}) == [item]
    assert resultado_do_spark({"spark": {"result": None, "error": "x"}}) == []
    assert resultado_do_spark({"X.SA": {"close": []}}) == []
    assert resultado_do_spark({"chart": {"result": None}}) == []
