# Auditoria de produção

O auditor confere o site publicado contra o mundo, não contra o código. Nasceu do incidente de 26/09/2026: todos os testes passavam enquanto produção mostrava o Ibovespa a 130.000 pontos, valor de um fixture de teste.

Ele tem duas camadas:

| Camada | Onde | Quando roda | O que entrega |
|---|---|---|---|
| Determinística | harness em `devagent/auditoria/nucleo.py`, checagens deste produto em `auditoria/auditar.py`, workflow `auditoria-producao.yml` | a cada 30 min no pregão, antes da abertura, após cada deploy | issue `producao-incorreta`, fechada sozinha quando volta a passar |
| Exploratória (LLM) | persona `devagent/agents/auditor.md`, tarefa agendada no Jules | uma vez por dia | relatório e achados em `docs/auditoria/`, que viram issues pelo `auditoria-achados.yml` |

## Separação de poderes

Não há revisão humana: o agente pode alterar a auditoria e o `automerge.yml` faz merge com o CI verde (ADR 007 do núcleo). Duas regras substituem a trava:

- uma checagem nunca é afrouxada no mesmo PR que corrige a falha que ela aponta; se ela estiver errada, a correção vai num PR próprio, com evidência;
- a aplicação nunca imita o que a auditoria procura (classes, propriedades ou elementos que só existem para a checagem enxergar).

## O que a camada determinística verifica

| Grupo | Checagens |
|---|---|
| Aplicação | `/healthz` 200, página 200, aviso legal presente, sem erros de JavaScript, gráficos Plotly desenhados com dados |
| Fonte independente | valor exibido a no máximo 1,5% do Yahoo Finance (ou Stooq, se o Yahoo falhar); fechamentos do gráfico a no máximo 0,5% |
| Variação com fonte independente | variação do dia confere com a fonte externa independente com tolerância de até 0,5 p.p. (`ibov.variacao_confere_com_fonte`) |
| Frescor | gráfico chega ao pregão mais recente (calendário da B3 em `calendario.py`); coleta com menos de 45 min durante o pregão; coleta feita no último pregão fora dele |
| Coerência | variação % bate com a variação em pontos; variação diária abaixo de 20% (era 12%; caso relatado em 29/10/2026 de que o índice teria variado 15,99% com o circuit breaker estendido, relatado e não confirmado por fonte independente); valor em faixa plausível; histórico ordenado, com pelo menos 15 pregões e sem datas de mais de 60 dias |
| Fechamento anterior coerente | fechamento anterior igual ao penúltimo ponto do gráfico (tolerância 0,05%) quando o valor exibido coincide com o último ponto (`ibov.fechamento_anterior_coerente`) |
| Vazamento de teste | nenhum valor de `tests/fixtures/` aparece em produção |
| Consultor | `/api/consultor` avaliou ativos (`ativos_avaliados > 0`) e as séries foram coletadas depois do fechamento de menos de 2 pregões (`consultor.avaliados`, `consultor.frescor`) |
| Página /sistema | `/api/sistema` responde no contrato do núcleo (`sistema.contrato`); os problemas que ela lista entram como aviso, porque o job `saude` já abre a issue `sistema-com-problema` (`sistema.problemas`); falha se a auditoria encontrou falhas e o /sistema não lista nenhum item de nível problema, sinal de que ele está cego para elas (`sistema.coerencia`; uma atenção sem relação não basta) |

`/api/consultor` e `/api/sistema` usam o HTTP Basic de `[saude]` no `devagent.toml`, com a senha em `SAUDE_SENHA`. Sem ela, se a página pedir senha, o resultado é `inconclusivo`. Essas checagens nasceram do incidente de 17/11 a 27/11/2026: o Consultor ficou vazio por dez dias com o /sistema todo verde e a auditoria sem olhar para ele.

Fonte independente fora do ar gera resultado `inconclusivo`, que não reprova.

### Fontes de referência da auditoria

A fonte de referência nunca é a mesma que o produto usou (Spec 137):

| Referência | Fontes do produto que a excluem |
|---|---|
| `ref_yahoo` | `yfinance`, `yahoo` |
| `ref_stooq` | `stooq` |

`mt5` não exclui nenhuma das duas, porque é outra origem.

## Rodar localmente

```
make audit                                         # contra PRODUCTION_URL ou producao_url do devagent.toml
make audit ARGS="--url http://127.0.0.1:8000 --navegador --saida /tmp/aud"
pytest -q auditoria
```

Código de saída: 0 sem falhas, 1 com falha, 3 produção inacessível.

## Contrato `/api/snapshot` (a implementar pelo desenvolvedor)

Hoje o auditor extrai os números do HTML, o que quebra se o template mudar. A aplicação deve expor o que a tela mostra, no formato abaixo. Quando o endpoint existir, o auditor passa a usá-lo e ainda confere se a página mostra o mesmo valor.

```json
{
  "gerado_em": "2026-09-28T14:37:00-03:00",
  "paineis": {
    "ibovespa": {
      "valor": 183476.86,
      "fechamento_anterior": 182050.10,
      "variacao_pct": 0.78,
      "coletado_em": "2026-09-28T14:30:00-03:00",
      "fonte": "mt5",
      "historico": {"datas": ["2026-08-17", "..."], "fechamentos": [176210.4, "..."]}
    }
  }
}
```

`fonte` é o nome do coletor que produziu o dado (`mt5` ou `yfinance`; `mt5+yfinance` quando parte veio de cada um). O auditor usa esse campo para escolher uma referência diferente.

`pregao` (`AAAA-MM-DD`, spec 141) é a data do pregão a que o número pertence: a da última barra usada na variação, não a do relógio. Os quatro cards críticos o publicam: `ibovespa`, `mare`, `altas_baixas` e `motores_indice`. Este último é um objeto `{pregao, coletado_em, fonte, motores}`, com `estado: "indisponivel"` quando o snapshot não tem carimbo.

Painéis com checagem própria: `apetite_risco`, `armadilha_abertura` e `mare` (escala 0 a 100, faixa coerente com o valor, pesos somando 1, valor igual à média ponderada, histórico de até 21 pregões anterior à coleta).

`clima_global` (spec 052) é `{coletado_em, sp500_pct, vix_pct, status, fonte, abertura}`, com `coletado_em` no formato `dd/mm/aaaa HH:MM:SS BRT` e os percentuais em pontos (`-0.8` é `−0,80%`). `abertura` (spec 210) é `null` ou `{coletado_em, status, sp500_pct, vix_pct}`: a primeira leitura do pregão feita às 10h00 BRT ou depois. Em dia de pregão, a partir das 10h15 BRT, ela não é `null`, o horário fica entre 10:00 e o `coletado_em` do painel, na mesma data, e não muda entre duas leituras do mesmo pregão.

## Painel novo, checagem nova

Toda spec tem a seção **Invariantes de produção**. Ao publicar um painel, o desenvolvedor acrescenta o painel ao `/api/snapshot`. O auditor LLM ou o desenvolvedor transforma as invariantes em funções `checar_*` em `auditar.py`, com teste em `auditoria/tests/`. Checagens que valem para qualquer site (saúde, página, navegador, vazamento de fixtures) ficam no harness do núcleo.
