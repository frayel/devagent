"""Regressão da #1067: o campo `cache` do /api/consultor diz se o Consultor
veio do cache ou foi recalculado nesta chamada."""

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import app.consultor.calculador as calc
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def cache_limpo(monkeypatch):
    monkeypatch.delenv("SENHA", raising=False)
    monkeypatch.delenv("CONSULTOR_SENHA", raising=False)
    monkeypatch.setattr(calc, "_consultor_cache", None)
    monkeypatch.setattr(calc, "_consultor_cache_versao", None)
    monkeypatch.setattr(calc, "_consultor_cache_time", None)


def _cache():
    resp = client.get("/api/consultor")
    assert resp.status_code == 200
    return resp.json()["cache"]


def test_segunda_chamada_dentro_de_5_min_usa_cache():
    assert _cache() is False
    assert _cache() is True


def test_cache_vencido_sai_false_mesmo_com_cache_existente():
    assert _cache() is False
    # O cache existia antes da chamada, mas venceu: o Consultor é recalculado.
    calc._consultor_cache_time = datetime.now() - timedelta(minutes=6)
    assert _cache() is False
    assert _cache() is True


def test_versao_nova_dos_dados_sai_false():
    assert _cache() is False
    calc._consultor_cache_versao = ("versao", "antiga", "")
    assert _cache() is False


def test_chave_interna_nao_vaza_para_o_cache():
    _cache()
    _cache()
    assert "_usou_cache" not in (calc._consultor_cache or {})
