# AGENTS.md — Instruções do projeto AuditPDF

> As diretrizes técnicas completas, mapa do repositório e especificações de
> arquitetura estão em [`AGENT.md`](AGENT.md). Leia `AGENT.md` antes de
> planejar ou implementar mudanças no código.

---

## 1. Mandamentos Arquiteturais (Resumo Obrigatório)

Qualquer alteração deve preservar integralmente os requisitos de [`AGENT.md`](AGENT.md):

1. **100% Offline (Zero Rede):** nenhuma requisição HTTP/HTTPS, socket remoto ou telemetria.
2. **Teto de RAM do Pipeline (< 2,0 GB):** streaming em lotes de 50 páginas (`ChunkStreamer`), fechamento explícito de `fitz.Document` (blocos `with`) e `gc.collect()` via `MemoryGovernor`.
3. **Excel Calculável:** valores monetários/contábeis no `openpyxl` devem ser gravados como `float` IEEE-754 puro (nunca texto), compatíveis com `=SOMA()`.
4. **OCR Lossless (PDF/A):** camada de texto invisível (`GlyphLessFont`, `render_mode=3`) sobre a página original, sem rasterizar nem recomprimir imagens.
5. **Thread-Safety Qt (PySide6):** nunca manipular widgets fora da thread principal; toda comunicação entre workers e UI deve usar `Signal` / `Slot`.

---

## 2. Fluxo de Trabalho (Compatível com Orchestrator / Argon)

O agente principal conduz o ciclo completo diretamente (**planejar → implementar → testar → revisar**), sem necessidade de delegar tarefas comuns a subagentes:

1. **Planejar antes de editar (tarefas médias/grandes):** para alterações em mais de um arquivo ou com impacto arquitetural, defina primeiro um plano curto com **objetivo**, **arquivos envolvidos** e **critério de aceite**.
2. **Execução direta e cirúrgica:** leia os arquivos-alvo antes de editar, faça mudanças mínimas e preserve comentários/docstrings existentes não relacionados à tarefa.
3. **Verificação real obrigatória:** após a última edição, execute os testes automatizados pertinentes e verifique o diff antes de concluir:
   - Testes específicos: `python -m pytest tests/<arquivo>.py -q`
   - Suíte rápida (sem carregar o VLM real): `python -m pytest -m "not slow" -q`
   - Nunca relate testes como aprovados sem tê-los executado após a edição final.

---

## 3. Uso Opcional de Subagentes (`.agents/agents/`)

Os subagentes definidos em `.agents/agents/` (`implementador`, `testador` e `revisor`) ficam disponíveis **sob demanda**, não como regra obrigatória:

- **Quando usar:** apenas em tarefas extensas que se beneficiem de paralelismo em arquivos disjuntos, isolamento de contexto ou revisão independente do diff (por exemplo, chamar o `revisor` em mudanças críticas de `src/core/`, `src/engines/` ou refatorações amplas).
- **Cuidado com concorrência:** nunca coloque dois subagentes editando o mesmo arquivo simultaneamente.
- **UI/QSS:** ao atuar na interface gráfica, consulte também a skill `.agents/skills/auditpdf-ui-refactor/SKILL.md`.
