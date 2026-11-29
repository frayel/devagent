"""Aceite da spec 204: o selo da composição do Ibovespa diz quando a carteira venceu.

Sem rede e sem o relógio real: as funções recebem a data, e a página usa
dublês de `calcular_consultor` e `construir_informacoes_de` (o molde de
`test_aceite_189.py`).
"""

from __future__ import annotations

import re
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

import app.consultor.informacoes
import app.main
from app.calendario import BRT
from app.consultor.informacoes import construir_informacoes_de
from app.consultor.universo import (
    composicao_esta_desatualizada,
    inicio_proxima_vigencia,
)
from app.main import app as fastapi_app
from devagent.aceite import exigir_spec_done

FRASE = (
    "A carteira do Ibovespa usada pelo Consultor valia até 30/12/2026; "
    "a carteira da vigência atual ainda não foi conferida."
)


@pytest.fixture(autouse=True)
def _so_com_spec_done():
    exigir_spec_done("204")


def test_inicio_proxima_vigencia():
    assert inicio_proxima_vigencia() == date(2027, 1, 4)


def test_vence_no_primeiro_pregao_da_vigencia_nova():
    assert composicao_esta_desatualizada(date(2027, 1, 3)) is False
    assert composicao_esta_desatualizada(date(2027, 1, 4)) is True


def test_informacoes_na_vespera_em_brt():
    info = construir_informacoes_de({}, agora=datetime(2027, 1, 3, 22, 0, tzinfo=BRT))
    assert info["estado_composicao"] == "Atualizado"
    assert info["frase_composicao"] == ""
    assert info["composicao_vigente_ate"] == "30/12/2026"


def test_informacoes_no_primeiro_pregao():
    info = construir_informacoes_de({}, agora=datetime(2027, 1, 4, 10, 0, tzinfo=BRT))
    assert info["estado_composicao"] == "Defasado"
    assert info["frase_composicao"] == FRASE


def _mock_calc():
    return {
        "resultados": {
            "Comprar": [],
            "Vender": [],
            "Aguardar": [],
            "No radar": [],
            "Sem sinal": [],
        },
        "opinioes_recentes": [],
        "opinioes_por_ativo": [],
        "opinioes_status": {
            "status": "ok",
            "motivo": "",
            "desde": "",
            "ultima_extracao_em": "2026-11-16T10:00:00+00:00",
            "materias_processadas": 3,
            "opinioes_gravadas": 0,
            "descartadas": 0,
        },
        "ativos_avaliados": 0,
    }


def _base():
    return {
        "estado_sinais": "Atualizado",
        "frase_sinais": "",
        "sinais_pregao": "18/11/2026",
        "sinais_coletado_em": "18/11/2026 18:30",
        "estado_opinioes": "Atualizado",
        "frase_opinioes": "",
        "opinioes_extraidas_em": "18/11/2026 10:00",
        "opinioes_materia_mais_recente": "18/11/2026",
        "composicao_conferida_em": "02/09/2026",
    }


def _pagina(monkeypatch, extra: dict) -> str:
    monkeypatch.delenv("CONSULTOR_SENHA", raising=False)

    def dubl(_dados):
        return {**_base(), **extra}

    monkeypatch.setattr(app.main, "calcular_consultor", _mock_calc)
    monkeypatch.setattr(app.consultor.informacoes, "construir_informacoes_de", dubl)
    resposta = TestClient(fastapi_app).get("/consultor")
    assert resposta.status_code == 200
    return resposta.text


def _bloco(html: str) -> str:
    casamento = re.search(
        r"<h4>Composição do Ibovespa</h4>\s*<div class=\"info-conteudo\">(.*?)</div>",
        html,
        re.S,
    )
    assert casamento, "bloco da composição não encontrado"
    return casamento.group(1)


def test_pagina_com_composicao_defasada(monkeypatch):
    html = _pagina(
        monkeypatch,
        {
            "composicao_vigente_ate": "30/12/2026",
            "estado_composicao": "Defasado",
            "frase_composicao": FRASE,
        },
    )
    bloco = _bloco(html)
    assert "Vigente até: 30/12/2026" in bloco
    assert '<span class="selo atencao">Defasado</span>' in bloco
    assert "selo ok" not in bloco
    faixa = re.search(
        r'<div class="alerta" id="alerta-composicao-defasada">(.*?)</div>', html, re.S
    )
    assert faixa and FRASE in faixa.group(1)


def test_pagina_com_composicao_atualizada(monkeypatch):
    html = _pagina(
        monkeypatch,
        {
            "composicao_vigente_ate": "30/12/2026",
            "estado_composicao": "Atualizado",
            "frase_composicao": "",
        },
    )
    bloco = _bloco(html)
    assert "Vigente até: 30/12/2026" in bloco
    assert '<span class="selo ok">Atualizado</span>' in bloco
    assert "alerta-composicao-defasada" not in html


def test_dubles_antigos_sem_as_chaves_novas(monkeypatch):
    html = _pagina(monkeypatch, {})
    bloco = _bloco(html)
    assert '<span class="selo ok">Atualizado</span>' in bloco
    assert "Vigente até:" not in bloco
    assert "alerta-composicao-defasada" not in html


def test_api_consultor_publica_as_chaves(monkeypatch):
    monkeypatch.delenv("CONSULTOR_SENHA", raising=False)
    monkeypatch.setattr(app.main, "calcular_consultor", _mock_calc)
    corpo = TestClient(fastapi_app).get("/api/consultor").json()
    info = corpo["informacoes_de"]
    assert info["estado_composicao"] in ("Atualizado", "Defasado")
    assert "frase_composicao" in info
    assert info["composicao_vigente_ate"] == "30/12/2026"
    assert corpo["composicao_vigente_ate"] == "2026-12-30"
