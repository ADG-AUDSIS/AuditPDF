# Changelog

Todas as mudanças notáveis do **AuditPDF** serão documentadas neste arquivo.

O formato segue [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e este projeto adota [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [1.0.0] - 2026-11-27

### Adicionado
- **Portabilidade Linux (`x86_64`) e Pacote Portátil `.tar.xz` (`packaging/linux/`):**
  - Suporte nativo ao padrão **XDG Base Directory** (`~/.local/share/auditpdf` e `~/.cache/auditpdf/tmp`), proteção multiplataforma em `src/config/secrets.py` (sem importação de `ctypes.wintypes` fora do Windows), resolução Linux de Tesseract/`tessdata`, fallback `QDesktopServices` ao abrir arquivos externos e suporte a `.so` versionados do `llama-cpp`.
  - Pipeline de build reproduzível `packaging/linux/build_linux.sh` e `packaging/linux/Dockerfile.build` (base `ubuntu:24.04` / `glibc 2.39`) gerando `AuditPDF-v1.0.0-bin-Ubuntu-x64.tar.xz` com Tesseract OCR 5 (`por`, `eng`, `osd`) e `llama-cpp` (CPU + GPU Vulkan) embutidos, além dos utilitários opcionais sem `sudo` (`instalar-atalho.sh` e `baixar-modelos-ia.sh`).
- **CI/CD Multiplataforma Portável (`.github/workflows/`):**
  - `ci.yml` executando `pytest -m "not slow"` em matriz Windows + Ubuntu 24.04.
  - `release.yml` automatizando o build e publicação de Windows (`.exe`) + Linux (`.tar.xz`) no GitHub Releases a cada tag `v*.*.*`.
- **Empacotamento e Instaladores Windows (`packaging/`):**
  - Receita PyInstaller (`--onedir`, sem console) em `packaging/auditpdf.spec` com **Tesseract OCR 5** (`por`, `eng`, `osd`) e `llama-cpp-python` (CPU + GPU Vulkan) embutidos.
  - Instalador **Inno Setup 6** em Português do Brasil (`packaging/auditpdf.iss`, sem exigência de privilégios de administrador) nos modos **Online Leve** (download opcional integrado de NuExtract3 e/ou Qwen3-VL-4B) e **Offline Completo** (modelo VLM embutido via `DiskSpanning`).
  - Pipeline automatizado de release em `packaging/build_release.ps1` e gerador de ícone multi-resolução `packaging/generate_icon.py` (`resources/branding/auditpdf.ico`).
- **Execução empacotada zero-configuração:** resolução automática de Tesseract embutido (`TESSDATA_PREFIX`), DLLs do `llama_cpp` (`os.add_dll_directory`) e descoberta multi-diretório de modelos GGUF (`<instalação>/models` e `%APPDATA%/CGM-Rio/AuditPDF/models`), além do botão **Abrir Pasta de Modelos** nas Configurações.
- **Modularização do motor VLM (`src/engines/vlm/`):** separação dedicada de leitura de cabeçalhos GGUF (`gguf_header.py`) e parsers estruturados (`parsers.py`).
- **Cobertura de testes ampliada:** novos testes em `tests/test_packaging_runtime.py` e `tests/test_db_and_utils.py` (251 testes rápidos passando).

### Alterado
- **Catálogo enxuto com 3 ferramentas oficiais:** `OCR Inteligente Híbrido`, `Transcrição com IA` e `AuditNER & LGPD` (mantendo exportação Excel segura com proteção CWE-1236 e mascaramento LGPD).
- **Dependências saneadas (`pyproject.toml` e `iniciar_auditpdf.bat`):** remoção de bibliotecas não utilizadas (`python-docx`, `pymupdf4llm`, `pymupdf-layout`, `onnxruntime`, `opencv-python` duplicado) mantendo `opencv-python-headless`.
- **OCR híbrido, banco SQLite e segurança:** refatorações de alinhamento/guardas de OCR, escrita atômica de configurações/checkpoints, robustez de credenciais e atualização completa de `README.md`, `AGENTS.md` e `THIRD_PARTY_NOTICES.md`.

### Removido
- Funcionalidade **Extrair Tabelas** (`src/engines/table_extractor.py`, `src/engines/excel_exporter.py`, `tests/test_table_accuracy.py`, atalho `Ctrl+E` e opções relacionadas).
- Componentes de interface, seletores QSS e ativos obsoletos sem uso (`history_table.py`, `library_sidebar.py`, `nav_rail.py`, `stage_viewport.py`, 10 ícones SVG não referenciados e constantes legadas).
