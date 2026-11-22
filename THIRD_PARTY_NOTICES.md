# Avisos e Licenças de Terceiros — AuditPDF

O **AuditPDF** incorpora, interage ou oferece suporte opcional a bibliotecas de código aberto, fontes tipográficas, ícones vetoriais, ferramentas de empacotamento e modelos de inteligência artificial desenvolvidos por terceiros. Este documento consolida os avisos de direitos autorais, licenças (identificadores SPDX) e observações de conformidade aplicáveis à distribuição pública do repositório oficial.

---

## 1. Licença Principal e Escopo Público do AuditPDF

- **Software:** AuditPDF
- **Titular Original dos Direitos Autorais:** Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)
- **Licença:** **GNU Affero General Public License v3.0 or later (`AGPL-3.0-or-later`)**
- **Texto Integral:** [`LICENSE`](LICENSE)

**Disponibilidade Pública Irrestrita:** O código-fonte do AuditPDF é software livre aberto ao público em geral. Qualquer pessoa física, órgão público, empresa, pesquisador ou instituição que obtiver o projeto a partir do repositório oficial pode executar, estudar, modificar e redistribuir o software livremente, respeitando as condições de reciprocidade (*copyleft*) e preservação de avisos da GNU AGPL v3+.

**Marcas e Símbolos Oficiais:** Nos termos da Seção 7(e) da GNU AGPL v3, a licença do código-fonte não concede autorização para uso dos brasões, logotipos ou marcas institucionais oficiais da Prefeitura da Cidade do Rio de Janeiro ou da CGM-Rio (como os ativos em `resources/branding/`) para promover ou endossar versões derivadas distribuídas por terceiros.

---

## 2. Bibliotecas Python de Execução (`dependencies` em `pyproject.toml`)

As dependências abaixo são instaladas via `pip` ao configurar ou empacotar o AuditPDF a partir de [`pyproject.toml`](pyproject.toml):

### PyMuPDF (`fitz`)
- **Mantenedor:** Artifex Software, Inc.
- **Licença (SPDX):** `AGPL-3.0-or-later` (licenciamento dual com opção comercial da Artifex; utilizado neste projeto sob AGPLv3+)
- **Repositório:** <https://github.com/pymupdf/PyMuPDF>
- **Uso no Projeto:** Leitura e gravação estrutural de PDFs, renderização de páginas e miniaturas, busca textual, tarjamento digital e inserção da camada de texto invisível.

### PySide6 (Qt for Python)
- **Mantenedor:** The Qt Company Ltd.
- **Licença (SPDX):** `LGPL-3.0-only` (disponibilizado sob `LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`; utilizado em conformidade com LGPLv3)
- **Website:** <https://www.qt.io/qt-for-python>
- **Uso no Projeto:** Interface gráfica desktop em Qt6 (janelas, painéis, estilização QSS, renderização SVG e `QThreadPool`).

### OpenCV (`opencv-python-headless`)
- **Mantenedor:** OpenCV Team / Intel / Itseez e contribuidores
- **Licença (SPDX):** `Apache-2.0`
- **Website:** <https://opencv.org/>
- **Uso no Projeto:** Pré-processamento de imagens para OCR (auto-deskew via transformada de Hough, detecção de páginas em branco) e análise morfológica de tabelas.

### openpyxl
- **Mantenedor:** Eric Gazoni, Charlie Clark e contribuidores
- **Licença (SPDX):** `MIT`
- **Website:** <https://openpyxl.readthedocs.io/>
- **Uso no Projeto:** Geração de planilhas Microsoft Excel (`.xlsx`) com valores numéricos nativos, células mescladas e fórmulas `=SOMA()`.

### pytesseract
- **Mantenedor:** Matthias Lee, Samuel Hoffstaetter e contribuidores
- **Licença (SPDX):** `Apache-2.0`
- **Repositório:** <https://github.com/madmaze/pytesseract>
- **Uso no Projeto:** Interface Python para invocação do executável Tesseract OCR 5 via hOCR/TSV e extração de texto.

### Pydantic e Pydantic-Settings
- **Mantenedor:** Samuel Colvin e contribuidores Pydantic
- **Licença (SPDX):** `MIT`
- **Website:** <https://docs.pydantic.dev/>
- **Uso no Projeto:** Validação de esquemas e persistência tipada das configurações em `settings.json`.

### psutil
- **Mantenedor:** Giampaolo Rodola, Jay Loden, Dave Daeschler e contribuidores
- **Licença (SPDX):** `BSD-3-Clause`
- **Repositório:** <https://github.com/giampaolo/psutil>
- **Uso no Projeto:** Leitura em tempo real de uso de memória RAM do processo e memória disponível do sistema (`MemoryGovernor`).

### python-docx
- **Mantenedor:** Steve Canny e contribuidores
- **Licença (SPDX):** `MIT`
- **Repositório:** <https://github.com/python-openxml/python-docx>
- **Uso no Projeto:** Dependência declarada para manipulação auxiliar de documentos Word (`.docx`).

### Pillow (PIL Fork)
- **Mantenedor:** Jeffrey A. Clark (Alex) e contribuidores do Pillow
- **Licença (SPDX):** `MIT-CMU` (Historical Permission Notice and Disclaimer — HPND / Pillow License)
- **Website:** <https://python-pillow.org/>
- **Uso no Projeto:** Conversão e redimensionamento de imagens rasterizadas para pré-processamento e inferência multimodal.

### keyring
- **Mantenedor:** Jason R. Coombs e contribuidores
- **Licença (SPDX):** `MIT`
- **Repositório:** <https://github.com/jaraco/keyring>
- **Uso no Projeto:** Armazenamento seguro de chaves de API opcionais no cofre de credenciais do sistema operacional (Windows Credential Manager).

---

## 3. Motor Opcional de Inferência Local (`[project.optional-dependencies].ai`)

### llama-cpp-python (e `llama.cpp` embutido)
- **Mantenedores:** Andrei Betlen (`llama-cpp-python`) / Georgi Gerganov e contribuidores (`llama.cpp`)
- **Licença (SPDX):** `MIT`
- **Repositório:** <https://github.com/abetlen/llama-cpp-python>
- **Uso no Projeto:** Inferência local em CPU/GPU (Vulkan/CUDA) de modelos de visão e linguagem em formato GGUF. Para facilitar a instalação no Windows x64 sem compilador C++, o repositório inclui o pacote binário pré-compilado universal (CPU + GPU Vulkan) em [`resources/wheels/llama_cpp_python-0.3.37-py3-none-win_amd64.whl`](resources/wheels/llama_cpp_python-0.3.37-py3-none-win_amd64.whl), redistribuído sob os mesmos termos da licença MIT original.

---

## 4. Ferramentas de Desenvolvimento e Empacotamento (`[project.optional-dependencies].dev`)

### pytest
- **Mantenedor:** Holger Krekel e equipe pytest-dev
- **Licença (SPDX):** `MIT`
- **Website:** <https://docs.pytest.org/>
- **Uso:** Execução da suíte de testes automatizados em `tests/`.

### PyInstaller
- **Mantenedor:** PyInstaller Development Team
- **Licença (SPDX):** `GPL-2.0-or-later WITH Bootloader-exception`
- **Website:** <https://pyinstaller.org/>
- **Uso:** Ferramenta opcional para empacotamento standalone em Windows. A exceção do bootloader permite a distribuição sob a licença principal do aplicativo (`AGPL-3.0-or-later`).

---

## 5. Dependência Externa do Sistema Operacional

### Tesseract OCR 5
- **Mantenedores:** Ray Smith, Google LLC, comunidade Tesseract OCR e mantenedores de binários Windows (UB-Mannheim)
- **Licença (SPDX):** `Apache-2.0`
- **Repositório:** <https://github.com/tesseract-ocr/tesseract>
- **Observação de Distribuição:** Não é embutido no repositório Git; deve ser instalado separadamente no sistema operacional pelo usuário ou administrador da estação de trabalho.

---

## 6. Ativos Embutidos no Repositório (`resources/`)

### GlyphLessFont (`resources/fonts/GlyphLessFont.ttf`)
- **Origem:** Derivada da fonte `pdf.ttf` do projeto Tesseract OCR (Google LLC)
- **Licença (SPDX):** `Apache-2.0`
- **Finalidade:** Fonte invisível usada na injeção da camada de texto pesquisável (`render_mode=3`) sem alterar a aparência das páginas digitalizadas.

### Barlow Semi Condensed (`resources/fonts/Barlow_Semi_Condensed/`)
- **Copyright:** Copyright 2017 The Barlow Project Authors (<https://github.com/jpt/barlow>)
- **Licença (SPDX):** `OFL-1.1` (SIL Open Font License, Version 1.1)
- **Texto da Licença:** [`resources/fonts/Barlow_Semi_Condensed/OFL.txt`](resources/fonts/Barlow_Semi_Condensed/OFL.txt)

### Hepta Slab (`resources/fonts/Hepta_Slab/`)
- **Copyright:** Copyright 2018 The Hepta Slab Project Authors (<https://github.com/mjlagattuta/Hepta-Slab>)
- **Licença (SPDX):** `OFL-1.1` (SIL Open Font License, Version 1.1)
- **Texto da Licença:** [`resources/fonts/Hepta_Slab/OFL.txt`](resources/fonts/Hepta_Slab/OFL.txt)

### Ícones Vetoriais SVG (`resources/icons/`)
- **Origem:** Ícones de traço vetorial estilo Lucide / Feather gerados via [`src/ui/components/generate_icons.py`](src/ui/components/generate_icons.py)
- **Licença (SPDX):** `ISC` (Lucide Contributors) e `MIT` (Feather Icons, Cole Bemis)
- **Website:** <https://lucide.dev/>

---

## 7. Modelos Multimodais Locais Opcionais (`models/`)

Os pesos binários em formato `.gguf` **não são distribuídos neste repositório Git** (ignorados no [`.gitignore`](.gitignore)) e devem ser obtidos separadamente pelo usuário conforme os termos de cada projeto:

- **NuExtract3** — NuMind · Licença: `Apache-2.0`
  ```text
  Link: https://huggingface.co/numind/NuExtract3-GGUF
  Baixe:
          NuExtract3-Q5_K_M.gguf
          mmproj-NuExtract3-BF16.gguf (salve em models/ como NuExtract3-Q5_K_M-mmproj-BF16.gguf)
  ```

- **Qwen3-VL-4B-Instruct** — Alibaba Cloud / Equipe Qwen (quantização GGUF por `noctrex`) · Licença: `Apache-2.0`
  ```text
  Link: https://huggingface.co/noctrex/Huihui-Qwen3-VL-4B-Instruct-abliterated-GGUF
  Baixe:
          Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M.gguf
          mmproj-F16.gguf (salve em models/ como Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M-mmproj-F16.gguf)
  ```

> Modelos de terceiros adicionados manualmente pelo usuário na pasta `models/` permanecem regidos pelas licenças definidas por seus respectivos autores. Caso o usuário habilite provedores externos opcionais (Google Gemini, OpenAI, Anthropic ou Ollama), o uso dessas APIs sujeita-se aos termos de serviço do respectivo provedor.

---

## 8. Resumo Consolidado (SPDX)

| Componente | Categoria | Licença (SPDX) | Copyleft / Observação |
|---|---|---|---|
| **AuditPDF** | Aplicação Principal | `AGPL-3.0-or-later` | Copyleft de rede; uso público aberto |
| **PyMuPDF (`fitz`)** | Biblioteca Python/C | `AGPL-3.0-or-later` | Copyleft recíproco compatível |
| **PySide6 (Qt6)** | Interface Gráfica | `LGPL-3.0-only` | Copyleft restrito à biblioteca dinâmica |
| **PyInstaller** *(dev)* | Empacotador *(opcional)* | `GPL-2.0-or-later WITH Bootloader-exception` | Exceção explícita para distribuição |
| **OpenCV** | Visão Computacional | `Apache-2.0` | Permissiva com concessão de patentes |
| **pytesseract** | Wrapper OCR | `Apache-2.0` | Permissiva com concessão de patentes |
| **Tesseract OCR 5** *(ext.)* | Binário do Sistema | `Apache-2.0` | Instalado separadamente |
| **GlyphLessFont** | Fonte Embutida | `Apache-2.0` | Permissiva |
| **llama-cpp-python** *(ai)* | Inferência GGUF | `MIT` | Permissiva (inclui wheel Win64) |
| **openpyxl / python-docx / Pydantic / keyring / pytest** | Bibliotecas Python | `MIT` | Permissiva |
| **Pillow** | Processamento de Imagem | `MIT-CMU` | Permissiva |
| **psutil** | Telemetria de Sistema | `BSD-3-Clause` | Permissiva |
| **Ícones SVG** | Ativos Visuais | `ISC` / `MIT` | Permissiva |
| **Barlow Semi Condensed / Hepta Slab** | Fontes Embutidas | `OFL-1.1` | Livre para uso e incorporação em software |
| **NuExtract3 / Qwen3-VL-4B-Instruct** *(ext.)* | Pesos VLM GGUF | `Apache-2.0` | Obtidos separadamente pelo usuário |
