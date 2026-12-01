"""Aceite da spec 207: as classes sem efeito e sem gancho saem dos templates.

Sem rede. O `TestClient` não entra no `lifespan`, e o calendário e o seletor
de datas são fixados como em `tests/test_aceite_180.py`.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from devagent.aceite import exigir_spec_done
from tests import test_classes_com_estilo as t187

RAIZ = Path(__file__).resolve().parent.parent
TEMPLATES = RAIZ / "app" / "templates"
REMOVIDAS = [
    "aba-densidade",
    "conteudo-centralizado",
    "kpi-group",
    "destaque-texto",
    "em-revisao",
    "item-revisao",
    "rodape-ausentes",
    "tabela-compacta",
    "alerta-vazio",
    "dado-vazio",
    "aviso-legal",
    "espacador-direita",
    "checagem-corpo",
    "mare-sem-curva",
]
AVISO_LEGAL = (
    "Conteúdo informativo gerado automaticamente. "
    "Não constitui recomendação de investimento."
)
AVISO_DADOS = (
    '<p class="aviso-dados">Os números vêm de fontes gratuitas e podem conter '
    "erros ou atrasos. Confira na fonte antes de decidir.</p>"
)
PAGINAS = ["/", "/mare", "/sistema", "/consultor", "/novidades"]


def test_aceite_207_spec_done():
    exigir_spec_done("207")


@pytest.fixture
def ambiente(monkeypatch):
    class Mercado:
        def mercado_aberto(self, dt):
            return False

        def pregao_corrente(self, dt):
            return date(2026, 10, 6)

        def ultimo_pregao_fechado(self, dt):
            return date(2026, 10, 6)

    monkeypatch.setattr("app.main.calendario", Mercado())
    monkeypatch.setattr(
        "app.main.obter_pregoes_disponiveis", lambda *a, **k: ["2026-10-06"]
    )
    monkeypatch.delenv("CONSULTOR_SENHA", raising=False)


def _get(caminho: str) -> str:
    from app.main import app

    resposta = TestClient(app).get(caminho)
    assert resposta.status_code == 200, caminho
    return resposta.text


def _texto(nome: str) -> str:
    return (TEMPLATES / nome).read_text(encoding="utf-8")


@pytest.mark.parametrize("classe", REMOVIDAS)
def test_classe_removida_nao_aparece_em_nenhum_template(classe):
    padrao = re.compile(rf"(?<![\w-]){re.escape(classe)}(?![\w-])")
    for arquivo in sorted(TEMPLATES.glob("*.html")):
        texto = arquivo.read_text(encoding="utf-8")
        assert not padrao.search(texto), f"{classe} ainda em {arquivo.name}"


def test_lista_de_excecoes_encolheu():
    for classe in REMOVIDAS:
        assert classe not in t187.SEM_ESTILO_CONHECIDAS
    assert len(t187.SEM_ESTILO_CONHECIDAS) <= 11


def test_teste_da_187_continua_valendo():
    templates, css, js = t187._arquivos_reais()
    usos = t187.classes_dos_templates(templates)
    assert t187.problemas(usos, css, js, t187.SEM_ESTILO_CONHECIDAS) == []


def test_classes_vizinhas_continuam_no_atributo():
    index = _texto("index.html")
    assert '<button class="aba-btn" id="btn-densidade">' in index
    assert index.count('class="espaco-topo"') >= 2
    assert index.count('class="sub espaco-topo"') >= 2
    assert 'class="aviso-banco-efemero"' in _texto("base.html")
    assert '<p class="vazio">{{ mare.sem_grafico }}</p>' in _texto("componentes.html")


@pytest.mark.parametrize("rota", PAGINAS)
def test_rodape_mantem_aviso_legal_e_aviso_de_dados(ambiente, rota):
    html = _get(rota)
    achado = re.search(r"<footer>(.*?)</footer>", html, re.S)
    assert achado, "página sem <footer>"
    rodape = achado.group(1)
    paragrafos = re.findall(r"<p[^>]*>(.*?)</p>", rodape, re.S)
    assert any(AVISO_LEGAL in p for p in paragrafos)
    assert AVISO_DADOS in rodape


def test_checagem_do_sistema_mantem_a_segunda_celula():
    macro = _texto("sistema.html")
    assert re.search(
        r'<li class="checagem">\s*<span class="selo [^"]*">.*?</span>\s*'
        r'<div>\s*<div class="checagem-linha">',
        macro,
        re.S,
    )
