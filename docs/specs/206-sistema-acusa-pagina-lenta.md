---
id: 206
titulo: O /sistema acusa a página que demora a responder
status: ready
esforco: P
gaveta: capacidade nova
aceite: tests/test_aceite_206.py
origem: nova
revisada: 2026-11-30
---

## Problema
Alguma página do painel está demorando a responder? Em 29/11 o `/api/consultor` levou 55,7 s numa chamada e 24 s nas seguintes (medido com `curl` em 30/11, relatório `docs/runs/2026-11-30-0315.md`). A causa era o `init_db` do Consultor refazendo o esquema a cada leitura (#1065, corrigida no #1066). Durante dias a rota respondeu 200, só que lenta, e nenhum item do `/sistema` acusou: quem pegou foi a auditoria, quando o tempo passou do timeout de 60 s de `baixar_json_protegido` (`auditoria/auditar.py`) e a checagem `consultor.acesso` falhou com "sem conexão".

A spec 087 prometia, no item 5 do *Comportamento esperado*, que o `/sistema` mostraria a duração do Consultor; isso nunca chegou: `app/services/sistema.py` não lê `duracao_ms` nem nenhum tempo de resposta (`grep -n "duracao_ms" app/services/sistema.py` não acha nada). O `/sistema` mede a rodada de coleta (`Duração da coleta`) e a latência do banco, mas não o tempo que o usuário espera pela página.

Por que 20 s: o auditor desiste das páginas públicas em 30 s (`baixar`, `timeout=30.0`, usado para `/api/snapshot`) e das protegidas em 60 s. Em produção, sem defeito, `/` respondeu em 7 s, `/api/snapshot` em 4 s e `/api/consultor` em ~1 s com o cache do Consultor quente depois da correção (mesmo relatório). 20 s fica longe do normal e avisa antes do primeiro timeout do auditor.

Medida de tamanho: um módulo novo (`app/services/tempo_resposta.py`), uma função e um parâmetro opcional em `app/services/sistema.py`, e em `app/main.py` um middleware e uma linha em `estado_do_sistema`. Testes que chamam `montar(`: `grep -rl "montar(" tests` dá 6 arquivos; o parâmetro novo tem padrão `None` e o item só aparece com ele, então nenhum muda de asserção. Testes que chamam `estado_do_sistema` ou `/api/sistema`: 2 arquivos; `tests/test_sistema.py` só confere o conjunto de títulos dos grupos.

## Comportamento esperado
1. **Registro em memória**, módulo novo `app/services/tempo_resposta.py`:

   ```python
   ROTAS_MEDIDAS = ("/", "/consultor", "/api/consultor", "/api/snapshot")
   AMOSTRAS = 20        # últimas chamadas guardadas por rota
   LENTA_MS = 20_000    # a partir daqui, Atenção

   def registrar(rota: str, ms: int, quando: datetime) -> None: ...
   def retrato() -> dict[str, list[tuple[int, str]]]: ...
   def limpar() -> None: ...
   ```

   `registrar` ignora rota fora de `ROTAS_MEDIDAS` e guarda `(ms, quando.isoformat())` num `collections.deque(maxlen=AMOSTRAS)` por rota. `retrato` devolve uma cópia, só com as rotas que têm alguma medida, na ordem de `ROTAS_MEDIDAS`. `limpar` esvazia tudo (para os testes). Nada vai para o banco: a medida é da instância que está no ar e recomeça quando ela reinicia (deploy ou hibernação), como o item `Instância` já diz.
2. **Middleware** em `app/main.py`, ao lado dos dois que existem: para pedido `GET` cujo `request.url.path` está em `ROTAS_MEDIDAS`, mede `time.perf_counter()` antes e depois de `call_next` e chama `registrar(caminho, int(segundos * 1000), datetime.now(timezone.utc))`. Se `call_next` levantar, não registra e deixa a exceção seguir. Querystring não muda a rota (`/consultor?data=2026-11-27` conta como `/consultor`). Respostas com qualquer status contam (um 401 rápido do `/api/consultor` sem senha também é medida). O `/sistema` e o `/api/sistema` não são medidos: eles mesmos montam esta página.
3. **Item novo** em `app/services/sistema.py`:

   ```python
   def verificar_tempo_resposta(medidas: dict[str, list[tuple[int, str]]]) -> Item:
   ```

   Nome: `Tempo de resposta`. Regras:
   - nenhuma medida: `INATIVO`, resumo `nenhuma página medida desde que a instância subiu`, detalhe vazio, `quando=None`.
   - senão, para cada rota, a maior medida (`ms`) entre as guardadas, com o seu `quando`; a rota mais lenta é a de maior `ms` (empate: a que vem primeiro em `ROTAS_MEDIDAS`).
   - resumo: `a mais lenta: {rota} em {s} s`.
   - detalhe: `Maior tempo entre as últimas chamadas de cada página desde que a instância subiu: ` seguido, na ordem de `ROTAS_MEDIDAS` e só das rotas medidas, de `{rota} {s} s ({n})` separados por ` · `, terminado em `.`. `{n}` é `1 chamada` ou `{n} chamadas` (no máximo 20).
   - nível `ATENCAO` se o `ms` da mais lenta for maior ou igual a `LENTA_MS`; senão `OK`. No `ATENCAO`, o detalhe ganha ao fim ` O auditor desiste depois de 30 s nas páginas públicas e de 60 s nas protegidas.`, e a função sobrescreve, depois de criar o item, `causa = "página lenta (consulta repetida ao banco ou cálculo feito a cada pedido)"` e `acao = "medir as consultas da rota, como na investigação da #1065"`.
   - `quando` do item: o `quando` da medida mais lenta. `envelhece=False`: como a `Duração da coleta`, lentidão é medida, e a Atenção não vira Problema sozinha depois de 24 h (decisão conservadora: Atenção não abre issue automática; o timeout do auditor continua abrindo a dele).

   `{s}` é `f"{ms / 1000:.1f}".replace(".", ",")`.
4. **`montar`** ganha o parâmetro opcional `tempos_resposta: dict[str, list[tuple[int, str]]] | None = None`. Quando não é `None`, o grupo **Aplicação e banco** ganha o item logo depois de `Banco de dados`.
5. **`estado_do_sistema`** passa `tempos_resposta=tempo_resposta.retrato()`.

Nenhuma mudança de template: `sistema.html` já desenha qualquer item do grupo. O item aparece também em `GET /api/sistema`.

## Fontes de dados
Nenhuma fonte externa. A medida é o relógio do próprio processo (`time.perf_counter`) em volta do tratamento do pedido, guardada só em memória. O tempo que o Render leva para acordar a instância hibernada não entra (o processo ainda não existe), e por isso o item fala de "desde que a instância subiu". Sem medida, o item fica `Inativo` e a página responde como hoje.

## Cálculos
`lenta = max(ms)` por rota sobre as até 20 últimas medidas; nível pela comparação `ms >= 20_000`, sem arredondar; o texto arredonda a uma casa.

Exemplo de ponta a ponta, com as medidas como o middleware as grava (`ms` inteiro, `quando` em UTC):

| Rota | Medidas guardadas (`ms`) | Maior | Texto |
|---|---|---|---|
| `/` | 7012, 6480 | 7012 | `/ 7,0 s (2 chamadas)` |
| `/api/consultor` | 24323, 55712, 23173 | 55712 (`2026-11-29T21:40:00+00:00`) | `/api/consultor 55,7 s (3 chamadas)` |
| `/api/snapshot` | 4030 | 4030 | `/api/snapshot 4,0 s (1 chamada)` |

Contas: 55712 / 1000 = 55,712 → `55,7`; 7012 → `7,0`; 4030 → `4,0`. A mais lenta é `/api/consultor` (55712 ≥ 20000) → `ATENCAO`, resumo `a mais lenta: /api/consultor em 55,7 s`, `quando = "2026-11-29T21:40:00+00:00"`, detalhe:

`Maior tempo entre as últimas chamadas de cada página desde que a instância subiu: / 7,0 s (2 chamadas) · /api/consultor 55,7 s (3 chamadas) · /api/snapshot 4,0 s (1 chamada). O auditor desiste depois de 30 s nas páginas públicas e de 60 s nas protegidas.`

Outros casos:
- Só `{"/api/consultor": [(19999, ...)]}` → `OK`, resumo `a mais lenta: /api/consultor em 20,0 s` (o texto arredonda para 20,0, o nível sai do valor exato).
- Só `{"/api/consultor": [(20000, ...)]}` → `ATENCAO`, resumo `a mais lenta: /api/consultor em 20,0 s`.
- Empate `{"/": [(5000, a)], "/consultor": [(5000, b)]}` → resumo `a mais lenta: / em 5,0 s`, `quando = a`.
- 25 chamadas a `/`, nesta ordem, com `ms` em `[1] + [1000 * k for k in range(1, 25)]` (1, 1000, 2000, ..., 24 000; 25 valores): ficam as 20 últimas, de 5000 a 24 000; a maior é 24 000 ms → `ATENCAO`, `/ 24,0 s (20 chamadas)`. As cinco primeiras (1, 1000, 2000, 3000 e 4000) não estão mais guardadas.

## Critérios de aceite
`tests/test_aceite_206.py`, com `exigir_spec_done("206")`, sem internet. Cada teste chama `tempo_resposta.limpar()` antes.

- [ ] `verificar_tempo_resposta` com as medidas da tabela devolve exatamente o nível, o resumo, o `quando` e o detalhe do exemplo de ponta a ponta, `item.causa` e `item.acao` com as frases do item 3 e `item.envelhece is False`.
- [ ] Os casos 19 999 ms (OK), 20 000 ms (Atenção) e o empate dão o nível e o resumo listados; com `{}`, o item é `INATIVO` com o resumo `nenhuma página medida desde que a instância subiu`.
- [ ] `registrar` chamado 25 vezes para `/` com `[1] + [1000 * k for k in range(1, 25)]` deixa em `retrato()["/"]` exatamente as 20 últimas medidas (de 5000 a 24 000 ms), e `registrar("/sistema", ...)` não cria entrada.
- [ ] Com `TestClient`, depois de um `GET /healthz`, um `GET /sistema` (sem `CONSULTOR_SENHA`, como em `tests/test_sistema.py`) e um `GET /` (com o banco de teste vazio, como nos testes da home), `retrato()` tem só a chave `/`, com uma medida de `ms >= 0`; em seguida, com `monkeypatch.setenv("CONSULTOR_SENHA", "s3nha")`, um `GET /consultor?data=2026-11-27` sem credenciais responde 401 e acrescenta a chave `/consultor` (o 401 vem do `exigir_senha` como resposta, não como exceção, e o teste não depende de dado do Consultor no banco vazio).
- [ ] `montar(..., tempos_resposta={"/": [(7012, "2026-11-29T21:00:00+00:00")]})` põe `Tempo de resposta` logo depois de `Banco de dados` no grupo `Aplicação e banco`; com `tempos_resposta=None` (e sem o parâmetro), o item não aparece.
- [ ] `estado_do_sistema()` depois de `registrar("/api/consultor", 55712, ...)` traz no grupo `Aplicação e banco` o item `Tempo de resposta` em `atencao`, com o resumo `a mais lenta: /api/consultor em 55,7 s`.
- [ ] Os testes que já existem passam sem mudança de asserção (`make verify`).

## Invariantes de produção
- `GET /api/sistema` (com a senha) responde 200 e o grupo `Aplicação e banco` tem um item `Tempo de resposta`.
- Logo depois de uma visita a `/` (o próprio auditor visita), o item não está em `inativo` e o detalhe cita `/ `.
- Se o item está em `ok`, nenhuma das rotas citadas no detalhe passa de `20,0 s`; se está em `atencao`, a do resumo passa de `20,0 s` ou é igual.
- O item nunca está em `problema`.

## Fora do escopo
- Guardar os tempos no banco ou mostrar histórico entre reinícios da instância.
- Medir outras rotas (`/novidades`, `/sistema`, os fragmentos HTMX) ou o tempo de acordar do Render.
- Nível `problema` ou issue automática para página lenta; decidir depois de ver com que frequência o item fica em Atenção.
- O campo `cache` do `/api/consultor`, que sai `true` mesmo depois de recalcular: é a issue #1067 (`bug`), do desenvolvimento.
- Mudar os timeouts do auditor.
