---
id: 204
titulo: O selo da composição do Ibovespa diz quando a carteira venceu
status: ready
revisada: 2026-11-29
esforco: P
gaveta: experiência
aceite: tests/test_aceite_204.py
origem: A composição do Ibovespa também envelhece
---

## Problema
A lista de ações que o Consultor avalia ainda é a carteira do Ibovespa? O quadro de informações do topo de `/consultor` tem três blocos: *Sinais técnicos* e *Opiniões de especialistas* terminam num selo calculado (`estado_sinais`, `estado_opinioes` em `app/consultor/informacoes.py`), e *Composição do Ibovespa* termina num selo escrito à mão no template (`app/templates/consultor.html:55–58`, na `main` de 29/11/2026, `483e54d`):

```html
<h4>Composição do Ibovespa</h4>
<div class="info-conteudo">
    Conferida em: {{ informacoes_de.composicao_conferida_em }}<br>
    <span class="selo ok">Atualizado</span>
```

A carteira teórica da B3 vale por quatro meses (janeiro a abril, maio a agosto, setembro a dezembro). A que está em `app/consultor/universo.py` foi conferida em 02/09/2026 e vale até `COMPOSICAO_VIGENTE_ATE = date(2026, 12, 30)`, o último pregão de 2026. A partir do primeiro pregão de 2027 (segunda, 04/01/2027) a B3 passa a usar outra carteira, e o selo continuará dizendo "Atualizado" até alguém trocar a lista à mão. Faltam cinco semanas.

A regra de vencimento já existe e ninguém a lê: `composicao_esta_desatualizada()` (`app/consultor/universo.py:97`) é calculada na rota `/consultor` e entregue ao template como `desatualizada` (`app/main.py:716`), mas o template não usa a variável desde que o aviso antigo saiu (o `tests/test_consultor.py:85` confere que "possivelmente desatualizada" não aparece). Ela também usa `date.today()`, que no Render é a data UTC e vira às 21h BRT.

Esta é a fatia 1 do item *A composição do Ibovespa também envelhece* do backlog: o selo. Os pesos (`PESOS_IBOVESPA`) ficam no backlog.

## Comportamento esperado
No quadro de informações de `/consultor`, bloco *Composição do Ibovespa*:

- Duas linhas de texto: `Conferida em: 02/09/2026` (como hoje) e `Vigente até: 30/12/2026` (nova, a data de `COMPOSICAO_VIGENTE_ATE` em `dd/mm/aaaa`).
- O selo passa a vir de `informacoes_de.estado_composicao`, como os outros dois blocos: `<span class="selo ok">Atualizado</span>` com o estado `"Atualizado"`, `<span class="selo atencao">Defasado</span>` com qualquer outro valor. A palavra continua escrita.
- Com o estado `"Defasado"`, uma faixa `<div class="alerta" id="alerta-composicao-defasada">` com `informacoes_de.frase_composicao` aparece junto das outras faixas de defasagem, logo depois de `#alerta-opinioes-defasado` (mesmo molde de `#alerta-sinais-defasado`). Com `"Atualizado"`, a faixa não existe no HTML.
- Frase de `"Defasado"`, exatamente: `A carteira do Ibovespa usada pelo Consultor valia até 30/12/2026; a carteira da vigência atual ainda não foi conferida.` (com a data de `COMPOSICAO_VIGENTE_ATE`). Com `"Atualizado"`, `frase_composicao` é `""`.
- `GET /api/consultor` publica as três chaves novas dentro de `informacoes_de` (`composicao_vigente_ate` em `dd/mm/aaaa`, `estado_composicao`, `frase_composicao`) sem mudar nada que já existe, inclusive o `composicao_vigente_ate` ISO do nível de cima e o de `/api/snapshot` (`consultor.composicao_vigente_ate`).
- O estado compara com o dia de **hoje** (relógio real, em BRT), inclusive em `/consultor?data=` de um pregão passado: a lista de ações é uma constante só, a de agora, e o selo diz se ela vale hoje.
- `app/novidades.json` ganha uma entrada `melhoria` com `"spec": "204"` e `onde` no formato das entradas que já apontam o Consultor: `{"pagina": "/consultor", "pagina_nome": "Consultor", "painel": "Informações"}` (o quadro de informações é o painel; *Composição do Ibovespa* é um bloco dele). Texto algo como "O Consultor avisa quando a carteira do Ibovespa que ele usa venceu e mostra até quando ela vale."

## Fontes de dados
Nenhuma fonte nova e nenhuma chamada externa. As datas são as constantes de `app/consultor/universo.py` (`COMPOSICAO_VIGENTE_ATE`, `CARTEIRA_CONFERIDA_EM`) e o calendário de pregões de `app/calendario.py` (`e_pregao`). Quem atualiza a carteira continua atualizando as constantes à mão; ao trocar `COMPOSICAO_VIGENTE_ATE` para a nova vigência, o selo volta a "Atualizado" sem outra mudança.

## Cálculos
Uma regra só, em `app/consultor/universo.py`:

- `BRT` e `e_pregao` vêm de `app.calendario` (`from app.calendario import BRT, e_pregao`); `app/calendario.py` só importa a biblioteca padrão, então não há import circular.
- `inicio_proxima_vigencia() -> date`: o primeiro dia depois de `COMPOSICAO_VIGENTE_ATE` em que `e_pregao` é verdadeiro.
- `composicao_esta_desatualizada(hoje: date | None = None) -> bool`: `hoje >= inicio_proxima_vigencia()`, com `hoje` padrão igual à data de agora em BRT (`datetime.now(timezone.utc).astimezone(BRT).date()`), não `date.today()`.
- `construir_informacoes_de(dados, agora: datetime | None = None)` ganha o parâmetro `agora` (padrão: agora em BRT, como já faz na linha 21) e usa `composicao_esta_desatualizada(agora.astimezone(BRT).date())` para preencher `estado_composicao` e `frase_composicao`. Os chamadores atuais não mudam: `app/main.py` (linhas 710 e 838) continua chamando `construir_informacoes_de(dados)` com um argumento só, porque o dublê de `tests/test_aceite_189.py` é `dubl(_dados)` e quebraria com `agora=`.

A regra muda de sentido em relação à de hoje: `date.today() > COMPOSICAO_VIGENTE_ATE` já ficaria verdadeira em 31/12/2026; a nova só em 04/01/2027. O único outro leitor é a chave `desatualizada` da rota (`app/main.py:716`), que o template não usa e o `tests/test_consultor.py` troca por um dublê sem argumentos; a chamada sem argumento continua válida.

Por que o primeiro pregão da vigência nova, e não o dia seguinte a `COMPOSICAO_VIGENTE_ATE`: a carteira velha continua sendo a última válida nos dias sem pregão entre as duas (31/12 a 03/01). Marcar "Defasado" num feriado diria que algo está errado antes de existir carteira nova em uso.

Exemplo de ponta a ponta, com `COMPOSICAO_VIGENTE_ATE = date(2026, 12, 30)` e o calendário de `app/calendario.py` (conferido em 29/11: `e_pregao` é falso em 31/12/2026, 01/01/2027, 02/01 e 03/01, e verdadeiro em 04/01/2027):

| Agora (BRT) | `hoje` | `inicio_proxima_vigencia()` | Estado | Selo |
|---|---|---|---|---|
| 29/11/2026 10:00 | 29/11/2026 | 04/01/2027 | `Atualizado` | `selo ok` |
| 30/12/2026 18:30 | 30/12/2026 | 04/01/2027 | `Atualizado` | `selo ok` |
| 03/01/2027 23:59 | 03/01/2027 | 04/01/2027 | `Atualizado` | `selo ok` |
| 04/01/2027 00:01 | 04/01/2027 | 04/01/2027 | `Defasado` | `selo atencao` + faixa |
| 03/01/2027 22:00 (01:00 UTC de 04/01) | 03/01/2027 | 04/01/2027 | `Atualizado` | `selo ok` (o `date.today()` UTC de hoje daria 04/01 e erraria) |

## Critérios de aceite
`tests/test_aceite_204.py`, com `exigir_spec_done("204")`, sem internet e sem depender do relógio real.

- [ ] `inicio_proxima_vigencia()` devolve `date(2027, 1, 4)` com a constante de hoje.
- [ ] `composicao_esta_desatualizada(date(2027, 1, 3))` é falso e `composicao_esta_desatualizada(date(2027, 1, 4))` é verdadeiro.
- [ ] `construir_informacoes_de({}, agora=<03/01/2027 22:00 BRT>)` devolve `estado_composicao == "Atualizado"`, `frase_composicao == ""` e `composicao_vigente_ate == "30/12/2026"`.
- [ ] `construir_informacoes_de({}, agora=<04/01/2027 10:00 BRT>)` devolve `estado_composicao == "Defasado"` e a frase exata da seção *Comportamento esperado*.
- [ ] `GET /consultor`, com `calcular_consultor` trocado pelo dicionário de `_pagina` de `tests/test_aceite_165.py` e `app.consultor.informacoes.construir_informacoes_de` trocado por um dublê que devolve `estado_composicao = "Defasado"` (o padrão de `tests/test_aceite_189.py`): o bloco *Composição do Ibovespa* (do `<h4>` ao `</div>` do `info-conteudo`) contém `Vigente até: 30/12/2026` e `<span class="selo atencao">Defasado</span>` e não contém `selo ok`; o HTML contém `id="alerta-composicao-defasada"` com a frase.
- [ ] O mesmo, com `estado_composicao = "Atualizado"`: o bloco contém `<span class="selo ok">Atualizado</span>` e o HTML não contém `alerta-composicao-defasada`.
- [ ] `GET /api/consultor` traz `informacoes_de.estado_composicao`, `informacoes_de.frase_composicao` e `informacoes_de.composicao_vigente_ate`, e continua trazendo `composicao_vigente_ate` ISO no nível de cima.
- [ ] Com um dublê de `construir_informacoes_de` **sem** as chaves `estado_composicao`, `frase_composicao` e `composicao_vigente_ate` (o caso do dublê de `tests/test_aceite_189.py`), o bloco contém `<span class="selo ok">Atualizado</span>` e o HTML não contém `alerta-composicao-defasada`. O template lê `informacoes_de.estado_composicao | default('Atualizado')` e só escreve a linha `Vigente até:` quando a chave existe; assim o teste da 189 continua passando sem ser editado.

## Invariantes de produção
- Em `/api/consultor`, `informacoes_de.estado_composicao` é `"Defasado"` se e só se a data de hoje em BRT é igual ou posterior ao primeiro pregão depois de `informacoes_de.composicao_vigente_ate`. A partir de 04/01/2027, sem a carteira trocada, o valor é `"Defasado"`.
- `informacoes_de.composicao_vigente_ate` (`dd/mm/aaaa`) é a mesma data que `composicao_vigente_ate` (ISO) do nível de cima de `/api/consultor` e que `consultor.composicao_vigente_ate` de `/api/snapshot`.
- Com `"Defasado"`, `/consultor` mostra o selo `atencao` e a faixa com a frase; com `"Atualizado"`, nenhuma faixa de composição.

## Fora do escopo
- Trocar a carteira para a vigência de janeiro de 2027 ou buscá-la na B3 automaticamente (em 23/11 o endereço `sistemaswebb3-listados` respondeu com bloqueio do Cloudflare; item do backlog).
- Data e regra de defasagem para os pesos de `PESOS_IBOVESPA` (resto do item no backlog).
- Tirar a chave `desatualizada` do contexto da rota `/consultor` (`app/main.py:716`): o `tests/test_consultor.py` a troca por `monkeypatch`, e a chave pode ficar como está. A função continua importada em `app/main.py`.
- Mudar o que o Consultor recomenda quando a carteira vence: ele continua avaliando a mesma lista; só o aviso muda.
- `CARTEIRA_CONFERIDA_EM` e `COMPOSICAO_INICIO` continuam como estão.
