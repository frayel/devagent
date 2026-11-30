"""Aceite da spec 205: o /sistema diz há quanto tempo a fila de opiniões espera.

Sem rede. O banco do Consultor fica num SQLite em `tmp_path`, como na
`test_aceite_202`.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from app.services import sistema as s
from devagent.aceite import exigir_spec_done

AGORA = datetime(2026, 11, 29, 15, 0, tzinfo=timezone.utc)
CAUSA = (
    "a extração não esvazia a fila (cota ou erro do Gemini, ou laço das "
    "opiniões parado)"
)
ACAO = "ver o aviso de /consultor e o item Gemini em Integrações externas"
DESCARTE = "Matérias com mais de 3 dias saem da fila sem extração."


@pytest.fixture(autouse=True)
def _spec_done():
    exigir_spec_done("205")


TABELA = [
    (7, "2026-11-29T10:00:00+00:00", s.OK, "7 matérias na fila · a mais antiga espera há 5 h"),
    (2, "2026-11-28T15:30:00+00:00", s.OK, "2 matérias na fila · a mais antiga espera há 24 h"),
    (1, "2026-11-28T09:00:00+00:00", s.ATENCAO, "1 matéria na fila · a mais antiga espera há 30 h"),
    (3, "2026-11-27T09:00:00+00:00", s.ATENCAO, "3 matérias na fila · a mais antiga espera há 2 dias"),
    (0, None, s.OK, "fila vazia"),
    (4, "ontem", s.OK, "4 matérias na fila · idade desconhecida"),
]  # fmt: skip


@pytest.mark.parametrize(("pendentes", "desde", "nivel", "resumo"), TABELA)
def test_tabela_da_spec(pendentes, desde, nivel, resumo):
    item = s.verificar_fila_opinioes(pendentes, desde, AGORA, True)
    assert item.nome == "Fila de opiniões"
    assert item.nivel == nivel
    assert item.resumo == resumo
    assert item.quando == desde
    assert item.envelhece is False


def test_detalhe_de_30_h_nao_fala_do_descarte():
    item = s.verificar_fila_opinioes(1, "2026-11-28T09:00:00+00:00", AGORA, True)
    assert "3 dias" not in item.detalhe


def test_detalhe_de_54_h_avisa_do_descarte():
    item = s.verificar_fila_opinioes(3, "2026-11-27T09:00:00+00:00", AGORA, True)
    assert item.detalhe.endswith(DESCARTE)


@pytest.mark.parametrize(
    ("pendentes", "desde"),
    [(1, "2026-11-28T09:00:00+00:00"), (3, "2026-11-27T09:00:00+00:00")],
)
def test_atencao_tem_causa_e_acao_proprias(pendentes, desde):
    item = s.verificar_fila_opinioes(pendentes, desde, AGORA, True)
    assert item.nivel == s.ATENCAO
    assert item.causa == CAUSA
    assert item.acao == ACAO
    assert item.envelhece is False


def test_sem_gemini_fica_inativo():
    item = s.verificar_fila_opinioes(7, "2026-11-29T10:00:00+00:00", AGORA, False)
    assert item.nivel == s.INATIVO
    assert item.resumo == "sem GEMINI_API_KEY"
    assert item.detalhe == "7 matérias na fila sem extração."


def test_sem_gemini_e_fila_vazia():
    item = s.verificar_fila_opinioes(0, None, AGORA, False)
    assert item.detalhe == "0 matérias na fila sem extração."


def _montar(**extra):
    extra.setdefault("ambiente", {"GEMINI_API_KEY": "x"})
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
        **extra,
    )


def _coleta(estado):
    return next(g for g in estado["grupos"] if g["titulo"] == "Coleta")["itens"]


FILA = {"pendentes": 7, "desde": "2026-11-29T10:00:00+00:00"}


def test_montar_poe_o_item_depois_das_series_do_consultor():
    estado = _montar(
        series_consultor={"criado_em": "2026-11-28T21:00:00+00:00"},
        fila_opinioes=FILA,
    )
    nomes = [i["nome"] for i in _coleta(estado)]
    i = nomes.index("Séries do Consultor")
    assert nomes[i + 1] == "Fila de opiniões"
    item = _coleta(estado)[i + 1]
    assert item["nivel"] == s.OK
    assert item["resumo"] == "7 matérias na fila · a mais antiga espera há 5 h"


def test_montar_sem_series_poe_o_item_depois_dos_paineis_sem_dados():
    nomes = [i["nome"] for i in _coleta(_montar(fila_opinioes=FILA))]
    i = nomes.index("Painéis sem dados")
    assert nomes[i + 1] == "Fila de opiniões"


def test_montar_sem_fila_nao_mostra_o_item():
    for estado in (_montar(), _montar(fila_opinioes=None)):
        assert "Fila de opiniões" not in [i["nome"] for i in _coleta(estado)]


def test_montar_le_a_chave_do_gemini_do_ambiente():
    estado = _montar(ambiente={"GEMINI_API_KEY": "  "}, fila_opinioes=FILA)
    item = next(i for i in _coleta(estado) if i["nome"] == "Fila de opiniões")
    assert item["nivel"] == s.INATIVO


@pytest.fixture
def banco_consultor(monkeypatch, tmp_path):
    from app.consultor import armazenamento

    caminho = tmp_path / "consultor.db"

    def abrir():
        return sqlite3.connect(str(caminho)), "sqlite_efemero"

    monkeypatch.setattr(armazenamento, "get_connection", abrir)
    monkeypatch.setattr(armazenamento, "_consultor_db_initialized", False)
    armazenamento.init_db()
    return abrir


def _grupo_coleta_do_sistema():
    from app.main import estado_do_sistema

    estado = estado_do_sistema()
    return _coleta(estado)


def test_estado_do_sistema_acusa_fila_de_30_h(monkeypatch, banco_consultor):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    agora = datetime.now(timezone.utc)
    criados = [agora - timedelta(hours=30), agora - timedelta(hours=2), agora]
    conn, _ = banco_consultor()
    c = conn.cursor()
    for i, criado in enumerate(criados):
        c.execute(
            "INSERT INTO consultor_fila_materias (guid, titulo, descricao, conteudo, "
            "data_publicacao, link, tickers_citados, criado_em, processada) "
            "VALUES (?, ?, '', '', ?, '', '[]', ?, 0)",
            (f"g{i}", f"Matéria {i}", criado.isoformat(), criado.isoformat()),
        )
    conn.commit()
    conn.close()

    item = next(
        i for i in _grupo_coleta_do_sistema() if i["nome"] == "Fila de opiniões"
    )
    assert item["nivel"] == s.ATENCAO
    assert item["resumo"] == "3 matérias na fila · a mais antiga espera há 30 h"


def test_estado_do_sistema_sem_banco_nao_traz_o_item(monkeypatch, banco_consultor):
    from app.consultor import armazenamento

    def quebra():
        raise RuntimeError("banco fora")

    monkeypatch.setattr(armazenamento, "contar_fila_pendente", quebra)
    nomes = [i["nome"] for i in _grupo_coleta_do_sistema()]
    assert "Fila de opiniões" not in nomes
