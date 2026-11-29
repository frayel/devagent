"""Aceite da spec 203: a aba Só Sinais começa pelo card "Em vários radares".

A página vem da aplicação de verdade servida ao Chromium headless, como na
regressão da issue 883 (rota interceptada, requisição externa abortada). O
contexto com confluência é o exemplo da spec 155 (PETR4 em 3 radares, MGLU3 em 2).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from devagent.aceite import exigir_spec_done
from tests.test_aceite_155 import _exemplo, radares  # noqa: F401
from tests.test_correcao_883 import BASE, navegador  # noqa: F401

RAIZ = Path(__file__).resolve().parents[1]

TITULOS = (
    "() => [...document.querySelectorAll('section.painel')]"
    ".map(p => { const h = p.querySelector('h2'); return h ? h.textContent.trim() : ''; })"
)
CLASSES = "() => [...document.querySelectorAll('section.painel')].slice(0, 2).map(p => p.className)"


@pytest.fixture
def pagina(navegador):  # noqa: F811
    """O navegador da 883, com os erros de script guardados em `.erros`."""
    navegador.erros = []
    navegador.on("pageerror", lambda erro: navegador.erros.append(str(erro)))
    return navegador


@pytest.fixture
def com_confluencia(radares):  # noqa: F811
    _exemplo(radares)
    return radares


def _primeiros(aba) -> list[str]:
    return aba.evaluate(CLASSES)


def _confere_card_primeiro(aba) -> None:
    primeiro, segundo = _primeiros(aba)
    assert "painel-confluencia" in primeiro
    assert "painel-ibovespa" in segundo
    titulos = aba.evaluate(TITULOS)
    assert titulos[0] == "Em vários radares"
    card = aba.locator("section.painel-confluencia").bounding_box()
    ibov = aba.locator("section.painel-ibovespa").bounding_box()
    assert card and ibov and card["y"] < ibov["y"]


def test_aceite_203_spec_done():
    exigir_spec_done("203")


def test_clique_em_so_sinais_poe_o_card_primeiro(com_confluencia, pagina):
    pagina.goto(BASE + "/")
    # HTML servido: o Ibovespa é o primeiro painel.
    assert "painel-ibovespa" in _primeiros(pagina)[0]
    pagina.click(".aba-btn[data-aba='sinais']")
    _confere_card_primeiro(pagina)
    assert pagina.erros == []
    assert pagina.csp == []


def test_url_da_aba_poe_o_card_primeiro(com_confluencia, pagina):
    pagina.goto(BASE + "/?aba=sinais")
    _confere_card_primeiro(pagina)
    assert pagina.erros == []
    assert pagina.csp == []


def test_outra_aba_devolve_o_card_ao_lugar(com_confluencia, pagina):
    pagina.goto(BASE + "/")
    antes = pagina.evaluate(TITULOS)
    i = antes.index("Em vários radares")
    assert antes[i + 1] == "Sem alertas"
    pagina.click(".aba-btn[data-aba='sinais']")
    pagina.click(".aba-btn[data-aba='alertas']")
    assert pagina.evaluate(TITULOS) == antes
    assert pagina.csp == []


def test_ida_e_volta_nao_duplica_o_card(com_confluencia, pagina):
    pagina.goto(BASE + "/")
    antes = pagina.evaluate(TITULOS)
    for _ in range(2):
        pagina.click(".aba-btn[data-aba='sinais']")
        pagina.click(".aba-btn[data-aba='visao-geral']")
    assert pagina.locator("section.painel-confluencia").count() == 1
    assert pagina.evaluate(TITULOS) == antes
    assert pagina.erros == []
    assert pagina.csp == []


def test_sem_confluencia_nada_muda(radares, pagina):  # noqa: F811
    pagina.goto(BASE + "/")
    assert pagina.locator("section.painel-confluencia").count() == 0
    pagina.click(".aba-btn[data-aba='sinais']")
    assert "painel-ibovespa" in _primeiros(pagina)[0]
    assert pagina.erros == []
    assert pagina.csp == []


def test_css_nao_usa_order_para_o_card():
    css = (RAIZ / "app" / "static" / "tema.css").read_text(encoding="utf-8")
    for bloco in re.finditer(r"([^{}]*)\{([^}]*)\}", css):
        if "painel-confluencia" in bloco.group(1):
            assert not re.search(r"(^|[;\s])order\s*:", bloco.group(2))
