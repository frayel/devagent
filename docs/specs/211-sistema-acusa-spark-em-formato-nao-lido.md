---
id: 211
titulo: O /sistema acusa quando o Yahoo responde o spark num formato que o sistema não lê
status: ready
esforco: P
gaveta: capacidade nova
aceite: tests/test_aceite_211.py
origem: nova
revisada: 2026-12-04
---

## Problema
"O radar está vazio porque o mercado está calmo, ou porque a fonte mudou e o sistema não entende mais a resposta?" Em dezembro de 2026 o Yahoo passou a devolver o `/v8/finance/spark` no formato plano (`{"PETR4.SA": {"timestamp": [...], "close": [...]}}`, sem `spark.result`; entrada da seção *Correções* do `docs/BACKLOG.md`). Cada resposta chegou com HTTP 200 e conta como chamada ok em `registro_fontes`; os coletores que só conheciam o formato aninhado leram zero itens e gravaram listas vazias, sem erro. O `/sistema` mostrou o sintoma, não a causa: o item *Radares escondidos* está em Atenção desde 01/12 18h16 (14 radares escondidos em mais da metade das coletas dos últimos 10 pregões, lido no `estado_github` de 04/12/2026), e o item *Yahoo Finance* seguiu dizendo "N de N chamadas ok". A causa só apareceu em 03/12, quando alguém abriu a resposta crua.

O leitor único do spark já existe (`itens_do_spark`, `app/collectors/utils.py`, que conhece o formato aninhado e o plano) e o `/sistema` já sabe acusar endpoint que mudou (404 repetido vira "o endpoint ... parece ter mudado ou saído do ar", em `_item_da_fonte`, `app/services/sistema.py`). Falta juntar os dois: a resposta que chega com 200 e num formato que o leitor não reconhece precisa aparecer no item da fonte no mesmo dia, com a forma que chegou.

## Comportamento esperado
Nada muda em `/`, nos radares nem em `/api/snapshot`. Muda o que o `registro_fontes` guarda e o item *Yahoo Finance* do `/sistema` (e de `/api/sistema`).

1. **Classificar cada resposta do spark do Yahoo.** `itens_do_spark` ganha um parâmetro opcional com a resposta HTTP (por exemplo `resposta: httpx.Response | None = None`). Sem ele, a função se comporta exatamente como hoje e não anota nada (os testes que a chamam com um dict seguem iguais). Com ele, e só se a resposta **não** tem o cabeçalho `X-Fonte` (o que o `mt5.interceptar` põe na resposta montada pelo MetaTrader 5, com o valor `mt5`; vale qualquer valor), a função classifica o corpo e anota o resultado no `registro_fontes`, para a fonte `Yahoo Finance`, endpoint `/v8/finance/spark`:
   - **lido**: `data` é dict e `data["spark"]` é dict com a chave `result` ou `error` (formato aninhado, inclusive a resposta de erro do Yahoo `{"spark": {"result": null, "error": {...}}}`); ou `data` é dict e pelo menos um valor é dict com a chave `close` ou `timestamp` (formato plano, mesmo que a série venha vazia: série vazia é falta de dado, não de formato);
   - **vazio**: `data == {}`. Não anota nada (nem lido nem não lido);
   - **não lido**: qualquer outro caso (`data` não é dict, `spark` que não é dict ou não tem `result` nem `error`, dict cujos valores não têm `close` nem `timestamp`). A função continua devolvendo `[]` nesse caso, como hoje.
2. **A forma que chegou.** No caso não lido, a anotação guarda uma `forma` curta, para quem lê o `/sistema` reconhecer o formato novo sem abrir a resposta crua:
   - `data` não é dict: o nome do tipo (`list`, `str`, `NoneType`);
   - `data` é dict: as primeiras 3 chaves de topo, na ordem da resposta, separadas por `, ` (com ` …` no fim se houver mais); se o primeiro valor for dict, ` → ` e as primeiras 5 chaves dele, na ordem da resposta (com ` …` se houver mais).
   - Cada chave é cortada em 30 caracteres e o texto inteiro passa por `registro_fontes.mascarar`. Nenhum valor (só chaves) entra na forma.
3. **O que o `registro_fontes` guarda.** Por fonte, sem mexer em `sucessos`, `falhas`, `recentes` nem `graves` (a chamada HTTP deu certo e continua contando como ok): `nao_lidos_seguidos` (quantas respostas não lidas desde a última lida), `primeiro_nao_lido` (a hora da primeira dessa sequência), `ultimo_nao_lido` e `forma_nao_lida` (a da última). Uma resposta lida zera `nao_lidos_seguidos` e limpa `primeiro_nao_lido`; `ultimo_nao_lido` e `forma_nao_lida` ficam como histórico. `registro_fontes.fontes()` copia os campos novos (hoje a cópia é posicional) e `limpar()` os zera junto com o resto. A hora da anotação sai do mesmo relógio de `sucesso` e `falha`: o `datetime.now(timezone.utc)` de `registro_fontes` passa para uma função do módulo (por exemplo `_agora()`), usada pelos três, para o teste fixar o horário com `monkeypatch` (o projeto não tem `freezegun`).
4. **Quem passa a resposta.** `fetch_historico_diario_yfinance_spark` (`app/collectors/utils.py`), o único chamador de `itens_do_spark` em `app/` na `main` de 04/12/2026, passa a resposta. Os coletores que a entrada de *Correções* do backlog migrar para `itens_do_spark` passam a resposta também; se a correção já tiver sido entregue quando esta spec for implementada, cada chamada de `itens_do_spark` em `app/collectors/` que tem a resposta HTTP à mão a passa.
5. **O item *Yahoo Finance* do `/sistema`.** Em `_item_da_fonte`, lido com `getattr(fonte, "nao_lidos_seguidos", 0)` (os dublês de `tests/test_sistema.py` não têm o campo):
   - `nao_lidos_seguidos >= 3`: nível **Problema**;
   - `nao_lidos_seguidos` 1 ou 2: nível pelo menos **Atenção** (`_pior` com o nível que as outras regras deram);
   - `0`: nada muda.
   Com `nao_lidos_seguidos >= 1`, o detalhe do item passa a ser (no lugar da "Última falha ...", que fala de outra coisa):
   - 1 resposta (`HH:MM:SS` de `ultimo_nao_lido`): `{papel}. O /v8/finance/spark respondeu às HH:MM:SS num formato que o sistema não lê (forma: {forma}); os radares que leem o spark ficam vazios sem erro.`
   - 2 ou mais (`HH:MM:SS` de `primeiro_nao_lido`): `{papel}. O /v8/finance/spark respondeu N vezes seguidas, desde HH:MM:SS, num formato que o sistema não lê (forma: {forma}); os radares que leem o spark ficam vazios sem erro.`
   - Horários em BRT por `hora_brt(..., com_data=False)`. O `quando` do item passa a ser o mais recente entre `ultimo_sucesso`, `ultima_falha` e `ultimo_nao_lido`.
   - O resumo (`X de Y chamadas ok · última ok ...`) não muda.
6. Se o endpoint também tiver o problema de 404 repetido (regra atual), o texto do 404 prevalece e o nível é Problema, como hoje.

## Fontes de dados
Nenhuma fonte nova e nenhum pedido a mais: a classificação lê a resposta que o coletor já recebeu. O MetaTrader 5 monta o spark no formato aninhado e marca a resposta com `X-Fonte`; por isso ela é ignorada (não pode "zerar" a sequência do Yahoo nem acusá-lo). O registro vive na memória do processo, como o resto do `registro_fontes` (spec 082): se o Render reiniciar, a sequência recomeça, e a próxima resposta não lida volta a acusar. A pergunta do `robots.txt` do Yahoo (item 18 do backlog) não muda com esta spec.

## Cálculos
Só contagem e texto. Exemplo de ponta a ponta, em 04/12/2026 (BRT = UTC−3), MetaTrader 5 não configurado, `fetch_historico_diario_yfinance_spark(["PETR4.SA", "VALE3.SA"], "1mo", "1d", client)` com cache vazio, quatro vezes:

1. **09h00 BRT (12h00 UTC)**, Yahoo responde 200 com o formato plano `{"PETR4.SA": {"timestamp": [1764590400, 1764676800], "close": [36.10, 36.42], "chartPreviousClose": 35.90}, "VALE3.SA": {"timestamp": [...], "close": [...]}}`: lido. `nao_lidos_seguidos = 0`; a função devolve 2 itens.
2. **09h02 BRT (12h02 UTC)**, Yahoo responde 200 com `{"PETR4.SA": {"t": [1764590400, 1764676800], "c": [36.10, 36.42]}, "VALE3.SA": {"t": [...], "c": [...]}}`: nenhum valor tem `close` nem `timestamp` → não lido. `nao_lidos_seguidos = 1`, `primeiro_nao_lido = 12h02 UTC`, `forma_nao_lida = "PETR4.SA, VALE3.SA → t, c"`; a função devolve `[]`. O item *Yahoo Finance* fica em **Atenção**, com o detalhe `cotações e séries diárias. O /v8/finance/spark respondeu às 09:02:00 num formato que o sistema não lê (forma: PETR4.SA, VALE3.SA → t, c); os radares que leem o spark ficam vazios sem erro.` O resumo continua `2 de 2 chamadas ok · última ok agora há pouco` (as duas chamadas HTTP deram 200).
3. **09h04 e 09h06 BRT**, o mesmo corpo da leitura 2: `nao_lidos_seguidos = 3`, `primeiro_nao_lido` continua 12h02 UTC. O item fica em **Problema**, com `... respondeu 3 vezes seguidas, desde 09:02:00, num formato que o sistema não lê (forma: PETR4.SA, VALE3.SA → t, c); ...`.
4. **09h10 BRT**, volta o formato plano da leitura 1: lido. `nao_lidos_seguidos = 0`; o item volta ao nível das outras regras (aqui OK, `5 de 5 chamadas ok`) e o detalhe não cita formato.

Outras formas, para o teste da função de forma:
- `[1, 2]` → `list`;
- `{"a": 1, "b": 2, "c": 3, "d": 4}` (valores não dict) → `a, b, c …`;
- `{"spark": {"resultado": []}}` → não lido, forma `spark → resultado`;
- `{"spark": {"result": None, "error": {"code": "Not Found"}}}` → lido;
- `{"PETR4.SA": {"timestamp": [], "close": []}}` → lido (série vazia);
- `{}` → vazio, sem anotação.

## Critérios de aceite
- [ ] `tests/test_aceite_211.py`, com `devagent.aceite.exigir_spec_done("211")`, sem internet (respx para `query1` e `query2` do Yahoo, porque o `fetch_with_retry` alterna os dois desde a spec 208), `MT5_API_URL` ausente, `utils.MIN_DELAY` zerado, `registro_fontes.limpar()` no começo de cada teste e banco SQLite temporário. O teste troca `app.database.get_historico_diario` por um dublê que devolve `{}` (e `save_historico_diario`, se existir na chamada, por um que não grava): a entrada *O spark não grava no cache de séries* do backlog pode passar a gravar, e a leitura seguinte sairia do cache sem pedido HTTP:
  - [ ] as quatro leituras do exemplo, com o relógio do `registro_fontes` fixado em cada horário (`monkeypatch` da função de relógio do item 3) e `agora` = o mesmo horário, deixam `nao_lidos_seguidos` em 0, 1, 3 e 0, e `verificar_integracoes(registro_fontes.fontes(), None, {}, agora)` dá ao item *Yahoo Finance* os níveis Atenção (depois da 2), Problema (depois da 3) e OK (depois da 4), com os detalhes do exemplo (o teste confere `respondeu às 09:02:00`, `3 vezes seguidas, desde 09:02:00` e `forma: PETR4.SA, VALE3.SA → t, c`);
  - [ ] depois da leitura 2, `fontes()["Yahoo Finance"].sucessos == 2` e `falhas == 0` (a classificação não conta como falha de chamada);
  - [ ] as formas da seção *Cálculos*, cada uma com a classificação e a `forma` esperadas;
  - [ ] uma resposta com o corpo da leitura 2 e o cabeçalho `X-Fonte: mt5` não anota nada, e uma resposta lida com esse cabeçalho não zera uma sequência do Yahoo em andamento;
  - [ ] `itens_do_spark(dict)` sem resposta não cria nem altera nenhuma fonte no `registro_fontes`;
  - [ ] uma chave de 60 caracteres sai cortada em 30 na `forma`, e uma chave `token=abc123` sai mascarada (`mascarar`).
- [ ] `tests/test_sistema.py`, `tests/test_collectors_utils.py`, `tests/test_faca_caindo.py`, `tests/test_radar_exaustao_alta.py`, `tests/test_fator_mola.py` e `tests/test_historico_diario_formato_unico.py` continuam passando sem mudar nenhuma afirmação.
- [ ] Nenhuma entrada em `app/novidades.json`: o `/sistema` é página de operação, como na spec 206.

## Invariantes de produção
- No `/api/sistema`, o item *Yahoo Finance* só traz o texto `num formato que o sistema não lê` com nível Atenção ou Problema, nunca OK; com `N vezes seguidas` e N ≥ 3, o nível é Problema.
- Enquanto o Yahoo responde o spark no formato plano ou no aninhado (o caso de 04/12/2026), o item *Yahoo Finance* não traz `num formato que o sistema não lê`.
- O item *Yahoo Finance* em "reserva · sem chamada: o MetaTrader 5 respondeu" nunca traz o texto de formato (resposta do MT5 não é classificada).
- `/api/snapshot` tem as mesmas chaves e formas de antes.

## Fora do escopo
- Classificar o `/v8/finance/chart` e as respostas do MetaTrader 5, e ligar a sequência de não lidos ao item *Radares escondidos* ("14 radares escondidos; o spark está em formato não lido"). Ficam no backlog, item *A fonte respondeu num formato que o sistema não lê*.
- Migrar os 25 coletores que leem `spark.result` direto: é a entrada de *Correções* do backlog, da raia de desenvolvimento. Coletor que ainda não usa `itens_do_spark` não alimenta esta acusação.
- Abrir issue, mandar alerta ou mudar a auditoria: o `/sistema` já leva Problema ao `auditoria-producao.yml` pelo caminho de sempre.
- Guardar a resposta crua: só a forma (chaves) fica, para não reter dado de terceiros nem segredo.
