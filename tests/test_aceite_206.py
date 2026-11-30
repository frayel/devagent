"""Aceite da spec 206: o /sistema acusa a página que demora a responder.

Sem rede. O banco de teste é o temporário do `conftest.py`.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.services import sistema as s
from app.services import tempo_resposta
from devagent.aceite import exigir_spec_done

AGORA = datetime(2026, 11, 29, 22, 0, tzinfo=timezone.utc)
CAUSA = "página lenta (consulta repetida ao banco ou cálculo feito a cada pedido)"
ACAO = "medir as consultas da rota, como na investigação da #1065"


@pytest.fixture(autouse=True)
def _limpo():
    exigir_spec_done("206")
    tempo_resposta.limpar()
    yield
    tempo_resposta.limpar()


def test_exemplo_de_ponta_a_ponta():
    medidas = {
        "/": [(7012, "2026-11-29T21:00:00+00:00"), (6480, "2026-11-29T21:05:00+00:00")],
        "/api/consultor": [
            (24323, "2026-11-29T21:30:00+00:00"),
            (55712, "2026-11-29T21:40:00+00:00"),
            (23173, "2026-11-29T21:50:00+00:00"),
        ],
        "/api/snapshot": [(4030, "2026-11-29T21:10:00+00:00")],
    }  # fmt: skip
    item = s.verificar_tempo_resposta(medidas)
    assert item.nome == "Tempo de resposta"
    assert item.nivel == s.ATENCAO
    assert item.resumo == "a mais lenta: /api/consultor em 55,7 s"
    assert item.quando == "2026-11-29T21:40:00+00:00"
    assert item.detalhe == (
        "Maior tempo entre as últimas chamadas de cada página desde que a "
        "instância subiu: / 7,0 s (2 chamadas) · /api/consultor 55,7 s "
        "(3 chamadas) · /api/snapshot 4,0 s (1 chamada). O auditor desiste "
        "depois de 30 s nas páginas públicas e de 60 s nas protegidas."
    )
    assert item.causa == CAUSA
    assert item.acao == ACAO
    assert item.envelhece is False


@pytest.mark.parametrize(
    ("medidas", "nivel", "resumo"),
    [
        ({"/api/consultor": [(19999, "a")]}, s.OK, "a mais lenta: /api/consultor em 20,0 s"),
        ({"/api/consultor": [(20000, "a")]}, s.ATENCAO, "a mais lenta: /api/consultor em 20,0 s"),
        ({"/": [(5000, "a")], "/consultor": [(5000, "b")]}, s.OK, "a mais lenta: / em 5,0 s"),
    ],
)  # fmt: skip
def test_limiar_e_empate(medidas, nivel, resumo):
    item = s.verificar_tempo_resposta(medidas)
    assert item.nivel == nivel
    assert item.resumo == resumo
    assert item.envelhece is False
    if nivel == s.OK:
        assert "O auditor desiste" not in item.detalhe


def test_empate_fica_com_a_primeira_rota():
    item = s.verificar_tempo_resposta({"/": [(5000, "a")], "/consultor": [(5000, "b")]})
    assert item.quando == "a"


def test_sem_medida_e_inativo():
    item = s.verificar_tempo_resposta({})
    assert item.nivel == s.INATIVO
    assert item.resumo == "nenhuma página medida desde que a instância subiu"
    assert item.detalhe == ""
    assert item.quando is None


def test_registro_guarda_as_20_ultimas_e_ignora_rota_fora():
    for ms in [1] + [1000 * k for k in range(1, 25)]:
        tempo_resposta.registrar("/", ms, AGORA)
    tempo_resposta.registrar("/sistema", 99_000, AGORA)
    foto = tempo_resposta.retrato()
    assert list(foto) == ["/"]
    assert [ms for ms, _ in foto["/"]] == [1000 * k for k in range(5, 25)]
    item = s.verificar_tempo_resposta(foto)
    assert item.nivel == s.ATENCAO
    assert "/ 24,0 s (20 chamadas)" in item.detalhe


def test_middleware_mede_so_as_rotas_da_lista(monkeypatch):
    from app.main import app

    monkeypatch.delenv("CONSULTOR_SENHA", raising=False)
    client = TestClient(app)
    assert client.get("/healthz").status_code == 200
    assert client.get("/sistema").status_code == 200
    assert client.get("/").status_code == 200
    foto = tempo_resposta.retrato()
    assert list(foto) == ["/"]
    assert len(foto["/"]) == 1 and foto["/"][0][0] >= 0

    monkeypatch.setenv("CONSULTOR_SENHA", "s3nha")
    assert client.get("/consultor?data=2026-11-27").status_code == 401
    assert list(tempo_resposta.retrato()) == ["/", "/consultor"]


def _montar(**extra):
    return s.montar(
        agora=AGORA,
        inicio=AGORA - timedelta(hours=8),
        remoto={},
        sha_local=None,
        banco={"tipo": "SQLite", "tabelas": 3},
        coleta_ligada=True,
        estado_coleta={},
        intervalo_coleta=timedelta(minutes=15),
        vazios={},
        horas_vazios=3,
        tempos={},
        fontes={},
        pausa_mt5=None,
        prontas=[],
        historico_pregoes=[],
        ambiente={},
        **extra,
    )


def _aplicacao(estado):
    grupo = next(g for g in estado["grupos"] if g["titulo"] == "Aplicação e banco")
    return grupo["itens"]


def test_montar_poe_o_item_depois_do_banco():
    estado = _montar(tempos_resposta={"/": [(7012, "2026-11-29T21:00:00+00:00")]})
    nomes = [i["nome"] for i in _aplicacao(estado)]
    assert nomes[nomes.index("Banco de dados") + 1] == "Tempo de resposta"


def test_montar_sem_tempos_nao_mostra_o_item():
    for estado in (_montar(), _montar(tempos_resposta=None)):
        assert "Tempo de resposta" not in [i["nome"] for i in _aplicacao(estado)]


def test_estado_do_sistema_acusa_a_pagina_lenta():
    from app.main import estado_do_sistema

    tempo_resposta.registrar("/api/consultor", 55712, AGORA)
    item = next(
        i for i in _aplicacao(estado_do_sistema()) if i["nome"] == "Tempo de resposta"
    )
    assert item["nivel"] == s.ATENCAO
    assert item["resumo"] == "a mais lenta: /api/consultor em 55,7 s"
