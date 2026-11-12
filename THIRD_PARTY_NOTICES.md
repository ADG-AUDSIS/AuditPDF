# Declarações e Licenças de Terceiros — AuditPDF

**Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)**  
**Auditoria-Geral (ADG) / Subcontroladoria de Auditoria e Conformidade (SUBAC)**

O **AuditPDF** incorpora e utiliza bibliotecas, fontes tipográficas, modelos de inteligência artificial e componentes de código aberto desenvolvidos por terceiros. Este documento declara os direitos autorais, avisos e licenças correspondentes a cada componente, em conformidade com as exigências legais de distribuição.

---

## 1. Licença do Projeto AuditPDF

- **Software:** AuditPDF  
- **Titular dos Direitos Autorais:** Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)  
- **Licença:** **GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)**  
- **Texto da Licença:** Consulte o arquivo [`LICENSE`](LICENSE) na raiz do repositório.

---

## 2. Bibliotecas de Terceiros e Dependências de Software

### PyMuPDF (fitz)
- **Autor / Mantenedor:** Artifex Software, Inc.
- **Licença:** GNU Affero General Public License v3.0 (AGPL v3+)
- **Website:** [https://github.com/pymupdf/PyMuPDF](https://github.com/pymupdf/PyMuPDF)
- **Uso:** Inspeção estrutural de PDFs, zoom de alta resolução, busca textual vetorial e renderização de miniaturas.

### PySide6 (Qt6 for Python)
- **Autor / Mantenedor:** The Qt Company Ltd.
- **Licença:** GNU Lesser General Public License v3.0 (LGPL v3)
- **Website:** [https://www.qt.io/qt-for-python](https://www.qt.io/qt-for-python)
- **Uso:** Framework de interface gráfica para desktop (PySide6 / Qt 6.7+).

### llama-cpp-python
- **Autor / Mantenedor:** Georgi Gerganov, Andrei Betlen e contribuidores
- **Licença:** MIT License
- **Website:** [https://github.com/abetlen/llama-cpp-python](https://github.com/abetlen/llama-cpp-python)
- **Uso:** Motor de inferência C/C++ de modelos de linguagem e visão (VLM) em formato GGUF com aceleração por CPU/GPU.

### Tesseract OCR
- **Autor / Mantenedor:** Ray Smith, Google LLC, Equipe Tesseract e UB-Mannheim
- **Licença:** Apache License 2.0
- **Website:** [https://github.com/tesseract-ocr/tesseract](https://github.com/tesseract-ocr/tesseract)
- **Uso:** Motor de reconhecimento óptico de caracteres e análise de layout hOCR/TSV.

### OpenCV (opencv-python-headless)
- **Autor / Mantenedor:** Open Source Computer Vision Library (OpenCV team)
- **Licença:** Apache License 2.0
- **Website:** [https://opencv.org/](https://opencv.org/)
- **Uso:** Pré-processamento morfológico de imagens, auto-deskew por transformada de Hough e detecção de tabelas Lattice/Stream.

### openpyxl
- **Autor / Mantenedor:** Eric Gazoni, Charlie Clark
- **Licença:** MIT License
- **Website:** [https://openpyxl.readthedocs.io/](https://openpyxl.readthedocs.io/)
- **Uso:** Geração e formatação nativa de planilhas contábeis Microsoft Excel (`.xlsx`) com fórmulas IEEE-754 e células mescladas.

### Pillow (PIL Fork)
- **Autor / Mantenedor:** Jeffrey A. Clark (Alex) e contribuidores do Pillow
- **Licença:** HPND License (Historical Permission Notice and Disclaimer)
- **Website:** [https://python-pillow.org/](https://python-pillow.org/)
- **Uso:** Manipulação e conversão de formatos de imagem rasterizada.

### keyring
- **Autor / Mantenedor:** Jason R. Coombs e contribuidores
- **Licença:** MIT License
- **Website:** [https://github.com/jaraco/keyring](https://github.com/jaraco/keyring)
- **Uso:** Armazenamento seguro de chaves de API no cofre de credenciais nativo do sistema operacional (Windows Credential Manager).

### Pydantic & Pydantic-Settings
- **Autor / Mantenedor:** Samuel Colvin e contribuidores da Pydantic
- **Licença:** MIT License
- **Website:** [https://docs.pydantic.dev/](https://docs.pydantic.dev/)
- **Uso:** Validação estrita de esquemas de dados, tipagem e configurações JSON.

### psutil
- **Autor / Mantenedor:** Jay Loden, Dave Daeschler, Giampaolo Rodola
- **Licença:** BSD 3-Clause License
- **Website:** [https://github.com/giampaolo/psutil](https://github.com/giampaolo/psutil)
- **Uso:** Monitoramento de memória RAM (RSS) em tempo real pelo `MemoryGovernor`.

---

## 3. Fontes Tipográficas Embutidas

### GlyphLessFont (`resources/fonts/GlyphLessFont.ttf`)
- **Origem:** Derivada da fonte `pdf.ttf` integrante do projeto Tesseract OCR (Google LLC).
- **Licença:** **Apache License 2.0**
- **Finalidade:** Injeção de camada de texto invisível e pesquisável (`render_mode=3`) em conformidade com o padrão ISO 19005 (PDF/A), preservando 100% da resolução visual da folha original (lossless).

### Barlow Semi Condensed
- **Designers:** Jeremy Tribby e contribuidores
- **Licença:** **SIL Open Font License, Version 1.1 (OFL 1.1)**
- **Website:** [https://fonts.google.com/specimen/Barlow+Semi+Condensed](https://fonts.google.com/specimen/Barlow+Semi+Condensed)
- **Finalidade:** Tipografia institucional do Design System CGM-Rio nos componentes da interface.

### Hepta Slab
- **Designer:** Mike LaGattuta
- **Licença:** **SIL Open Font License, Version 1.1 (OFL 1.1)**
- **Website:** [https://fonts.google.com/specimen/Hepta+Slab](https://fonts.google.com/specimen/Hepta+Slab)
- **Finalidade:** Tipografia de títulos e numerais de destaque contábil.

---

## 4. Modelos Neurais de Linguagem e Visão (VLM)

### NuExtract3 (NuMind)
- **Desenvolvedor:** NuMind Inc.
- **Licença:** **Apache License 2.0**
- **Arquivos:** `NuExtract3-Q5_K_M.gguf` e `NuExtract3-Q5_K_M-mmproj-BF16.gguf`
- **Uso:** Modelo VLM oficial recomendado para OCR híbrido inteligente e transcrição semântica multimodal com suporte a `thinking_mode`.

### Qwen3-VL 4B Instruct (Alibaba Cloud)
- **Desenvolvedor:** Alibaba Cloud / Equipe Qwen
- **Licença:** **Apache License 2.0**
- **Arquivos:** `4B.gguf` e `4B-mmproj.gguf`
- **Uso:** Modelo VLM alternativo de alta precisão para visão e linguagem multimodal.

---

## 5. Resumo das Licenças Aplicadas

| Componente | Tipo | Licença | Termo Copyleft |
|---|---|---|---|
| **AuditPDF** | Aplicação Principal | GNU AGPL v3+ | Sim (Código Aberto) |
| **PyMuPDF** | Biblioteca Python/C | GNU AGPL v3+ | Sim (Recíproca AGPL) |
| **PySide6 / Qt6** | GUI Framework | GNU LGPL v3 | Sim (LGPL para bibliotecas dinâmicas) |
| **llama-cpp-python** | Motor VLM C++ | MIT | Não (Permissiva) |
| **Tesseract OCR** | Motor OCR C++ | Apache 2.0 | Não (Permissiva com Patentes) |
| **GlyphLessFont** | Fonte Tipográfica | Apache 2.0 | Não (Permissiva) |
| **OpenCV** | Visão Computacional | Apache 2.0 | Não (Permissiva) |
| **openpyxl** | Manipulação Excel | MIT | Não (Permissiva) |
| **Pillow** | Processamento Imagem | HPND | Não (Permissiva) |
| **keyring** | Cofre de Senhas | MIT | Não (Permissiva) |
| **Barlow Semi Condensed** | Fonte Tipográfica | OFL 1.1 | Permissiva para Fontes |
| **Hepta Slab** | Fonte Tipográfica | OFL 1.1 | Permissiva para Fontes |
| **NuExtract3** | Pesos VLM GGUF | Apache 2.0 | Não (Permissiva) |
| **Qwen3-VL 4B** | Pesos VLM GGUF | Apache 2.0 | Não (Permissiva) |
