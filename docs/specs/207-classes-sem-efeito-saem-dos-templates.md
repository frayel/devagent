---
id: 207
titulo: As classes sem efeito e sem gancho saem dos templates
status: ready
esforco: P
gaveta: saúde técnica
aceite: tests/test_aceite_207.py
origem: Teste que reprova classe sem estilo
revisada: 2026-12-01
---

## Problema
"Esta classe do template faz alguma coisa?" Quem mexe no visual lê `class="kpi-group"` ou `class="tabela-compacta"` e conclui que existe um estilo de grupo de KPIs ou de tabela compacta. Não existe: nenhuma regra de CSS, nenhum JS e nenhum teste cita essas classes. A spec 187 criou `tests/test_classes_com_estilo.py`, que reprova classe nova sem efeito e guarda as antigas em `SEM_ESTILO_CONHECIDAS`, uma lista que só encolhe; as specs 188 e 189 a levaram de 43 para 25. Desde 22/11 ela não encolhe.

Medido na `main` de 30/11/2026 (`999d94e`), com as funções do próprio `tests/test_classes_com_estilo.py` (`_arquivos_reais`, `classes_dos_templates`, `sem_estilo`):

- os templates de `app/templates/` têm **173** classes estáticas;
- **25** não têm seletor no CSS nem aparecem no JS, e são exatamente as 25 de `SEM_ESTILO_CONHECIDAS`;
- dessas, **14** não aparecem como palavra inteira em nenhum arquivo de `tests/`, de `auditoria/`, de `app/*.py`, de `app/services/` ou de `app/static/*.js` (fora o próprio `test_classes_com_estilo.py`): são enfeite puro;
- as outras **11** são citadas por testes ou por código Python e ficam para a próxima fatia (*Fora do escopo*).

As 14, com cada ocorrência (um atributo `class` por linha):

| Classe | Onde | Ocorrências |
|---|---|---|
| `aba-densidade` | `index.html:46` (`class="aba-btn aba-densidade"`, o botão tem `id="btn-densidade"`) | 1 |
| `conteudo-centralizado` | `index.html:88` | 1 |
| `kpi-group` | `index.html:98` | 1 |
| `destaque-texto` | `index.html:253`, `index.html:274` | 2 |
| `em-revisao` | `index.html:307`, `index.html:342` (`class="em-revisao espaco-topo"`) | 2 |
| `item-revisao` | `index.html:310`, `index.html:345` | 2 |
| `rodape-ausentes` | `index.html:317`, `index.html:352` (`class="rodape-ausentes sub espaco-topo"`) | 2 |
| `tabela-compacta` | `index.html:491`, `index.html:585` | 2 |
| `alerta-vazio` | `index.html:513`, `index.html:515` | 2 |
| `dado-vazio` | `index.html:606` | 1 |
| `aviso-legal` | `base.html:90` | 1 |
| `espacador-direita` | `base.html:39` (`class="aviso-banco-efemero espacador-direita"`) | 1 |
| `checagem-corpo` | `sistema.html:9` | 1 |
| `mare-sem-curva` | `componentes.html:206` (`class="vazio mare-sem-curva"`) | 1 |

São 20 ocorrências em 4 templates. Os números de linha são da `main` medida; confira pelo texto, não pela linha.

## Comportamento esperado
Nada muda na tela. Em cada uma das 20 ocorrências, o nome da classe sai do atributo `class`:

1. Quando o atributo tem outras classes, só o nome sai e as outras ficam na mesma ordem: `class="aba-btn aba-densidade"` vira `class="aba-btn"`, `class="em-revisao espaco-topo"` vira `class="espaco-topo"`, `class="rodape-ausentes sub espaco-topo"` vira `class="sub espaco-topo"`, `class="aviso-banco-efemero espacador-direita"` vira `class="aviso-banco-efemero"`, `class="vazio mare-sem-curva"` vira `class="vazio"`.
2. Quando a classe é a única do atributo, o atributo `class` inteiro sai e o elemento fica: `<div class="kpi-group">` vira `<div>`, `<p class="alerta-vazio">Dados não disponíveis.</p>` vira `<p>Dados não disponíveis.</p>`, `<table class="tabela-compacta">` vira `<table>`. O elemento, o `id`, os outros atributos, o texto e os filhos continuam iguais.
3. As 14 linhas saem de `SEM_ESTILO_CONHECIDAS` em `tests/test_classes_com_estilo.py`, e o teto de `test_lista_de_excecoes_nao_cresce_alem_da_medida` passa de `<= 25` para `<= 11`. O teste da 187 já reprova a exceção vencida, então tirar a classe do template sem tirar a linha (ou o contrário) quebra o `make verify`.
4. **Uma asserção antiga muda, e só esta:** `tests/test_aceite_192.py:109`, `assert len(t187.SEM_ESTILO_CONHECIDAS) == 25`, passa a `<= 25`. Ela foi escrita para provar que a spec 192 não mexeu na lista da 187; com a igualdade, qualquer fatia que encolhe a lista quebra a 192. A forma `<=` é a que as specs 188 (`<= 32`) e 189 (`<= 25`) usaram. Nenhuma outra expectativa de teste muda: os tetos das fatias anteriores (`tests/test_aceite_187.py`, `<= 43`; `tests/test_aceite_188.py`, `<= 32`; `tests/test_aceite_189.py`, `<= 25`) continuam verdadeiros com 11 e ficam como estão.

## Fontes de dados
Nenhuma. Só templates e testes.

## Cálculos
"Classe sem efeito" é a definição de `sem_estilo` em `tests/test_classes_com_estilo.py` (sem seletor em `app/static/*.css` nem nos `<style>` dos templates, e sem citação como palavra inteira em `app/static/*.js`). "Sem gancho" é: o nome não aparece como palavra inteira (sem `-` nem `_` colado dos dois lados) em `tests/` (fora `test_classes_com_estilo.py`), `auditoria/`, `app/*.py`, `app/services/` e `app/static/*.js`. As 14 da tabela cumprem as duas.

## Critérios de aceite
Em `tests/test_aceite_207.py`, sem rede, com `exigir_spec_done("207")`:

- [ ] Nenhuma das 14 classes aparece como palavra inteira em nenhum arquivo de `app/templates/` (regex `(?<![\w-])nome(?![\w-])` sobre o texto do arquivo, não só sobre os atributos estáticos).
- [ ] As 14 não estão em `SEM_ESTILO_CONHECIDAS`, e `len(SEM_ESTILO_CONHECIDAS) <= 11`.
- [ ] `problemas(...)` da 187 contra os arquivos reais devolve lista vazia (o teste da 187 continua valendo).
- [ ] As classes que dividiam o atributo continuam lá: `index.html` tem `<button class="aba-btn" id="btn-densidade">`, dois `class="espaco-topo"` e dois `class="sub espaco-topo"`; `base.html` tem `class="aviso-banco-efemero"`; `componentes.html` tem `<p class="vazio">{{ mare.sem_grafico }}</p>`.
- [ ] O rodapé de `/`, `/mare`, `/sistema`, `/consultor` e `/novidades` (com o `TestClient` e o mesmo ambiente de `tests/test_aceite_180.py`) contém o texto do aviso legal "Conteúdo informativo gerado automaticamente. Não constitui recomendação de investimento." dentro de um `<p>` do `<footer>`, e o `<p class="aviso-dados">` da 180 continua igual.
- [ ] `/sistema` continua desenhando cada item como `<li class="checagem">` com o selo e, depois dele, um `<div>` que contém o `checagem-linha` (o grid de `.checagem` tem duas colunas: o `div` sem classe continua sendo a segunda célula).
- [ ] `make verify` passa sem outra mudança de expectativa além do item 4 do *Comportamento esperado*.

## Invariantes de produção
- O rodapé de toda página do site publicado mostra o aviso legal e o aviso de dados (exigência do `PRODUTO.md`).
- O `/api/snapshot` não muda: esta spec não toca em Python de `app/`.

## Fora do escopo
- As 11 que ficam na lista, porque algum teste ou código Python as cita: `aviso-dados` (`test_aceite_180`), `selo-desatualizado` (`test_aceite_141`, `test_aceite_167`), `aviso-vazio` e `radares-sem-leitura` (`test_aceite_150`, `test_aceite_185`), `manchete-container` (`test_aceite_149`, `test_aceite_199`), `selo-revisao` (`test_aceite_134`), `espaco-topo-curto` e `texto-2` (`test_html_escapado`, `test_design`), `direita`, `legenda` e `visao-micro` (citadas em `app/gauge.py`, `app/services/`). Para essas, a próxima fatia decide entre dar estilo, trocar o gancho do teste ou registrar o motivo próprio em `SEM_ESTILO_CONHECIDAS` no lugar de "dívida medida na spec 187". Fica no item 3 da *Fila* do backlog.
- Dar a `alerta-vazio` e `dado-vazio` o estilo de `.vazio` (centralizado, cor secundária): muda o que a tela mostra, então é spec de experiência, não desta.
- Mexer em CSS, JS ou Python de `app/`.
