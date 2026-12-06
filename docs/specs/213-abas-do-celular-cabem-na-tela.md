---
id: 213
titulo: No celular, a barra de abas mostra todas as abas sem rolar
status: ready
revisada: 2026-12-06
esforco: P
gaveta: experiência
aceite: tests/test_aceite_213.py
origem: A barra de abas do celular mostra que há mais abas
---

## Problema
O usuário que abre o painel no celular pergunta: "que outras visões existem além desta?"

Hoje `#abas-navegacao` (`app/static/tema.css`, bloco "Abas de Navegação Contextual") é uma linha única com `overflow-x: auto`. Em telas estreitas as seis entradas não cabem, a barra rola para o lado dentro de si e nada indica que ela rola.

**Evidência (revisão de experiência de 06/12/2026, produção, pregão de 04/12/2026, Chromium com Playwright, medida com `getBoundingClientRect`):**

| Largura | Área útil da barra | `scrollWidth` da barra | Só Sinais (esq.–dir.) | Compacto (esq.–dir.) | Rankings & Destaques |
|---|---|---|---|---|---|
| 390 px | 12–378 (366 px) | 493 px | 352–413 (cortado na borda) | 421–505 (fora da tela) | 3 linhas, 63 px de altura |
| 360 px | 12–348 (336 px) | 493 px | 352–413 (fora da tela) | 421–505 (fora da tela) | 3 linhas, 63 px de altura |
| 768 px | 16–752 (736 px) | 736 px | 579–659 | 667–752 | 1 linha, 33 px |

Em 390 px "Só Sinais" aparece cortado ("S / Si" nas capturas de `make telas` e da produção) e "Compacto" não aparece; em 360 px nenhum dos dois aparece. Os dois modos (specs 019 e 212) existem justamente para a leitura rápida, e o usuário do celular, que mais precisaria deles, não sabe que estão lá. Além disso, "Rankings & Destaques" quebra em três linhas ("Rankings / & / Destaques") e deixa a barra torta. Em 768 px (tablet) e acima tudo cabe; o problema é só abaixo do ponto de quebra de 767 px.

A spec 212 deixou este item de fora de propósito e o registrou como item 24 da *Fila*.

## Comportamento esperado
1. **Até 767 px, a barra quebra em linhas em vez de rolar.** No `@media (max-width: 767px)` de `app/static/tema.css`, `#abas-navegacao` passa a `flex-wrap: wrap` e deixa de rolar (`overflow-x: visible`). Nenhuma entrada fica fora da área da barra.
2. **Os modos ficam numa linha própria, abaixo das abas.** Só Sinais e Compacto vêm depois das quatro abas de conteúdo, sempre numa linha separada, mesmo quando haveria espaço ao lado de "Alertas Intraday". Receita conferida na produção com CSS injetado (06/12/2026): um `#abas-navegacao::after { content: ""; flex-basis: 100%; height: 0; order: 1; }` como quebra de linha, `order: 2` em `.aba-sinais` e `#btn-densidade`, e `margin-left: 0` em `.aba-sinais` (o `auto` de hoje, que joga os modos para a direita no desktop, continua valendo acima de 767 px). O desenvolvedor pode usar outra forma, desde que os critérios abaixo passem.
3. **Nenhum rótulo quebra em três linhas.** Com a quebra de linha da barra, cada botão tem a largura do seu texto; na medição de 06/12 todos os seis ficaram com uma linha só (33 px de altura) em 360 e 390 px, e a barra ficou com três linhas: "Visão Geral · Sentimento & Risco", "Rankings & Destaques · Alertas Intraday", "Só Sinais · Compacto".
4. **Acima de 767 px nada muda.** Desktop (1440) e tablet (768): uma linha, modos à direita, como hoje.
5. **O HTML dos botões não muda.** Os testes `tests/test_aceite_156.py` (regex `<button class="aba-btn[^"]*" data-aba=...>`) e `tests/test_aceite_207.py` (`<button class="aba-btn" id="btn-densidade">`) leem a marcação atual. A mudança é só de CSS; o `app/static/ui.js` não muda (ele seleciona `.aba-btn` e `#btn-densidade`, que continuam os mesmos).
6. Estilo só por tokens existentes, sem `style` inline (a CSP proíbe) e sem cor nova. O sublinhado da aba ativa (`border-bottom` de `.aba-btn.ativo`) continua visível em qualquer linha.
7. Entrada em `app/novidades.json` (tipo `melhoria`, `spec: "213"`, `onde` com `aba: "visao-geral"` e `aba_nome: "Visão Geral"`, `painel: "Barra de abas"`), exigida por `test_toda_entrega_visivel_tem_novidade`. Texto sugerido: "No celular, todas as abas e os modos Só Sinais e Compacto aparecem na tela, sem precisar rolar a barra para o lado."

## Fontes de dados
Nenhuma. A mudança é de apresentação.

## Cálculos
Nenhum número novo. Conta de ponta a ponta da largura, em 390 px, com os valores medidos em 06/12:

- Área útil da barra: 390 − 12 − 12 = 366 px (as margens laterais da página).
- Hoje, numa linha: as seis entradas somam 493 px de `scrollWidth`; 493 − 366 = 127 px ficam fora, que é onde estão o fim de Só Sinais (413 > 378) e Compacto inteiro (421 > 378).
- Com a quebra: "Visão Geral" (12–105) + 8 px de `gap` + "Sentimento & Risco" (113–254) terminam em 254 ≤ 378; "Rankings & Destaques" não cabe ao lado (254 + 8 + 160 = 422 > 378) e desce. Segunda linha: 12–172 e 180–297. Terceira linha (forçada pelo `::after`): Só Sinais 12–92, Compacto 100–185. `scrollWidth` = `clientWidth` = 366.
- Em 360 px a área útil é 336 px e as linhas são as mesmas (254 e 297 ≤ 348).

## Critérios de aceite
Em `tests/test_aceite_213.py`, com `exigir_spec_done("213")`. Os testes de navegador servem a home ao Chromium headless como `tests/test_aceite_203.py` (rota interceptada, requisição externa abortada, banco de demonstração de `scripts/telas.py`), com viewport de 360×800, 390×844, 768×1024 e 1440×900.

- [ ] Em 360 e 390 px: `#abas-navegacao` tem `scrollWidth <= clientWidth` e `document.documentElement.scrollWidth` igual à largura da janela.
- [ ] Em 360 e 390 px: para cada um dos seis `.aba-btn`, `getBoundingClientRect().left >= 0` e `right <=` largura da janela.
- [ ] Em 360 e 390 px: o `top` de Só Sinais e de Compacto é maior ou igual ao maior `bottom` dos quatro botões com `data-aba` de conteúdo (`visao-geral`, `sentimento-risco`, `rankings`, `alertas`), e Só Sinais e Compacto têm o mesmo `top`.
- [ ] Em 360 e 390 px: nenhum `.aba-btn` tem altura maior que 1,5 vez a altura do botão "Visão Geral" (nenhum rótulo em três linhas). Conta: depois da mudança "Visão Geral" mede 33 px (uma linha), o teto é 1,5 × 33 = 49,5 px; um rótulo em duas linhas (cerca de 48 px) ainda passa, e "Rankings & Destaques" em três linhas (63 px, como hoje) reprova.
- [ ] Em 768 e 1440 px: os seis botões têm o mesmo `top` (uma linha) e o `right` de Compacto fica a até 1 px do `right` da barra (modos encostados à direita, como hoje).
- [ ] Em 390 px, um clique em Só Sinais ativa o modo (`body` ganha `modo-so-sinais`) e um clique em Compacto alterna a densidade, sem rolar a barra antes; nenhum erro de página nem violação de CSP no console.
- [ ] `tests/test_aceite_156.py`, `tests/test_aceite_203.py`, `tests/test_aceite_207.py` e `tests/test_classes_com_estilo.py` passam sem alteração.
- [ ] `make telas` não registra `PROBLEMA:` novo, e a captura `telas/celular.png` mostra "Só Sinais" e "Compacto" inteiros abaixo das abas.

## Invariantes de produção
- Em `/` aberta a 390 px de largura, as seis entradas da barra de abas aparecem inteiras na primeira tela, sem rolar nada para o lado.
- Em 1440×900 a barra de abas fica visualmente igual à de antes: uma linha, Só Sinais e Compacto à direita.
- `/api/snapshot` não muda.

## Fora do escopo
- O cabeçalho do celular (selo do pregão que corta "Fech..." e repete a data): é o item 4 da *Fila*.
- Indicar rolagem com sombra na borda: descartada nesta spec porque esconde as entradas do mesmo jeito; a quebra em linhas mostra tudo.
- Trocar as abas por menu, ícones ou barra fixa no rodapé: mudança de navegação maior, sem evidência de que precise.
- Renomear abas ou modos, ou mudar o HTML da barra.
- Os cards vazios da aba Só Sinais: spec 212.

## Revisão de experiência (06/12/2026)
Cadência de experiência vencida (4 de 3 specs de capacidade nova desde a última de experiência; a 212 também é de experiência, mas ainda não está `done`). Capturas: `make telas` (banco de demonstração; desktop 1440 e celular 390) e a produção em 1440×900 e 390×844, com a medida da barra em 360, 390 e 768 px.
- Hierarquia: em 1440×900 a primeira dobra responde "como está o mercado" (manchete, destaques com "Em mais radares", Ibovespa, Maré); sem mudança.
- Redundância: os quatro cards de "quem moveu o índice" seguem no item 2 da *Fila* (poda).
- Peso: no banco de demonstração, Motores do Índice ocupa um card de largura 8 para três números; em produção o card é o mesmo. Fica para a rodada de poda (item 2), que já pesa o custo de cada painel.
- Navegação: em 360 e 390 px os modos Só Sinais e Compacto ficam fora da tela (esta spec).
- Coerência: a barra é o único lugar do site que rola para o lado; o resto da página respeita a largura (`documentElement.scrollWidth` = largura da janela).
- Estados: sem mudança desde a revisão da spec 212.
