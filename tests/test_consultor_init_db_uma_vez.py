"""Regressão da #1065: o /api/consultor não respondia à auditoria.

`armazenamento.init_db` nunca marcava o banco como inicializado, e cada
leitura do Consultor refazia as tabelas, os ALTER TABLE e as migrações. Com o
Postgres de produção, uma chamada ao /api/consultor passou de 55 s.
"""

import app.consultor.armazenamento as armazenamento


def _contar_conexoes(monkeypatch) -> list[int]:
    aberturas: list[int] = []
    original = armazenamento.get_connection

    def contando():
        aberturas.append(1)
        return original()

    monkeypatch.setattr(armazenamento, "get_connection", contando)
    return aberturas


def test_init_db_so_roda_uma_vez(monkeypatch):
    armazenamento.init_db()
    assert armazenamento._consultor_db_initialized
    aberturas = _contar_conexoes(monkeypatch)
    armazenamento.init_db()
    armazenamento.init_db()
    assert aberturas == []


def test_leitura_do_consultor_nao_refaz_o_esquema(monkeypatch):
    armazenamento.get_opinioes_status()
    aberturas = _contar_conexoes(monkeypatch)
    armazenamento.get_opinioes_status()
    armazenamento.contar_fila_pendente()
    # Uma conexão por leitura; antes, o init_db abria mais uma em cada.
    assert len(aberturas) == 2


def test_reset_db_init_volta_a_criar_as_tabelas():
    armazenamento.init_db()
    armazenamento.reset_db_init()
    assert not armazenamento._consultor_db_initialized
    armazenamento.init_db()
    assert armazenamento._consultor_db_initialized
