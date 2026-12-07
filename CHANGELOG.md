# Changelog

Todas as mudanças notáveis do **AuditPDF** serão documentadas neste arquivo.

O formato segue [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e este projeto adota [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [1.0.0] - 2026-12-07

### Adicionado
- **Portabilidade Linux (`x86_64`) e Pacote Portátil `.tar.xz` (`packaging/linux/`):**
  - Suporte nativo ao padrão **XDG Base Directory** (`~/.local/share/auditpdf` e `~/.cache/auditpdf/tmp`), proteção multiplataforma em `src/config/secrets.py` (sem importação de `ctypes.wintypes` fora do Windows), resolução Linux de Tesseract/`tessdata`, fallback `QDesktopServices` ao abrir arquivos externos e suporte a `.so` versionados do `llama-cpp`.
  - Pipeline de build reproduzível `packaging/linux/build_linux.sh` e `packaging/linux/Dockerfile.build` (base `ubuntu:24.04` / `glibc 2.39`) gerando `AuditPDF-v1.0.0-bin-Ubuntu-x64.tar.xz` com Tesseract OCR 5 (`por`, `eng`, `osd`) e `llama-cpp` (CPU + GPU Vulkan) embutidos, além dos utilitários opcionais sem `sudo` (`instalar-atalho.sh` com escape FreeDesktop e `baixar-modelos-ia.sh` com verificação SHA-256 fail-closed).
- **CI/CD Multiplataforma Portável (`.github/workflows/`):**
  - `ci.yml` executando Ruff e `pytest -m "not slow"` em matriz Windows + Ubuntu 24.04 com permissões mínimas (`contents: read`) e `tessdata_fast` fixado na tag `4.1.0`.
  - `release.yml` automatizando o build Windows (`.exe`) + Linux (`.tar.xz`), validação `APP_VERSION == tag`, geração de `SHA256SUMS.txt` e publicação no GitHub Releases a cada tag `v*.*.*`.
- **Empacotamento e Instaladores Windows (`packaging/`):**
  - Receita PyInstaller (`--onedir`, sem console) em `packaging/auditpdf.spec` com **Tesseract OCR 5** (`por`, `eng`, `osd`) e `llama-cpp-python` (CPU + GPU Vulkan) embutidos.
  - Instalador **Inno Setup 6** em Português do Brasil (`packaging/auditpdf.iss`, sem exigência de privilégios de administrador) nos modos **Online Leve** (download opcional integrado de NuExtract3 e/ou Qwen3.5-4B) e **Offline Completo** (modelo VLM embutido via `DiskSpanning`).
  - Pipeline automatizado de release em `packaging/build_release.ps1` e gerador de ícone multi-resolução `packaging/generate_icon.py` (`resources/branding/auditpdf.ico`).
- **AuditNER & LGPD Interativo em 2 Etapas e Trilha de Auditoria dedicada:**
  - Revisão visual sobre a prancha A4, desenho de **Tarja Manual** (inclusive em imagens/scans), **Desfazer (`Ctrl+Z`)**, tarjamento parcial de CPF fail-closed e exportação pós-revisão em PDF/Excel.
  - Novo diálogo rolável e filtrável `AuditLogDialog` (`src/ui/components/audit_log_dialog.py`) com escape HTML em tooltips e tolerância a falhas de leitura.
- **Experiência de Uso (UX) e Guia Didático:**
  - Tooltips explicativos nos 3 motores de reconhecimento de OCR (`Híbrido (IA)`, `Rápido` e `Precisão`).
  - Dica contextual dinâmica de recomendação de modelos (`NuExtract3` para Transcrição com IA e *Thinking Mode*; `Qwen3.5-4B` para OCR Inteligente), desmarcando automaticamente o *Thinking Mode* ao selecionar `Qwen` na Transcrição com aviso discreto caso reativado manualmente.
  - Refatoração completa do `HelpModal` em 5 abas didáticas (*Guia de Uso*, *Ferramentas e IA*, *Atalhos e Dicas*, *Privacidade e LGPD* e *Licença e Avisos Legais*).
- **Modularização do motor VLM (`src/engines/vlm/`) e Suíte de Regressão:**
  - Separação dedicada de hardware (`hardware.py`), encoding (`encoding.py`), cabeçalhos GGUF (`gguf_header.py`) e parsers estruturados (`parsers.py`).
  - Guarda global anti-VLM real em `tests/conftest.py` e suíte rápida ampliada para **333 testes automatizados** (`tests/test_audit_remediation.py`, `tests/test_packaging_runtime.py`, `tests/test_db_and_utils.py`, etc.).

### Segurança e Privacidade (LGPD)
- **Tarjamento Parcial de CPF fail-closed (`src/engines/audit_ner.py`):** correção de recortes com prefixo colado (ex.: `CPF:123...`), texto rotacionado, CPFs multi-linha e divergência textual (fallback seguro para tarjamento integral); remoção adicional de widgets AcroForm e arquivos anexados durante a redação; exportação Excel atômica (`replace_file_atomic`) e reciclagem de RAM a cada 25 páginas.
- **Proteção SSRF e redirecionamentos (`src/engines/providers/api_provider.py`):** bloqueio de hosts de metadados de nuvem, CGNAT (`100.64.0.0/10`), IPs numéricos/abreviados, resolução DNS em abertura real de socket, bloqueio de downgrade `HTTPS -> HTTP` e remoção de cabeçalhos sensíveis em redirecionamentos cross-origin.
- **Consentimento de API externa por finalidade (`src/ui/components/external_ai_consent.py`):** consentimento para teste de conexão/auto-detecção não autoriza automaticamente transmissão de documentos.
- **Isolamento do visualizador Markdown (`src/ui/components/markdown_viewer.py`):** bloqueio incondicional (`return None`) em `_OfflineMarkdownBrowser.loadResource()` contra carregamento de recursos remotos, `file://` e caminhos UNC/SMB.
- **Allowlist em abertura externa e escape de HTML:** restrição de extensões em `MainWindow._safe_open_external` e escape consistente em `AuditLogDialog`, `CenterWorkspace`, `DrawerLibrary` e `NEROptionsWidget`.

### Alterado e Corrigido
- **Catálogo enxuto com 3 ferramentas oficiais:** `OCR Inteligente Híbrido`, `Transcrição com IA` e `AuditNER & LGPD` (com rótulo amigável para a validação de CPF/CNPJ na regra da Receita Federal).
- **Prevenção de cortes em transcrições VLM (`src/engines/local_ai_engine.py`):** ampliação de `max_tokens_cap` (respeitando `n_ctx // 2`) e retry automático sem *Thinking Mode* quando a geração trunca por limite de tokens (`finish_reason == "length"`).
- **Camada de texto invisível em páginas rotacionadas (`src/engines/ocr/text_layer.py`):** cálculo exato de ângulo efetivo e origem para páginas com OSD 90°/270° e `skew_angle` não-nulo.
- **Core, SQLite, Card 4 e BatchModal (`src/core/`, `src/db/`, `src/ui/`, `src/utils/`):** ordem segura de `busy_timeout` antes de `WAL`, limpeza de `_current_worker` no `JobController`, desambiguação de nomes em lote (`resolve_batch_output_filepaths`), aplicação real da pasta de saída padrão do Card 4, preservação de chaves de API com trava offline ativa, contraste WCAG AA e correção do parser monetário brasileiro.
- **Dependências saneadas (`pyproject.toml`):** remoção de bibliotecas não utilizadas (`python-docx`, `pymupdf4llm`, `pymupdf-layout`, `onnxruntime`, `opencv-python` duplicado), declaração explícita de `numpy` e `secretstorage` (Linux) e atualização completa de `README.md`, `AGENTS.md`, `DESIGN.md` e `THIRD_PARTY_NOTICES.md`.

### Removido
- Funcionalidade **Extrair Tabelas** (`src/engines/table_extractor.py`, `src/engines/excel_exporter.py`, `tests/test_table_accuracy.py`, atalho `Ctrl+E` e opções relacionadas).
- Componentes de interface, seletores QSS e ativos obsoletos sem uso (`history_table.py`, `library_sidebar.py`, `nav_rail.py`, `stage_viewport.py`, 10 ícones SVG não referenciados e constantes legadas).
- Script legado `iniciar_auditpdf.bat`, wheel binário versionado em `resources/wheels/` e artefato de desenvolvimento `skills-lock.json` (distribuição oficial padronizada via pacotes de build Windows e Linux).
