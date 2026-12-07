# AuditPDF — Avisos Legais, Licença e Componentes de Terceiros

## 1. Sobre o AuditPDF

O **AuditPDF** é uma aplicação desktop de código aberto para leitura inteligente (OCR híbrido com Tesseract 5 e IA local opcional), transcrição estruturada em Markdown e identificação/tarjamento de dados sensíveis (AuditNER & LGPD), desenvolvida pela equipe técnica da **AUDSIS-ADG-SUBAC / Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)**.

Este documento reúne o aviso legal, a licença principal do software e a relação de bibliotecas, motores, fontes, ícones, ferramentas e modelos opcionais de terceiros utilizados ou suportados pelo projeto.

---

## 2. Aviso Legal / Disclaimer

- O programa é licenciado sob a GNU Affero General Public License versão 3 ou posterior (GNU AGPL v3+) e fornecido “como está”, sem qualquer garantia de qualidade, funcionalidade, disponibilidade, segurança ou compatibilidade;
- O uso do programa é por conta e risco do usuário, que assume toda a responsabilidade pelos resultados e consequências do uso do software, isentando os desenvolvedores e outros contribuidores de qualquer responsabilidade legal ou moral;
- O usuário deve respeitar os direitos e deveres que a licença GNU AGPL v3+ lhe confere, bem como os direitos autorais e a privacidade de terceiros;
- O usuário deve zelar pela segurança das informações geradas pelo programa, especialmente aquelas produzidas pelas ferramentas de OCR, transcrição por IA e tarjamento, que podem violar direitos autorais, perder dados, gerar resultados imprecisos ou ainda invadir a privacidade de terceiros;
- O usuário não deve utilizar o programa para fins ilícitos ou prejudiciais;
- O usuário do programa está sujeito às leis e normas internacionais que versam sobre a proteção aos dados pessoais e, se for brasileiro ou estiver em território brasileiro, está sujeito à legislação brasileira, especialmente à Lei Geral de Proteção de Dados Pessoais (LGPD), Lei nº 13.709, de 14 de agosto de 2018, que dispõe sobre o tratamento de dados pessoais, inclusive nos meios digitais, por pessoa natural ou por pessoa jurídica de direito público ou privado, com o objetivo de proteger os direitos fundamentais de liberdade e de privacidade e o livre desenvolvimento da personalidade da pessoa natural;
- Ao utilizar o AuditPDF, o usuário concorda em respeitar os princípios, os direitos e as obrigações previstos nas leis e normas internacionais que versam sobre a proteção aos dados pessoais e na LGPD, bem como as normas e as orientações da Autoridade Nacional de Proteção de Dados (ANPD), órgão responsável no Brasil por fiscalizar e aplicar sanções pelo descumprimento da lei;
- O usuário do AuditPDF deve estar ciente das disposições das leis e normas que versam sobre a proteção aos dados pessoais no seu país e, no caso do Brasil, ciente da LGPD e das responsabilidades que ela impõe aos agentes de tratamento de dados pessoais, como o controlador, o operador e o encarregado. O usuário do programa deve obter o consentimento livre, informado e inequívoco do titular dos dados pessoais, sempre que necessário, para realizar o tratamento dos dados, respeitando a finalidade, a adequação, a necessidade, a transparência e a segurança dos dados;
- O usuário brasileiro do AuditPDF deve comunicar à ANPD e ao titular dos dados pessoais qualquer incidente de segurança que possa acarretar risco ou dano relevante aos titulares, bem como adotar medidas para mitigar os efeitos do incidente;
- O usuário do AuditPDF de fora do território brasileiro, e que não mantenha relações com o Brasil, deve comunicar ao órgão governamental do seu país, responsável em receber informações sobre incidentes com dados pessoais, e ao titular dos dados pessoais, qualquer incidente de segurança que possa acarretar risco ou dano relevante aos titulares, bem como adotar medidas para mitigar os efeitos do incidente; e
- Por fim, o usuário do programa deve estar atento às sanções administrativas previstas nas leis e normas do seu país e, em se tratando do Brasil, deve estar atento às sanções administrativas previstas na LGPD, que podem variar desde advertências até multas de até 2% do faturamento anual da organização* no Brasil, limitado a R$ 50 milhões por infração.

**Nota:** Entende-se por organização qualquer pessoa jurídica de direito público ou privado que realize o tratamento de dados pessoais no Brasil, independentemente do país onde esteja localizada a sede ou o estabelecimento responsável pelo tratamento.

---

## 3. Licença do AuditPDF

```text
Copyright (C) 2026 AUDSIS-ADG-SUBAC-Controladoria Geral do Município | Prefeitura da Cidade do Rio de Janeiro

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU Affero General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
```

- **Identificador SPDX:** `AGPL-3.0-or-later`
- **Texto Integral:** [`LICENSE`](LICENSE)
- **Uso Público Irrestrito:** O código-fonte do AuditPDF é software livre aberto ao público em geral. Qualquer pessoa física, órgão público, empresa, pesquisador ou instituição que obtiver o projeto pode executar, estudar, modificar e redistribuir o software livremente, respeitando as condições de reciprocidade (*copyleft*) e preservação de avisos da GNU AGPL v3+.
- **Aviso de Marcas e Símbolos Oficiais (GNU AGPL v3, Seção 7(e)):** A licença do código-fonte não concede autorização para uso dos brasões, emblemas, marcas comerciais ou logotipos institucionais oficiais da Prefeitura da Cidade do Rio de Janeiro ou da CGM-Rio (incluindo os ativos em `resources/branding/`) para promover ou endossar versões derivadas distribuídas por terceiros.

---

## 4. Bibliotecas Python utilizadas (`dependencies` em `pyproject.toml`)

Além dos módulos da biblioteca padrão do Python (licenciados sob a **Python Software Foundation License** — veja em <https://docs.python.org/3/license.html>), o AuditPDF utiliza as seguintes bibliotecas declaradas em [`pyproject.toml`](pyproject.toml):

- **PyMuPDF (`fitz`)** — Artifex Software, Inc.  
  Biblioteca de alto desempenho para leitura, gravação estrutural, renderização, busca textual, tarjamento digital e inserção de camada de texto invisível em PDFs. Licenciada sob `AGPL-3.0-or-later` (licenciamento dual com opção comercial da Artifex; utilizada neste projeto sob AGPLv3+). Veja em: <https://github.com/pymupdf/PyMuPDF> e <https://pymupdf.readthedocs.io/>.

- **PySide6 (Qt for Python)** — The Qt Company Ltd.  
  Framework da interface gráfica desktop em Qt6 (janelas, painéis, estilização QSS, renderização SVG e `QThreadPool`). Licenciada sob `LGPL-3.0-only` (disponibilizada sob `LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`; utilizada em conformidade com LGPLv3). Veja em: <https://www.qt.io/qt-for-python>.

- **OpenCV (`opencv-python-headless`)** — OpenCV Team / Intel / Itseez e contribuidores  
  Utilizada no pré-processamento de imagens para OCR (correção de inclinação via transformada de Hough e detecção de páginas em branco). Licenciada sob `Apache-2.0`. Veja em: <https://opencv.org/>.

- **openpyxl** — Eric Gazoni, Charlie Clark e contribuidores  
  Geração de planilhas Microsoft Excel (`.xlsx`) para o inventário de entidades e conformidade LGPD do AuditNER. Licenciada sob `MIT`. Veja em: <https://openpyxl.readthedocs.io/>.

- **pytesseract** — Matthias Lee, Samuel Hoffstaetter e contribuidores  
  Interface Python para invocação do executável Tesseract OCR 5 via hOCR/TSV e extração textual. Licenciada sob `Apache-2.0`. Veja em: <https://github.com/madmaze/pytesseract>.

- **Pydantic** — Samuel Colvin e contribuidores Pydantic  
  Validação de esquemas e persistência tipada das configurações locais em `settings.json`. Licenciada sob `MIT`. Veja em: <https://docs.pydantic.dev/>.

- **Jinja2 e MarkupSafe** — Pallets Projects  
  Motor de templates utilizado em nível de módulo pelos formatadores de chat do `llama-cpp-python` (empacotados nos binários de distribuição). Licenciadas sob `BSD-3-Clause`. Veja em: <https://palletsprojects.com/p/jinja/>.

- **diskcache** — Grant Jenks  
  Cache local utilizado pelo `llama-cpp-python` (empacotado nos binários de distribuição). Licenciada sob `Apache-2.0`. Veja em: <https://grantjenks.com/docs/diskcache/>.

- **psutil** — Giampaolo Rodola, Jay Loden, Dave Daeschler e contribuidores  
  Monitoramento em tempo real do uso de memória RAM do processo e da memória disponível no sistema (`MemoryGovernor`). Licenciada sob `BSD-3-Clause`. Veja em: <https://github.com/giampaolo/psutil>.

- **Pillow (PIL Fork)** — Jeffrey A. Clark (Alex) e contribuidores do Pillow  
  Conversão e redimensionamento de imagens rasterizadas para pré-processamento e inferência multimodal. Licenciada sob `MIT-CMU` (*Historical Permission Notice and Disclaimer — HPND / Pillow License*). Veja em: <https://python-pillow.org/>.

- **keyring** *(e backends de plataforma `pywin32-ctypes`, `SecretStorage` e `jeepney`)* — Jason R. Coombs e contribuidores  
  Armazenamento seguro de chaves de API opcionais no cofre de credenciais do sistema operacional (Windows Credential Manager via `pywin32-ctypes` [`BSD-3-Clause`]; Linux Secret Service via `SecretStorage` [`BSD-3-Clause`] e `jeepney` [`MIT`]). `keyring` é licenciada sob `MIT`. Veja em: <https://github.com/jaraco/keyring>.

- **NumPy** — NumPy Developers  
  Computação numérica com arrays multidimensionais utilizada no pré-processamento e alinhamento de imagens de OCR (dependência do OpenCV). Licenciada sob `BSD-3-Clause`. Veja em: <https://numpy.org/>.

---

## 5. Motor de OCR e Backend de IA Local

### 5.1. Tesseract OCR 5 e Leptonica
- **Mantenedores:** Ray Smith, Google LLC, comunidade Tesseract OCR e mantenedores de binários Windows (UB-Mannheim); biblioteca subjacente **Leptonica** (Dan Bloomberg).
- **Licenças (SPDX):** `Apache-2.0` (Tesseract OCR 5) e `BSD-2-Clause` (Leptonica, mais bibliotecas permissivas de imagem empacotadas junto ao runtime, como `zlib`, `libpng` e `libtiff`).
- **Links:** <https://github.com/tesseract-ocr/tesseract>, <https://tesseract-ocr.github.io> e <http://www.leptonica.org/>.
- **Observação:** Não são embutidos no código-fonte Git, mas **são empacotados nos releases oficiais** Windows (Inno Setup) e Linux (`.tar.xz`) com os dados de idioma `por`, `eng` e `osd`. Em execução direta via código-fonte, devem estar instalados no sistema operacional.

### 5.2. `llama-cpp-python` e `llama.cpp` (`[project.optional-dependencies].ai`)
- **Mantenedores:** Andrei Betlen (`llama-cpp-python`) / Georgi Gerganov e contribuidores (`llama.cpp`).
- **Licença (SPDX):** `MIT`.
- **Links:** <https://github.com/abetlen/llama-cpp-python>.
- **Uso no Projeto:** Inferência local em CPU/GPU (Vulkan/CUDA) de modelos multimodais em formato GGUF. Empacotado nos releases oficiais Windows e Linux (ou instalado via `pip` em ambiente de desenvolvimento sob os mesmos termos da licença MIT original).

### 5.3. Modelos Multimodais Locais Opcionais (`models/`)
Os pesos binários em formato `.gguf` **não são distribuídos neste repositório Git** (ignorados no [`.gitignore`](.gitignore)) e devem ser obtidos separadamente pelo usuário conforme os termos de cada projeto:

- **NuExtract3 (Padrão Recomendado)** — NuMind · Licença: `Apache-2.0`
  - Repositório: <https://huggingface.co/numind/NuExtract3-GGUF>
  - Arquivos esperados em `models/`: `NuExtract3-Q5_K_M.gguf` e `NuExtract3-Q5_K_M-mmproj-BF16.gguf` (renomeado a partir de `mmproj-NuExtract3-BF16.gguf`).

- **Qwen3.5-4B (Alternativo)** — Alibaba Cloud / Equipe Qwen (quantização GGUF dinâmica por `unsloth`) · Licença: `Apache-2.0`
  - Repositório: <https://huggingface.co/unsloth/Qwen3.5-4B-GGUF>
  - Arquivos esperados em `models/`: `Qwen3.5-4B-UD-Q4_K_XL.gguf` e `Qwen3.5-4B-UD-Q4_K_XL-mmproj-BF16.gguf` (ou `-mmproj-F16.gguf`, renomeado a partir do arquivo `mmproj` correspondente).

**Nota:** Modelos de terceiros adicionados manualmente pelo usuário na pasta `models/` permanecem regidos pelas licenças definidas por seus respectivos autores. Caso o usuário habilite provedores externos opcionais (Google Gemini, OpenAI, Anthropic Claude ou Ollama/vLLM), o uso dessas APIs sujeita-se aos termos de serviço do respectivo provedor.

---

## 6. Ativos Embutidos no Repositório (`resources/`)

- **GlyphLessFont (`resources/fonts/GlyphLessFont.ttf`)** — Derivada da fonte `pdf.ttf` do projeto Tesseract OCR (Google LLC). Licenciada sob `Apache-2.0`. Usada na injeção da camada de texto pesquisável invisível (`render_mode=3`).
- **Barlow Semi Condensed (`resources/fonts/Barlow_Semi_Condensed/`)** — Copyright 2017 The Barlow Project Authors (<https://github.com/jpt/barlow>). Licenciada sob `OFL-1.1` ([`OFL.txt`](resources/fonts/Barlow_Semi_Condensed/OFL.txt)).
- **Hepta Slab (`resources/fonts/Hepta_Slab/`)** — Copyright 2018 The Hepta Slab Project Authors (<https://github.com/mjlagattuta/Hepta-Slab>). Licenciada sob `OFL-1.1` ([`OFL.txt`](resources/fonts/Hepta_Slab/OFL.txt)).
- **Ícones Vetoriais SVG (`resources/icons/`)** — Ícones vetoriais SVG estilo Lucide / Feather armazenados em `resources/icons/`. Licenciados sob `ISC` (Lucide Contributors) e `MIT` (Feather Icons, Cole Bemis). Veja em: <https://lucide.dev/>.

---

## 7. Ferramentas de Desenvolvimento e Empacotamento (`[project.optional-dependencies].dev`)

- **pytest** — Holger Krekel e equipe pytest-dev. Execução da suíte de testes automatizados em `tests/`. Licenciada sob `MIT`. Veja em: <https://docs.pytest.org/>.
- **Ruff** — Astral Software Inc. Análise estática e checagem de estilo Python em desenvolvimento e CI. Licenciada sob `MIT`. Veja em: <https://docs.astral.sh/ruff/>.
- **PyInstaller** — PyInstaller Development Team. Ferramenta de empacotamento standalone para geração das distribuições Windows e Linux (`packaging/auditpdf.spec`). Licenciada sob `GPL-2.0-or-later WITH Bootloader-exception` (com exceção explícita do bootloader permitindo a distribuição sob a licença principal do aplicativo, `AGPL-3.0-or-later`). Veja em: <https://pyinstaller.org/en/stable/license.html>.
- **Inno Setup 6** — Jordan Russell / Martijn Laan. Gerador dos instaladores Windows (`.exe`) a partir de `packaging/auditpdf.iss`. Licenciada sob a **Inno Setup License** (licença permissiva de redistribuição gratuita para instaladores comerciais e open-source). Veja em: <https://jrsoftware.org/files/is/license.txt>.

---

## 8. Resumo Consolidado (SPDX)

| Componente | Categoria | Licença (SPDX) | Copyleft / Observação |
|---|---|---|---|
| **AuditPDF** | Aplicação Principal | `AGPL-3.0-or-later` | Copyleft de rede; uso público aberto |
| **PyMuPDF (`fitz`)** | Biblioteca Python/C | `AGPL-3.0-or-later` | Copyleft recíproco compatível |
| **PySide6 (Qt6)** | Interface Gráfica | `LGPL-3.0-only` | Copyleft restrito à biblioteca dinâmica |
| **PyInstaller** *(dev)* | Empacotador | `GPL-2.0-or-later WITH Bootloader-exception` | Exceção explícita para distribuição |
| **OpenCV / pytesseract / diskcache** | Visão / OCR / Cache | `Apache-2.0` | Permissiva com concessão de patentes |
| **Tesseract OCR 5** | Motor OCR (embutido em releases) | `Apache-2.0` | Permissiva com concessão de patentes |
| **Leptonica** | Biblioteca de Imagem (Tesseract) | `BSD-2-Clause` | Permissiva |
| **GlyphLessFont** | Fonte Embutida | `Apache-2.0` | Permissiva |
| **llama-cpp-python** *(ai)* | Inferência GGUF | `MIT` | Permissiva (embutido em releases) |
| **openpyxl / Pydantic / keyring / jeepney / pytest / Ruff** | Bibliotecas Python e Lint | `MIT` | Permissiva |
| **Inno Setup 6** *(packaging)* | Instalador Windows | `Inno Setup License` | Permissiva para redistribuição de instaladores |
| **Pillow** | Processamento de Imagem | `MIT-CMU` | Permissiva |
| **psutil / NumPy / Jinja2 / MarkupSafe / pywin32-ctypes / SecretStorage** | Telemetria / Numérica / Templates / Cofre | `BSD-3-Clause` | Permissiva |
| **Ícones SVG** | Ativos Visuais | `ISC` / `MIT` | Permissiva |
| **Barlow Semi Condensed / Hepta Slab** | Fontes Embutidas | `OFL-1.1` | Livre para uso e incorporação em software |
| **NuExtract3 / Qwen3.5-4B** *(ext.)* | Pesos VLM GGUF | `Apache-2.0` | Obtidos separadamente pelo usuário |
