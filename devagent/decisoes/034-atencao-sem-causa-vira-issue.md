# ADR 034 · Atenção sem causa conhecida vira issue, e o vigia que falha é problema

- **Data:** 2026-12-02 · **Status:** aceita
- **Revê:** ADR 016; CICLO.md (Passo 1, item 3)

## Contexto

Em 01/12 a página de saúde mostrava três atenções, todas com "Causa: causa não classificada. Ação: ver o detalhe e abrir issue". Nenhuma issue foi aberta, e o dono do produto perguntou por quê. Pelo contrato a resposta era correta e inútil:

1. O `auditoria-producao.yml` só abre issue para **Problema**. A atenção só chega lá depois de 24 h aberta, e nenhuma tinha 24 h.
2. A ação "abrir issue" que a página escrevia não tinha destinatário: o workflow ignora atenções e o agente não abre issues.
3. Uma das atenções era o próprio `auditoria-producao.yml` com 19 agendamentos descartados pelo GitHub. É ele quem abre a issue de saúde. Sem os agendamentos ele só rodava quando um deploy o disparava, e a falha dele esperava 24 h em Atenção, dependendo justamente dele para virar issue.

## Decisão

1. **O contrato da página ganha `investigar`.** O produto marca com `"investigar": true` a atenção sem causa conhecida. `saude.a_investigar` as lista (a que já envelheceu para problema fica na issue de problemas) e `python -m devagent.saude --investigacao ARQUIVO` escreve o corpo e imprime a chave.
2. **O `auditoria-producao.yml` abre a issue `sistema-a-investigar`** com essas atenções, atualiza a cada verificação e a fecha quando nenhuma pede investigação. Ela não trava o ciclo: entra na fila do Passo 6 como qualquer issue.
3. **No produto, o workflow que abre a issue de saúde é vigia.** Três ou mais agendamentos perdidos dele são Problema na hora, sem esperar 24 h. Os outros workflows seguem em Atenção.
4. **Atenção com `envelhece: false` não pede investigação.** O produto já disse que é medida de manutenção; a página a classifica assim em vez de pedir uma issue.

## Consequências

- Atenção sem explicação deixa de morar só na tela: alguém a lê, corrige ou ensina a página a classificá-la.
- Agendamento perdido do vigia trava o ciclo pelo Passo 1. Se a causa for o GitHub descartando execuções, a correção no repositório é dar ao workflow outro gatilho que não dependa só do cron; se não houver, o bloqueio vai para *Bloqueios* e o dono aplica `bloqueado`.
- A issue de investigação ainda depende de o `auditoria-producao.yml` rodar. O item 3 é o que impede esse ponto cego de passar despercebido.
