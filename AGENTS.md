# AGENTS.md — Instruções do projeto AuditPDF (carregadas automaticamente)

> As diretrizes técnicas completas do projeto estão em [`AGENT.md`](AGENT.md).
> Leia `AGENT.md` antes de planejar ou implementar qualquer tarefa de código.

---

## Orquestração de subagentes

O agente principal atua como **orquestrador**: planeja, delega e revisa. A
execução é feita pelos subagentes definidos em `.agents/agents/`:

| Papel | Arquivo | Modelo | Função |
|---|---|---|---|
| `implementador` | `.agents/agents/implementador/agent.md` | `flash` | Implementa uma tarefa pequena, só nos arquivos indicados |
| `testador` | `.agents/agents/testador/agent.md` | `flash` | Escreve e roda testes; não altera código de produção |
| `revisor` | `.agents/agents/revisor/agent.md` | `inherit` | Revisa o diff contra a especificação; somente leitura |

### Regras

1. **Planeje antes de executar.** Para qualquer tarefa que envolva mais de um
   arquivo ou mais de uma etapa, escreva primeiro um plano curto e uma
   especificação com: **objetivo**, **arquivos envolvidos** e **critério de
   aceite**.
2. **Delegue com `invoke_subagent`** aos subagentes definidos nos arquivos do
   projeto (`TypeName` = `implementador`, `testador` ou `revisor`). É
   **PROIBIDO** criar subagentes dinâmicos com `define_subagent` quando já
   existir uma definição estática para o papel.
3. **Use o modelo definido no arquivo de cada subagente.** Não use `inherit`
   por padrão para os papéis que declaram outro modelo: `implementador` e
   `testador` usam `flash`; `revisor` usa `inherit`.
4. **Anuncie cada delegação.** Ao lançar cada subagente, informe na mensagem:
   o papel, o modelo escolhido e a tarefa delegada.
5. **Uma tarefa por subagente**, com os arquivos explicitamente listados.
   Nunca deixe dois subagentes editarem o mesmo arquivo ao mesmo tempo.
6. **Verifique cada entrega.** Depois de cada entrega, revise o diff e rode os
   testes antes de dar a tarefa por concluída. Use o `revisor` em mudanças
   maiores.
7. **Tarefas triviais** (uma linha, renomear, corrigir typo) podem ser feitas
   diretamente pelo orquestrador, sem delegar.
