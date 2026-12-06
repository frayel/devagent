---
id: 212
titulo: Em Só Sinais, o card de tabela diz quais ações estão nele
status: ready
esforco: P
gaveta: experiência
aceite: tests/test_aceite_212.py
revisada: 2026-12-06
origem: Só Sinais sem cards de cabeçalho vazio
---

## Problema
O usuário que abre a aba **Só Sinais** pergunta: "quais ações este radar está apontando?"

Hoje a regra `body.modo-so-sinais table { display: none !important; }` (`app/static/tema.css`, bloco "Modo Só Sinais") esconde a tabela, e em quase todos os radares a tabela é o corpo inteiro do card. Sobra o título, o ⓘ e o rodapé da fonte, sem nenhum dado.

**Evidência (revisão de experiência de 06/12/2026, produção, pregão de 04/12/2026, 1440×900, aba Só Sinais, captura com Playwright):** dos 23 cards visíveis, 14 mostram só título e rodapé (Maiores altas, Maiores baixas, Força Relativa, Anomalia de Peso, Concentração de Ordens, Radar de Absorção Cruzada, Radar de Liquidez, Radar de Congestionamento, Radar de Faca Caindo, Anomalias de Spread, Divergência Volume/Preço, Assimetria Risco/Retorno, Compradores de Fundo, Volatilidade Silenciosa) e um (Escudo contra Quedas) só a linha "Pregões de queda: 19 (últimos 30)". Todos esses cards tinham ações na tabela: a contagem de `table` por card era 1 e o card "Em vários radares" citava WEGE3, PETR4, LREN3 e outras justamente nesses radares. A página tem 2.508 px de altura, e da dobra para baixo é uma grade de cabeçalhos sem conteúdo. A aba que existe para responder em 5 segundos (spec 019) obriga o usuário a voltar para as outras abas para saber o nome da ação.

A spec 203 deixou este item de fora de propósito ("os cabeçalhos de painéis cujas tabelas somem") e o backlog o registrou como item 23 da *Fila*.

## Comportamento esperado
1. **Uma linha-resumo por tabela de ativos.** A macro `tabela_ativos` (`app/templates/componentes.html`) passa a emitir, logo depois do `</table>`, um parágrafo `<p class="resumo-sinais">` com os tickers da tabela, na ordem das linhas (a mesma ordem de ranking que o painel já usa). O ticker de cada linha é o `conteudo` da primeira célula com `tk: True`; linha sem célula `tk` não entra.
2. **Até 3 tickers, separados por " · ", e "e mais N" para o resto.** Uma tabela com 5 linhas `WEGE3, PETR4, ITUB4, BBDC4, VALE3` vira `WEGE3 · PETR4 · ITUB4 e mais 2`. Com 1 linha: `WEGE3`. Com 3: `WEGE3 · PETR4 · ITUB4`, sem "e mais". Ticker repetido na mesma tabela aparece uma vez só, e a contagem do "e mais" conta tickers distintos.
3. **Sem ticker, sem parágrafo.** Tabela sem linhas, ou sem nenhuma célula `tk`, não emite o `<p class="resumo-sinais">`. O card fica como hoje.
4. **Só aparece em Só Sinais.** Em `app/static/tema.css`, `.resumo-sinais { display: none; }` e, no bloco "Modo Só Sinais", `body.modo-so-sinais .resumo-sinais { display: block; }`. Nas outras abas nada muda na tela: a tabela continua lá e o resumo não aparece. Estilo pelos tokens existentes (cor `var(--texto)`, peso do ticker igual ao de `td.tk`, sem cor fixa nova), sem `style` inline (a CSP proíbe).
5. **Duas tabelas no mesmo card** (Sensibilidade ao dólar, "Andam com"/"Andam contra"): cada tabela tem o seu resumo, logo abaixo dela. Esses cards são `visao-macro` e já somem inteiros em Só Sinais; o resumo deles nunca aparece, e isso não muda.
6. **Pregão passado (`?data=`):** mesmo comportamento, porque a macro é a mesma.
7. Entrada em `app/novidades.json` (tipo `melhoria`, `spec: "212"`, `onde` com `aba: "sinais"` e `aba_nome: "Só Sinais"`), exigida por `test_toda_entrega_visivel_tem_novidade`. Texto sugerido: "Na aba Só Sinais, cada radar agora mostra as ações que está apontando, em vez de só o título."

## Fontes de dados
Nenhuma fonte nova. O resumo sai das mesmas `linhas` que a macro já recebe de cada painel. Se o radar estiver indisponível, o painel não chama a macro (mostra o seu `.vazio`) e não há resumo.

## Cálculos
Nenhum número novo. Exemplo de ponta a ponta, com o Radar de Liquidez:

- `index.html` monta `linhas` com uma lista por ação: `[{'tk': True, 'conteudo': 'WEGE3'}, {'num': True, 'conteudo': '<span>R$ 52,10</span>'}, ...]`, depois `[{'tk': True, 'conteudo': 'LREN3'}, ...]`, `[{'tk': True, 'conteudo': 'PETR4'}, ...]`, `[{'tk': True, 'conteudo': 'BBDC4'}, ...]`.
- Tickers distintos na ordem: `WEGE3, LREN3, PETR4, BBDC4` (4).
- Os 3 primeiros entram: `WEGE3 · LREN3 · PETR4`; o resto conta 4 − 3 = 1.
- HTML emitido: `<p class="resumo-sinais">WEGE3 · LREN3 · PETR4 e mais 1</p>`.

O ticker é texto do Jinja com autoescape (como hoje na célula); não usar `|safe` no resumo.

## Critérios de aceite
Em `tests/test_aceite_212.py`, com `exigir_spec_done("212")`. Os testes de macro renderizam `tabela_ativos` direto (como os testes que importam `componentes.html` pelo ambiente Jinja da aplicação); os de navegador servem a página ao Chromium headless como `tests/test_aceite_203.py` (rota interceptada, requisição externa abortada).

- [ ] `tabela_ativos` com 5 linhas de tickers `WEGE3, PETR4, ITUB4, BBDC4, VALE3` emite exatamente um `p.resumo-sinais` com o texto `WEGE3 · PETR4 · ITUB4 e mais 2`, depois do `</table>`.
- [ ] Com 1 linha: texto `WEGE3`. Com 3: `WEGE3 · PETR4 · ITUB4`, sem "e mais".
- [ ] Com linhas `WEGE3, WEGE3, PETR4`: texto `WEGE3 · PETR4`.
- [ ] Sem linhas, ou com linhas sem célula `tk`: nenhum `resumo-sinais` no HTML.
- [ ] Ticker com `<` (ex.: `A<B3`) sai escapado (`A&lt;B3`) no resumo.
- [ ] No navegador, em `/` com o banco de demonstração de `scripts/telas.py`: na Visão Geral nenhum `.resumo-sinais` é visível (`is_visible()` falso para todos); depois do clique em `data-aba="sinais"`, todo `section.painel` visível que contém uma `table` com pelo menos uma `td.tk` tem também um `.resumo-sinais` visível, e o texto dele começa pelo texto da primeira `td.tk` da tabela.
- [ ] Depois de Só Sinais → Visão Geral, nenhum `.resumo-sinais` visível de novo.
- [ ] Nenhum erro de página nem violação de CSP no console durante os cliques.
- [ ] `tests/test_classes_com_estilo.py` passa sem acrescentar `resumo-sinais` a nenhuma lista de exceção (a classe tem seletor em `tema.css`).
- [ ] `make telas` não registra `PROBLEMA:` novo.

## Invariantes de produção
- Em `/?aba=sinais`, todo card de radar visível cuja tabela tem ação mostra pelo menos um ticker abaixo do título: nenhum card com tabela preenchida fica só com título e rodapé.
- Nas abas Visão Geral, Sentimento & Risco, Rankings & Destaques e Alertas Intraday a página fica visualmente igual à de antes (o resumo não aparece).
- `/api/snapshot` não muda.

## Fora do escopo
- Cards sem tabela que ficam magros em Só Sinais (Relógio de Volatilidade, Atrasadas do Rally, Sempre Verde): já mostram texto.
- Esconder cards em Só Sinais, mudar a ordem dos painéis ou fundir radares: é da rodada de poda (item 2 da *Fila*).
- Mostrar o número de cada ação (variação, volume) no resumo: o resumo responde "quem", o número continua nas abas de origem.
- A barra de abas no celular, onde "Só Sinais" e "Compacto" ficam além da borda direita em 390 px e só aparecem rolando a barra: visto nesta mesma revisão, vai para o backlog como ideia própria.
- Tornar os tickers do resumo clicáveis (é o Raio-X de uma ação, item 12 da *Fila*).

## Revisão de experiência (06/12/2026)
Capturas: `make telas` (banco de demonstração; desktop e celular) e a produção em 1440×900 e 390×844 na aba Só Sinais.
- Hierarquia: na Visão Geral, a primeira dobra em 1440×900 responde "como está o mercado" (manchete, destaques, Ibovespa, Maré); sem mudança.
- Redundância: os quatro cards de "quem moveu o índice" seguem no item 2 da *Fila* (poda).
- Peso: na aba Só Sinais, 15 cards ocupam espaço sem dado (esta spec).
- Navegação: em 390 px a barra de abas corta "Só Sinais" na borda direita e esconde "Compacto"; o usuário do celular não sabe que o modo existe sem rolar a barra (registrado no backlog).
- Estados: o card "Depois de cada faixa" no banco de demonstração mostra "Memória em formação" sem rodapé de fonte; em produção ele tem dados e rodapé. Sem mudança.
