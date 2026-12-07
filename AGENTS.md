# AGENTS.md — Diretrizes de Engenharia e Operação para Agentes

Guia técnico unificado para agentes de codificação e contribuidores do **AuditPDF**, solução desktop open-source originalmente desenvolvida pela Controladoria Geral do Município do Rio de Janeiro (CGM-Rio) para OCR inteligente e análise documental.

---

## 1. Stack e Arquitetura

- **Linguagem e UI:** Python 3.12+ · PySide6 (Qt6 Widgets) com estilização centralizada via tokens em [`src/ui/theme.py`](src/ui/theme.py) e [`resources/styles/theme.qss`](resources/styles/theme.qss) (especificação em [`DESIGN.md`](DESIGN.md)).
- **Processamento PDF e Visão:** PyMuPDF (`fitz`), Tesseract OCR 5 (`pytesseract`), OpenCV (`opencv-python-headless`), Pillow.
- **Exportação e Persistência:** `openpyxl` (relatório Excel do AuditNER), `pydantic`, SQLite local em modo WAL, escrita atômica (`src/utils/atomic_io.py`) e `keyring` + DPAPI (`src/config/secrets.py`).
- **IA Multimodal:** `llama-cpp-python` (modelos `.gguf` + `-mmproj*.gguf` sob demanda em `models/`) e adaptador REST opcional (`src/engines/providers/api_provider.py`) para provedores externos quando explicitamente habilitado pelo usuário.

---

## 2. Comandos Essenciais

```powershell
# Executar aplicação diretamente em desenvolvimento (com .venv ativo)
python main.py

# Gerar pacote oficial de distribuição Windows (PyInstaller + Inno Setup)
.\packaging\build_release.ps1 -Target Online

# Verificação estática (Ruff)
python -m ruff check src tests main.py

# Suíte rápida obrigatória após alterações (exclui testes com VLM real)
python -m pytest -m "not slow" -q

# Teste de módulo específico
python -m pytest tests/<arquivo>.py -q

# Testes de inferência real com modelo VLM em models/
python -m pytest -m slow -q
```

---

## 3. Invariantes Arquiteturais Inegociáveis

1. **Privacidade e Operação Local por Padrão:**
   - Zero telemetria automática ou chamadas de rede não solicitadas (validado em `tests/test_offline_guarantee.py`).
   - Chamadas externas em `ExternalAPIProvider` só ocorrem quando o usuário seleciona explicitamente `ai_engine_type="api"`, `settings.strict_offline_lock` está desativado (`False`) e o consentimento em `ExternalAIConsentModal` foi aceito na sessão.
   - Credenciais são armazenadas via `keyring` / DPAPI (`src/config/secrets.py`) e mascaradas em logs via `sanitize_error_message()`.

2. **Governança de Memória RAM em Dois Níveis (`src/core/memory_governor.py`):**
   - Buffers do pipeline respeitam `RAM_HARD_LIMIT_MB = 2048` (`RAM_SOFT_LIMIT_MB = 1500`) com fatiamento em lotes de `BATCH_SIZE = 50` páginas (`ChunkStreamer`), fechamento explícito de `fitz.Document` via blocos `with`, `fitz.TOOLS.store_shrink(100)` e `gc.collect()`.
   - Modelos VLM locais (`VLMSession`) são carregados sob demanda via `mmap`, exigindo `VLM_MIN_FREE_RAM_MB = 5120` (5 GB livres) e orçamento adaptativo de até 80% da RAM física, com fallback automático para o modo Rápido (Tesseract) se não houver memória livre suficiente.
   - Checkpoints são gravados atomicamente a cada `CHECKPOINT_FREQUENCY = 20` páginas em `src/core/checkpoint_manager.py`.

3. **Relatórios Excel Seguros (`src/engines/audit_ner.py`):**
   - Células textuais passam por `sanitize_excel_text()` (proteção CWE-1236) e dados pessoais sensíveis (CPF/CNPJ/e-mail/telefone/nomes) são mascarados por padrão conforme a LGPD.

4. **OCR Pesquisável Lossless (`src/engines/ocr/text_layer.py`):**
   - Injeção de camada de texto invisível (`GlyphLessFont.ttf`, `render_mode=3`) sobre a página original sem rasterizar nem recomprimir imagens existentes, com metadados PDF/A-2b e gravação atômica (`os.replace` após `fsync`).

5. **Thread-Safety Qt (PySide6) e Sistema de Design:**
   - Workers de longa duração executam em `JobWorker(QRunnable)` via `JobController` (`src/core/job_controller.py`) e comunicam-se com a UI exclusivamente por `Signal`/`Slot`.
   - Toda alteração visual deve respeitar os tokens de `src/ui/theme.py` e as regras de [`DESIGN.md`](DESIGN.md) (suporte completo aos temas `light` e `dark`).

---

## 4. Mapa do Repositório

```text
AuditPDF/
├── main.py                        # Entry point Qt6, single-instance lock e SQLite init
├── pyproject.toml                 # Metadados, dependências e configuração do pytest/ruff
├── .env.example                   # Exemplo de variáveis de ambiente
├── AGENTS.md / DESIGN.md          # Diretrizes de engenharia e especificação de UI
├── CHANGELOG.md / LICENSE / THIRD_PARTY_NOTICES.md
├── .github/workflows/             # CI multiplataforma (ci.yml) e releases (release.yml)
├── packaging/                     # PyInstaller (auditpdf.spec), Inno Setup Windows e scripts Linux
├── resources/
│   ├── branding/                  # auditpdf_diamond.svg, auditpdf_brand_vertical.svg, auditpdf.ico
│   ├── fonts/                     # GlyphLessFont.ttf, Barlow_Semi_Condensed/, Hepta_Slab/
│   ├── icons/                     # Ícones SVG vetoriais (Lucide-style)
│   └── styles/theme.qss           # Stylesheet Qt com placeholders de tokens
├── models/                        # Pesos GGUF locais (ignorados no Git; README.md)
├── src/
│   ├── config/                    # constants.py, settings.py, secrets.py
│   ├── core/                      # job_controller.py, batch_processor.py, chunk_streamer.py,
│   │                              # checkpoint_manager.py, memory_governor.py, single_instance.py, thread_pool.py
│   ├── db/                        # connection.py, schema.py, seed.py, repository.py
│   ├── engines/
│   │   ├── ocr/                   # models.py, preprocess.py, tesseract_layout.py, region_router.py,
│   │   │                          # aligner.py, guards.py, text_layer.py, external_vlm_adapter.py, pipeline.py
│   │   ├── vlm/                   # hardware.py, encoding.py, gguf_header.py, parsers.py
│   │   ├── providers/             # base.py, local_provider.py, api_provider.py
│   │   └── *.py                   # ocr_engine.py, local_ai_engine.py, model_discovery.py,
│   │                              # audit_ner.py, pdf_structural.py
│   ├── ui/
│   │   ├── main_window.py         # Janela principal e atalhos globais
│   │   ├── theme.py               # Carregamento de fontes, DESIGN_TOKENS e DARK_DESIGN_TOKENS
│   │   ├── components/            # top_bar.py, left_sidebar.py, center_workspace.py, a4_viewer.py,
│   │   │                          # page_grid.py, markdown_viewer.py, settings_workspace.py,
│   │   │                          # batch_modal.py, progress_modal.py, help_modal.py, audit_log_dialog.py,
│   │   │                          # external_ai_consent.py, footer.py, icon_provider.py, toast.py, etc.
│   │   └── drawers/               # drawer_manager.py, drawer_catalogue.py, drawer_details.py,
│   │                              # drawer_library.py, tool_options.py
│   └── utils/                     # atomic_io.py, formatters.py, hasher.py, image_helpers.py, system_info.py
└── tests/                         # Suíte pytest (conftest.py + test_*.py)
```

---

## 5. As 3 Ferramentas Principais (`TOOLS_CATALOG`)

| ID | Ferramenta | Motor Principal | Saída |
|---|---|---|---|
| `ocr` | OCR Inteligente Híbrido | `OCREngine` + `src/engines/ocr/` (Tesseract 5 + VLM opcional) | PDF/A pesquisável lossless (`GlyphLessFont`) |
| `local-ai` | Transcrição com IA | `LocalAIEngine` (`VLMSession`) ou `ExternalAPIProvider` | Transcrição estruturada em Markdown (`.md`) |
| `auditner` | AuditNER & LGPD | `AuditNER` (Regex + Módulo 11 CPF/CNPJ) | Relatório `.xlsx`, destaques e PDF com tarjamento |

---

## 6. Fluxo de Trabalho e Subagentes

1. **Planejar antes de editar:** em tarefas com impacto em múltiplos arquivos, definir objetivo, arquivos envolvidos e critério de aceite antes das edições.
2. **Edição cirúrgica:** ler os trechos-alvo antes de editar e preservar docstrings/comentários não relacionados.
3. **Verificação obrigatória:** após a edição final, executar `python -m ruff check src tests main.py` (quando disponível) e `python -m pytest -m "not slow" -q` (além de testes específicos da área alterada) e inspecionar o `git diff`.
4. **Subagentes opcionais (`.agents/agents/`):** `implementador`, `testador` e `revisor` estão disponíveis sob demanda para isolamento de contexto ou revisão independente de mudanças críticas em `src/core/`, `src/engines/` ou refatorações amplas. Evite colocar dois subagentes editando o mesmo arquivo simultaneamente.
