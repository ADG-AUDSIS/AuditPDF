# AuditPDF — OCR Inteligente e Análise Documental com IA Local

**Leitura inteligente, transcrição com IA local e proteção de dados sensíveis em documentos PDF — Versão para Windows 10/11 e Linux x86_64.**

[![Licença: GNU AGPL v3+](https://img.shields.io/badge/Licen%C3%A7a-GNU%20AGPL%20v3%2B-blue.svg)](LICENSE)
[![Python: 3.12+](https://img.shields.io/badge/Python-3.12%2B-green.svg)](pyproject.toml)
[![Interface: PySide6 (Qt6)](https://img.shields.io/badge/Interface-PySide6%20(Qt6)-orange.svg)](src/ui/)
[![Plataforma: Windows 10/11 | Linux x86_64](https://img.shields.io/badge/Plataforma-Windows%2010%2F11%20%7C%20Linux%20x86__64-lightgrey.svg)](#requisitos-do-sistema)

---

## Sobre o AuditPDF

O **AuditPDF** é uma aplicação desktop de código aberto desenvolvida pela equipe técnica da **AUDSIS-ADG-SUBAC / Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)** para apoiar a leitura, a conferência contábil e a revisão de processos administrativos e documentos digitalizados.

Embora tenha sido concebido para a rotina de auditoria pública, o projeto é software livre e está aberto a qualquer pessoa, órgão público, empresa, pesquisador ou estudante que deseje baixar, usar, estudar ou aprimorar a aplicação.

Por padrão, todo o processamento ocorre **100% localmente** no computador do usuário: documentos, planilhas e registros ficam armazenados na máquina local, sem envio automático de telemetria nem necessidade de conexão com a internet. Quando o usuário precisar de maior capacidade computacional para documentos **não sigilosos**, também é possível habilitar opcionalmente provedores externos de IA nas configurações.

---

## O que o AuditPDF faz

### As 3 ferramentas principais

1. **OCR Inteligente Híbrido (`ocr`)**  
   Converte PDFs digitalizados e imagens (`PNG`, `JPG`, `JPEG`, `TIFF`, `BMP`, `WEBP`) em documentos pesquisáveis (com metadados de preservação PDF/A-2b) sem recomprimir nem degradar as páginas originais. Combina a velocidade do **Tesseract OCR 5** com modelos multimodais locais nos trechos mais difíceis — como assinaturas, carimbos e anotações manuscritas —, além de oferecer correção automática de inclinação (*Auto-Deskew*) e remoção opcional de páginas em branco.

2. **Transcrição com IA (`local-ai`)**  
   Interpreta despachos manuscritos, recibos antigos e documentos complexos, gerando uma transcrição limpa e estruturada em **Markdown (`.md`)** visualizável dentro do próprio aplicativo. Oferece 8 diretrizes configuráveis de formatação (como preservar tabelas, remover cabeçalhos repetitivos e padronizar valores monetários) e suporte a instruções personalizadas.

3. **AuditNER & LGPD (`auditner`)**  
   Identifica automaticamente dados sensíveis e informações relevantes no documento: CPFs e CNPJs (com validação matemática dos dígitos verificadores para reduzir falsos positivos), valores em Reais, datas (numéricas e por extenso), números de processo, e-mails, telefones e nomes. Permite destacar ocorrências na tela, exportar um inventário em Excel (com CPFs mascarados) ou gerar uma cópia do PDF com **tarjamento digital definitivo** sobre os dados selecionados.

### Recursos práticos para o dia a dia

- **Processamento de pastas em lote:** selecione ou arraste uma pasta inteira (incluindo subpastas) para processar dezenas ou centenas de arquivos em sequência. Documentos protegidos por senha, vazios ou corrompidos são sinalizados e pulados sem interromper a fila.
- **Retomada automática em documentos longos:** o progresso é gravado em disco a cada 20 páginas processadas. Se o programa fechar ou faltar energia durante uma tarefa extensa, basta abrir o mesmo arquivo para retomar do ponto salvo.
- **Uso equilibrado de memória:** arquivos volumosos são processados em blocos de 50 páginas para manter os buffers do pipeline abaixo de 2 GB de RAM. Caso o equipamento não disponha de memória livre suficiente para os modelos de visão locais, o aplicativo alterna automaticamente para o **Modo Rápido (Tesseract)** para concluir a tarefa sem travamentos.
- **Interface clara e adaptável:** organizada em painéis laterais e palco central de leitura A4, com grade de miniaturas, busca rápida de comandos e texto (`Ctrl+K` / `Ctrl+F`), histórico local em SQLite e alternância entre **Tema Claro** e **Tema Escuro**.

---

## Aviso Legal / Disclaimer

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

## Requisitos do sistema

| Requisito | Modo Rápido (somente Tesseract) | Modo Híbrido / IA Local (VLM) |
|---|---|---|
| **Sistema Operacional** | Windows 10/11 (64-bit) ou Linux x86_64 (`glibc 2.39+`: Ubuntu 24.04+, Debian 13+, Mint 22+) | Windows 10/11 (64-bit) ou Linux x86_64 (`glibc 2.39+`: Ubuntu 24.04+, Debian 13+, Mint 22+) |
| **Processador** | Intel Core i5 / AMD Ryzen 5 ou equivalente (x86_64) | Intel Core i5 / AMD Ryzen 5+ com instruções AVX2 |
| **Memória RAM** | 4 GB de RAM física | Mínimo de **5 GB de RAM livre** ao carregar o modelo |
| **Espaço em Disco** | ~2 GB livres | ~6 GB livres (incluindo pesos GGUF em `models/`) |
| **Permissões** | Usuário padrão (não requer privilégios de Administrador) | Usuário padrão (não requer privilégios de Administrador) |
| **Dependências Externas** | Python 3.12+ e Tesseract OCR 5 (com idioma `por`) | Mesmas do Modo Rápido + `llama-cpp-python` |

---

## Instalação e inicialização

> **Distribuição pronta para Usuários Finais (Zero Configuração):** Baixe na aba **Releases** do GitHub:
> - **Windows:** `AuditPDF-Setup-1.0.0-Online.exe` (instalador Inno Setup sem privilégios de administrador, com Tesseract 5 `por/eng/osd` e `llama-cpp` Vulkan/CPU embutidos e download opcional de modelos VLM).
> - **Linux (x86_64):** `AuditPDF-v1.0.0-bin-Ubuntu-x64.tar.xz` (pacote portátil auto-contido com Tesseract 5 `por/eng/osd` e `llama-cpp` embutidos; extraia com `tar -xf AuditPDF-v1.0.0-bin-Ubuntu-x64.tar.xz` e execute `./AuditPDF`, além dos scripts opcionais `./instalar-atalho.sh` e `./baixar-modelos-ia.sh`).
>
> Para desenvolvimento a partir do código-fonte no Windows, utilize [`iniciar_auditpdf.bat`](iniciar_auditpdf.bat). Para gerar os pacotes de distribuição localmente, utilize [`packaging/build_release.ps1`](packaging/build_release.ps1) (Windows) ou [`packaging/linux/build_linux.sh`](packaging/linux/build_linux.sh) / [`packaging/linux/Dockerfile.build`](packaging/linux/Dockerfile.build) (Linux).

### Método Recomendado: Inicializador Automático no Windows (`iniciar_auditpdf.bat`)

O script [`iniciar_auditpdf.bat`](iniciar_auditpdf.bat) verifica Python 3.12+ e Tesseract OCR 5, cria o ambiente virtual `.venv`, instala todas as dependências (utilizando o pacote pré-compilado universal **CPU + GPU Vulkan** de `llama-cpp-python` em `resources/wheels/`) e abre o aplicativo automaticamente.

#### Passo 1: Obter o projeto
Clone o repositório (ou baixe o código-fonte em `.zip` e extraia em uma pasta de sua preferência):

```powershell
git clone https://github.com/ADG-AUDISIS/AuditPDF.git
cd AuditPDF
```

#### Passo 2: Executar o inicializador
Dê duplo clique em `iniciar_auditpdf.bat` no Explorador de Arquivos ou execute via terminal:

```cmd
:: Iniciar a aplicação (instala dependências automaticamente na primeira vez)
.\iniciar_auditpdf.bat

:: Verificar ambiente sem abrir a interface gráfica
.\iniciar_auditpdf.bat --check

:: Forçar reinstalação das dependências (padrão universal CPU + GPU Vulkan)
.\iniciar_auditpdf.bat --reinstall

:: Alternar explicitamente o backend do motor de IA local (Vulkan, CUDA ou CPU puro)
.\iniciar_auditpdf.bat --gpu
.\iniciar_auditpdf.bat --cuda
.\iniciar_auditpdf.bat --cpu

:: Executar a suíte rápida de testes automatizados
.\iniciar_auditpdf.bat --test
```

#### Passo 3: Conferir o Tesseract OCR 5 (idioma português `por`)
Caso o Tesseract não esteja instalado no sistema, o script tenta instalá-lo via `winget`. Se preferir instalar manualmente:

```powershell
winget install UB-Mannheim.TesseractOCR
```

Certifique-se de incluir o pacote de idioma português (`por.traineddata`). Caso o Tesseract esteja em uma pasta personalizada, aponte o executável `tesseract.exe` na tela de **Configurações Locais** do aplicativo ou defina a variável `TESSERACT_CMD` em um arquivo `.env` na raiz (use [`.env.example`](.env.example) como referência).

---

### Passo Opcional: Baixar e configurar os Modelos de IA Local (`models/`)

Os arquivos de pesos neurais (`.gguf`) não são versionados no Git por excederem os limites de tamanho do repositório. Se não houver modelos na pasta [`models/`](models/), o AuditPDF funciona normalmente no **Modo Rápido (Tesseract OCR 5)**.

Para ativar o **Modo Híbrido** e a ferramenta **Transcrição com IA** localmente, coloque o modelo base e seu projetor multimodal (`mmproj`) diretamente dentro da pasta `models/`:

**Estrutura esperada da pasta `models/`:**
```text
AuditPDF/
└── models/
    ├── NuExtract3-Q5_K_M.gguf                                                ← Padrão recomendado (modelo base)
    ├── NuExtract3-Q5_K_M-mmproj-BF16.gguf                                    ← Projetor de visão do NuExtract3
    ├── Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M.gguf                   ← Alternativo: Qwen3-VL-4B-Instruct
    └── Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M-mmproj-F16.gguf        ← Projetor de visão do Qwen3-VL-4B-Instruct
```

#### Modelo 1: NuExtract3 → Padrão Recomendado
- Link: https://huggingface.co/numind/NuExtract3-GGUF
- Baixe e salve em `models/`:
  - `NuExtract3-Q5_K_M.gguf`
  - `mmproj-NuExtract3-BF16.gguf` → renomeie para **`NuExtract3-Q5_K_M-mmproj-BF16.gguf`**

#### Modelo 2: Qwen3-VL-4B-Instruct → Alternativo
- Link: https://huggingface.co/noctrex/Huihui-Qwen3-VL-4B-Instruct-abliterated-GGUF
- Baixe e salve em `models/` mantendo o nome original do modelo:
  - `Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M.gguf`
  - `mmproj-F16.gguf` (ou `mmproj-BF16.gguf`) → renomeie para **`Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M-mmproj-F16.gguf`** (ou `-mmproj-BF16.gguf`)

**Dica:** A quantização `Q5_K_M` oferece o melhor equilíbrio entre qualidade de leitura e velocidade em CPU. O AuditPDF possui detecção automática (*Auto-Discovery*) na pasta `models/`: qualquer outro par válido `{Nome}.gguf` + `{Nome}-mmproj*.gguf` também é reconhecido automaticamente (veja mais detalhes em [`models/README.md`](models/README.md)).

---

### Método Alternativo: Instalação manual via Código Python

Caso prefira configurar o ambiente manualmente (por exemplo, para desenvolvimento):

1. Tenha **Python 3.12+** e **Tesseract OCR 5** (com `por`) instalados.
2. Execute no terminal:

```powershell
# 1. Clonar o repositório
git clone https://github.com/ADG-AUDISIS/AuditPDF.git
cd AuditPDF

# 2. Criar e ativar o ambiente virtual
python -m venv .venv
.venv\Scripts\activate

# 3. Instalar dependências principais e ferramentas de desenvolvimento
pip install -e ".[dev]"

# 4. Instalar o motor de IA local via wheel pré-compilado universal (CPU + GPU Vulkan para NVIDIA, AMD e Intel, sem precisar de CMake)
pip install resources\wheels\llama_cpp_python-0.3.37-py3-none-win_amd64.whl

# 5. Iniciar a aplicação
python main.py
```

**Obs.:** Se desejar instalar o `llama-cpp-python` diretamente via `pip` em vez do wheel local, utilize `pip install -e ".[ai,dev]"` (requer ferramentas de compilação C++ caso não haja binário pré-compilado compatível no índice).

---

## Como usar e Dicas extras

Ao iniciar o programa, a interface gráfica abrirá automaticamente:
1. Abra um arquivo PDF/imagem ou selecione uma pasta para processamento em lote.
2. Escolha uma das 3 ferramentas no painel lateral (**OCR Inteligente Híbrido**, **Transcrição com IA** ou **AuditNER & LGPD**).
3. Ajuste as opções desejadas (idioma, correção de inclinação, diretrizes de transcrição, entidades LGPD) e inicie o processamento.

### Dicas extras
- **Primeira execução com VLM:** carregar o modelo GGUF na memória pode levar alguns segundos na primeira chamada; execuções seguintes na mesma sessão reutilizam a sessão carregada.
- **Interrupções e retomada:** em documentos extensos, os checkpoints gravados a cada 20 páginas permitem retomar o trabalho sem perder o progresso já processado.
- **Uso opcional de API externa (somente documentos não sigilosos):** em equipamentos sem memória suficiente para modelos locais, você pode ativar nas **Configurações Locais** provedores como **Google Gemini**, **OpenAI**, **Anthropic Claude**, **Ollama / vLLM** ou endpoints compatíveis com OpenAI.
  - As chaves de API são armazenadas no cofre de credenciais do Windows (Windows Credential Manager, com fallback local cifrado via DPAPI).
  - Antes de qualquer envio externo na sessão, o aplicativo exibe um aviso explícito solicitando consentimento.
  - Para ambientes com política estrita de isolamento de rede, mantenha ativa a opção **"Travar modo 100% Offline"** nas configurações (habilitada por padrão), que oculta e bloqueia qualquer comunicação externa.

---

## Estrutura do repositório

```text
AuditPDF/
├── main.py                     # Ponto de entrada da aplicação desktop
├── pyproject.toml              # Metadados, dependências e configuração do pytest
├── iniciar_auditpdf.bat        # Script de instalação e inicialização no Windows
├── .env.example                # Modelo opcional de variáveis de ambiente
├── LICENSE                     # Texto integral da GNU AGPL v3
├── THIRD_PARTY_NOTICES.md      # Avisos legais e licenças de componentes de terceiros
├── models/                     # Diretório para pesos GGUF locais (ver models/README.md)
├── resources/                  # Ícones SVG, fontes, identidade visual, tema QSS e wheel Windows
├── src/
│   ├── config/                 # Constantes, settings.json (Pydantic) e cofre de credenciais
│   ├── core/                   # Controlador de jobs, streaming em lotes, checkpoints e memória
│   ├── db/                     # Persistência local SQLite (modo WAL), regras e histórico
│   ├── engines/                # Motores de OCR híbrido, IA local/externa e AuditNER & LGPD
│   ├── ui/                     # Janela principal, painéis, visualizadores A4/Markdown e tema
│   └── utils/                  # Escrita atômica, formatação, hashing e utilitários
└── tests/                      # Testes automatizados unitários, de integração e interface
```

---

## Executando os testes

```powershell
# Suíte rápida (unitários, integração e UI, sem carregar modelos GGUF pesados)
python -m pytest -m "not slow" -q

# Testes de inferência real com modelo VLM presente na pasta models/
python -m pytest -m slow -q

# Bateria completa com saída detalhada
python -m pytest tests -v
```

---

## Solução de problemas comuns

| Situação | Causa provável | Como resolver |
|---|---|---|
| **Aviso de Tesseract não encontrado** | Binário ausente ou fora do `PATH` do Windows | Instale o Tesseract 5 via `winget` (com idioma `por`) ou aponte o `tesseract.exe` nas **Configurações Locais**. |
| **OCR mudou automaticamente para o Modo Rápido** | Menos de 5 GB de RAM livre ou ausência de arquivos `.gguf` em `models/` | Feche programas pesados para liberar memória ou confirme os pares `.gguf` + `-mmproj*.gguf` em `models/`. |
| **Erro de permissão ao exportar `.xlsx` ou `.pdf`** | O arquivo de saída já está aberto no Excel ou leitor de PDF | Feche o arquivo de destino para liberar o bloqueio de escrita do Windows e execute novamente. |
| **PDF protegido por senha** | Documento criptografado na origem | Ao abrir um arquivo individual, o sistema pedirá a senha; em lotes de pastas, o arquivo é sinalizado e pulado. |
| **Documento digitalizado inclinado** | Folha escaneada torta | Mantenha ativada a opção **Corrigir inclinação (Auto-Deskew)** no painel da ferramenta OCR. |

---

## Documentação técnica e licença

- **Especificação visual e tokens de tema:** [`DESIGN.md`](DESIGN.md)
- **Guia de engenharia para contribuidores e agentes:** [`AGENTS.md`](AGENTS.md)
- **Avisos legais e licenças de terceiros:** [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)
- **Guia de modelos GGUF locais:** [`models/README.md`](models/README.md)

### Licença do AuditPDF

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

O texto integral da licença está disponível em [`LICENSE`](LICENSE).

- **Uso Público Irrestrito:** O código-fonte do AuditPDF é software livre aberto ao público em geral. Seu uso **não** é restrito à CGM-Rio: qualquer pessoa física ou instituição que obtiver o software pode executar, estudar, compartilhar, modificar e redistribuir livremente, respeitando os termos da GNU AGPL v3+.
- **Aviso de Marcas e Símbolos Oficiais (GNU AGPL v3, Seção 7(e)):** Esta licença não concede permissão para uso dos brasões, emblemas, marcas comerciais ou logotipos institucionais da Prefeitura da Cidade do Rio de Janeiro ou da CGM-Rio (incluindo os ativos em `resources/branding/`) para endossar ou promover produtos derivados deste software.

---

**Pronto!**  
Com o inicializador automático você tem um ambiente de OCR e análise documental pronto para operar localmente com privacidade no Windows e Linux.

Encontrou algum bug? Tem sugestão ou melhoria?  
→ Por favor, abra uma [issue](https://github.com/ADG-AUDISIS/AuditPDF/issues) ou mande sua ideia!
