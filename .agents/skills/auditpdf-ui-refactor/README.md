# AuditPDF UI Refactor — Skill inicial

Skill portátil para orientar um agente de IA na refatoração visual do AuditPDF com PyQt6 + QSS, respeitando a identidade visual oficial e preservando as funcionalidades.

## Conteúdo

- `SKILL.md`: instruções e fluxo de trabalho do agente.
- `references/visual-identity.md`: cores e fontes oficiais do guia CGM.
- `references/design-system-guidance.md`: orientação de UI/Qt/QSS.
- `references/project-inventory-template.md`: modelo que o agente deve preencher após inspecionar o repositório real.
- `references/acceptance-checklist.md`: critérios de aceite funcional e visual.

## Instalação

### Codex (recomendado para uso no repositório)

Copie a pasta `auditpdf-ui-refactor` para:

```text
<raiz-do-repositorio>/.agents/skills/auditpdf-ui-refactor/
```

### Cursor

A pasta `.agents/skills/` é reconhecida pelo Cursor. Também é possível usar:

```text
<raiz-do-repositorio>/.cursor/skills/auditpdf-ui-refactor/
```

### Claude Code

Copie para:

```text
<raiz-do-repositorio>/.claude/skills/auditpdf-ui-refactor/
```

## Primeira execução sugerida

Peça ao agente para executar a Skill em modo de diagnóstico primeiro:

> Use a Skill `auditpdf-ui-refactor` em modo de diagnóstico. Não altere arquivos ainda. Inspecione o repositório, preencha `references/project-inventory-template.md`, identifique telas, classes, estilos, sinais/slots, workers, testes e comandos. Ao final, apresente o mapa da UI, os riscos de regressão e um plano de implementação em etapas.

Revise o inventário e o plano antes de autorizar alterações. Faça a primeira implementação em uma branch Git separada.

## Limitações desta versão

Esta é uma base inicial construída a partir das informações disponíveis (PyQt6 + QSS, screenshot e guia de identidade visual). O código-fonte do AuditPDF não foi fornecido nesta conversa. Portanto, caminhos, classes, dependências, fluxos completos, testes, empacotamento e disponibilidade das fontes precisam ser descobertos pelo agente no repositório verdadeiro.
