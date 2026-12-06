"""Aceite da spec 212: em Só Sinais, o card de tabela diz quais ações estão nele.

Os testes de macro renderizam `tabela_ativos` pelo ambiente Jinja da aplicação;
os de navegador servem a página com o banco de demonstração de `scripts/telas.py`
ao Chromium headless, como a regressão da issue 883 (rota interceptada,
requisição externa abortada).
"""

from __future__ import annotations

import re

import pytest

from app.main import templates
from devagent.aceite import exigir_spec_done
from tests.test_correcao_883 import BASE, banco, navegador  # noqa: F401

COLUNAS = [{"titulo": "Ativo"}, {"titulo": "Var.", "num": True}]


def _render(linhas) -> str:
    t = templates.env.from_string(
        '{% from "componentes.html" import tabela_ativos %}'
        "{{ tabela_ativos(linhas, colunas, 'r') }}"
    )
    return t.render(linhas=linhas, colunas=COLUNAS)


def _linhas(*tickers):
    return [
        [{"tk": True, "conteudo": t}, {"num": True, "conteudo": "1,0%"}]
        for t in tickers
    ]


def _resumos(html: str) -> list[str]:
    return re.findall(r'<p class="resumo-sinais">(.*?)</p>', html, re.S)


def test_aceite_212_spec_done():
    exigir_spec_done("212")


def test_cinco_tickers_mostra_tres_e_mais_dois():
    html = _render(_linhas("WEGE3", "PETR4", "ITUB4", "BBDC4", "VALE3"))
    assert _resumos(html) == ["WEGE3 · PETR4 · ITUB4 e mais 2"]
    assert html.index("</table>") < html.index('class="resumo-sinais"')


@pytest.mark.parametrize(
    ("tickers", "esperado"),
    [
        (("WEGE3",), "WEGE3"),
        (("WEGE3", "PETR4", "ITUB4"), "WEGE3 · PETR4 · ITUB4"),
        (("WEGE3", "WEGE3", "PETR4"), "WEGE3 · PETR4"),
    ],
)
def test_texto_do_resumo(tickers, esperado):
    assert _resumos(_render(_linhas(*tickers))) == [esperado]


def test_repetido_nao_conta_no_e_mais():
    html = _render(_linhas("A3", "A3", "B3", "C3", "D3", "D3"))
    assert _resumos(html) == ["A3 · B3 · C3 e mais 1"]


def test_sem_linhas_ou_sem_tk_nao_tem_resumo():
    assert "resumo-sinais" not in _render([])
    sem_tk = [[{"conteudo": "x"}, {"num": True, "conteudo": "1"}]]
    assert "resumo-sinais" not in _render(sem_tk)


def test_ticker_sai_escapado():
    html = _render(_linhas("A<B3"))
    assert _resumos(html) == ["A&lt;B3"]


def test_css_esconde_fora_de_so_sinais():
    from pathlib import Path

    css = (Path(__file__).resolve().parents[1] / "app/static/tema.css").read_text(
        encoding="utf-8"
    )
    assert re.search(r"(^|\n)\.resumo-sinais\s*\{\s*display:\s*none;", css)
    assert re.search(
        r"body\.modo-so-sinais \.resumo-sinais\s*\{[^}]*display:\s*block", css
    )


VISIVEIS = "() => [...document.querySelectorAll('.resumo-sinais')].filter(e => e.offsetParent !== null).length"

CARDS = """() => [...document.querySelectorAll('section.painel')]
  .filter(p => p.offsetParent !== null)
  .flatMap(p => [...p.querySelectorAll('table')]
    .filter(t => t.querySelector('td.tk'))
    .map(t => {
      const r = t.nextElementSibling;
      const ok = r && r.classList.contains('resumo-sinais') && r.offsetParent !== null;
      return {
        painel: (p.querySelector('h2') || {}).textContent || p.className,
        primeiro: t.querySelector('td.tk').textContent.trim(),
        resumo: ok ? r.textContent.trim() : null,
      };
    }))"""


@pytest.fixture
def pagina(navegador):  # noqa: F811
    navegador.erros = []
    navegador.on("pageerror", lambda erro: navegador.erros.append(str(erro)))
    return navegador


def test_navegador_resumo_so_em_so_sinais(banco, pagina):  # noqa: F811
    pagina.goto(BASE + "/")
    assert pagina.evaluate(VISIVEIS) == 0

    pagina.click(".aba-btn[data-aba='sinais']")
    cards = pagina.evaluate(CARDS)
    assert cards, "nenhum card com tabela de ativos visível em Só Sinais"
    for card in cards:
        assert card["resumo"], f"card sem resumo: {card['painel']}"
        assert card["resumo"].startswith(card["primeiro"]), card

    pagina.click(".aba-btn[data-aba='visao-geral']")
    assert pagina.evaluate(VISIVEIS) == 0
    assert pagina.erros == []
    assert pagina.csp == []
