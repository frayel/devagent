---
id: 205
titulo: O /sistema diz há quanto tempo a fila de opiniões espera
status: ready
esforco: P
gaveta: capacidade nova
aceite: tests/test_aceite_205.py
origem: A fila de opiniões tem idade
revisada: 2026-11-29
---

## Problema
A extração de opiniões parou de esvaziar a fila? Desde a spec 202 a página `/consultor` diz "A mais antiga espera há N", mas só quando a lista de opiniões está vazia e só para quem abre o Consultor. O `/sistema`, que é a página que o dono e o monitor leem para saber se algo parou (spec 082), não diz nada sobre a fila: com a cota do Gemini esgotada ou a extração dando erro, as matérias envelhecem e, depois de 3 dias, `save_materia` (`app/consultor/armazenamento.py`) as apaga sem extração, sem nenhum item do `/sistema` acusar.

Por que 24 h é atraso e não ritmo normal: o laço das opiniões (`laco_das_opinioes` em `app/agendador.py`) roda a cada 15 min no pregão e a cada 2 h fora dele (`FORA_DO_PREGAO`), e cada volta chama `extrair_opinioes()` no fim de `collect_and_save()` (`app/collectors/consultor_opinioes.py`), que tira até 10 matérias da fila (`LIMIT 10` em `app/services/consultor_opinioes.py`). São pelo menos 12 voltas e 120 matérias por dia mesmo fora do pregão. A matéria mais antiga com 24 h na fila quer dizer que as extrações não estão andando.

Medida de tamanho: muda `app/services/sistema.py` (uma função nova e um parâmetro opcional em `montar`) e `app/main.py` (`estado_do_sistema`, um bloco `try`). Testes que chamam `montar`: `grep -rl "montar(" tests` dá `test_sistema.py`, `test_aceite_153.py`, `test_aceite_166.py`, `test_aceite_200.py`, `test_aceite_201.py`, `test_aceite_202.py` e `test_consultor_series_paradas.py`; o parâmetro novo tem padrão `None` e o item só aparece com ele, então nenhum muda de asserção (os testes da 153 e da 166 que conferem a ordem dos itens da Coleta não passam o parâmetro).

## Comportamento esperado
1. Função nova em `app/services/sistema.py`:

   ```python
   FILA_OPINIOES_ATENCAO_H = 24

   def verificar_fila_opinioes(
       pendentes: int, desde: str | None, agora: datetime, gemini_configurado: bool
   ) -> Item:
   ```

   Nome do item: `Fila de opiniões`. Regras, nesta ordem:
   - `gemini_configurado` falso: nível `INATIVO`, resumo `sem GEMINI_API_KEY`, detalhe `{N} na fila sem extração.` (com o `{N}` da regra abaixo; 0 pendentes dá `0 matérias na fila sem extração.`).
   - `pendentes == 0`: `OK`, resumo `fila vazia`, detalhe `A extração esvaziou a fila.`
   - `pendentes > 0` e `desde` ausente ou ilegível (`_dt(desde) is None`): `OK`, resumo `{N} na fila · idade desconhecida`.
   - `pendentes > 0` e idade `agora − desde` menor que 24 h: `OK`, resumo `{N} na fila · a mais antiga espera {ha_quanto(desde, agora)}`, detalhe `A extração tira até 10 matérias por volta do laço das opiniões.`
   - idade maior ou igual a 24 h: `ATENCAO`, o mesmo resumo, detalhe `A extração não está esvaziando a fila: a matéria mais antiga já passou de 24 h.`; com idade maior ou igual a 48 h, o detalhe ganha ao fim ` Matérias com mais de 3 dias saem da fila sem extração.`

   `{N}` é `1 matéria` ou `{n} matérias`. `quando` do item é o `desde` recebido (ou `None`). O item tem `envelhece=False`: a própria idade já é a medida, e ele não deve virar Problema sozinho depois de 24 h aberto (decisão conservadora: Atenção não abre issue automática).

   O `Item.__post_init__` classifica a causa pelo texto e, para este item, cairia em "causa não classificada". No nível `ATENCAO`, a função sobrescreve depois de criar o item: `causa = "a extração não esvazia a fila (cota ou erro do Gemini, ou laço das opiniões parado)"` e `acao = "ver o aviso de /consultor e o item Gemini em Integrações externas"`.
2. `montar` ganha o parâmetro opcional `fila_opinioes: dict[str, Any] | None = None`, com as chaves `pendentes` (int) e `desde` (str ou `None`). Quando não é `None`, o grupo **Coleta** ganha o item logo depois do de `Séries do Consultor` (ou, sem ele, no mesmo lugar onde ele estaria: depois de `Painéis sem dados`), com `gemini_configurado = bool(ambiente.get("GEMINI_API_KEY", "").strip())`, a mesma regra de `verificar_integracoes`.
3. `estado_do_sistema` (`app/main.py`) monta a entrada num `try` próprio, ao lado do de `series_consultor`:

   ```python
   from app.consultor import armazenamento as armazenamento_consultor
   fila_opinioes = {
       "pendentes": armazenamento_consultor.contar_fila_pendente(),
       "desde": armazenamento_consultor.fila_pendente_desde(),
   }
   ```

   Qualquer exceção dá `fila_opinioes = None` (o item some; o item do banco já acusa banco fora). Passa `fila_opinioes=fila_opinioes` a `montar`.

Nenhuma mudança de template: `sistema.html` já desenha qualquer item do grupo. O item aparece também em `GET /api/sistema`, no grupo `Coleta`.

## Fontes de dados
Nenhuma fonte externa nova. As duas leituras que a spec 198 (`contar_fila_pendente`) e a 202 (`fila_pendente_desde`) já criaram sobre `consultor_fila_materias`. `criado_em` é gravado por `save_materia` como `datetime.now(timezone.utc).isoformat()`. Banco fora do ar: o item não aparece e a página responde como hoje.

## Cálculos
`idade = agora − _dt(desde)`; os limites comparam `idade >= timedelta(hours=24)` e `idade >= timedelta(hours=48)`, sem arredondar. O texto da idade é o de `ha_quanto` (a mesma régua do resto da página e da spec 202).

Exemplos de ponta a ponta, todos com `agora = 2026-11-29T15:00:00+00:00` e `gemini_configurado = True`:

| `pendentes` | `desde` | idade | Nível | Resumo |
|---|---|---|---|---|
| 7 | `2026-11-29T10:00:00+00:00` | 5 h | OK | `7 matérias na fila · a mais antiga espera há 5 h` |
| 2 | `2026-11-28T15:30:00+00:00` | 23,5 h | OK | `2 matérias na fila · a mais antiga espera há 24 h` |
| 1 | `2026-11-28T09:00:00+00:00` | 30 h | Atenção | `1 matéria na fila · a mais antiga espera há 30 h` |
| 3 | `2026-11-27T09:00:00+00:00` | 54 h | Atenção | `3 matérias na fila · a mais antiga espera há 2 dias` |
| 0 | `None` | — | OK | `fila vazia` |
| 4 | `"ontem"` | — | OK | `4 matérias na fila · idade desconhecida` |

Contas: 15:00 − 10:00 = 300 min (≥ 90) → 5,0 h (< 36) → `há 5 h`. A segunda linha mostra que o nível sai da idade exata (23,5 h < 24 → OK), não do texto, que `ha_quanto` arredonda (`f"{23.5:.0f}"` dá `24`). 30 h → `há 30 h`, ≥ 24 → Atenção, < 48 → detalhe sem a frase dos 3 dias. 54 h ≥ 36 → 54 / 24 = 2,25 → `há 2 dias`; ≥ 48 → detalhe com ` Matérias com mais de 3 dias saem da fila sem extração.`

Com `gemini_configurado = False` e 7 pendentes: `INATIVO`, resumo `sem GEMINI_API_KEY`, detalhe `7 matérias na fila sem extração.`

## Critérios de aceite
`tests/test_aceite_205.py`, com `exigir_spec_done("205")`, sem internet.

- [ ] `verificar_fila_opinioes` devolve, para cada linha da tabela, exatamente o nível e o resumo da tabela; na linha de 30 h o detalhe não contém `3 dias`, na de 54 h termina com `Matérias com mais de 3 dias saem da fila sem extração.`
- [ ] Nas linhas de Atenção, `item.causa` e `item.acao` são as frases do item 1 do *Comportamento esperado*, e `item.envelhece is False`.
- [ ] Com `gemini_configurado=False` e 7 pendentes, o nível é `INATIVO`, o resumo `sem GEMINI_API_KEY` e o detalhe `7 matérias na fila sem extração.`
- [ ] `montar(..., series_consultor={"criado_em": ...}, fila_opinioes={"pendentes": 7, "desde": "2026-11-29T10:00:00+00:00"}, ambiente={"GEMINI_API_KEY": "x"})` põe `Fila de opiniões` logo depois de `Séries do Consultor` no grupo `Coleta`; sem `series_consultor`, logo depois de `Painéis sem dados`; com `fila_opinioes=None` (e sem o parâmetro), o item não aparece.
- [ ] `estado_do_sistema()` com o banco do Consultor num SQLite de teste (o arranjo da `test_aceite_202`) e 3 matérias pendentes, a mais antiga gravada 30 h antes de agora, traz no grupo `Coleta` o item `Fila de opiniões` em `atencao` com `3 matérias na fila · a mais antiga espera há 30 h` (com `GEMINI_API_KEY` posta por `monkeypatch.setenv`).
- [ ] Com `contar_fila_pendente` trocada por uma função que levanta, `estado_do_sistema()` não levanta e não traz o item `Fila de opiniões`.
- [ ] Os testes que já existem passam sem mudança de asserção (`make verify`), em especial `tests/test_sistema.py`, `tests/test_aceite_153.py`, `tests/test_aceite_166.py` e `tests/test_aceite_202.py`.

## Invariantes de produção
- `GET /api/sistema` (com a senha) responde 200; quando o banco responde, o grupo `Coleta` tem um item `Fila de opiniões`.
- O item está em `atencao` se e só se `GET /api/consultor` traz `fontes_opiniao.fila_idade.horas >= 24` (as duas leituras são do mesmo banco; uma rodada de extração entre as duas pode desfazer a igualdade por alguns minutos, e `fila_idade.horas` é arredondado a uma casa por `idade_da_fila` em `app/consultor/diagnostico.py`, então com a idade entre 23,95 h e 24 h o JSON mostra `24.0` e o item ainda está em `ok`) e a `GEMINI_API_KEY` está configurada.
- O item nunca está em `problema`.

## Fora do escopo
- Contar quantas matérias a poda de 3 dias (e o teto de 200) apagou sem extração: exige registrar o descarte, que hoje não deixa rastro. Fica no item *A fila de opiniões tem idade* da *Fila* do backlog.
- Nível `problema` ou issue automática para a fila velha; decidir isso depois de ver com que frequência o item fica em Atenção.
- Mudar a poda de 3 dias, o teto de 200, o `LIMIT 10` da extração ou o ritmo do laço das opiniões.
- Mudar a frase de `/consultor` da spec 202 ou o item `Gemini` das integrações.
