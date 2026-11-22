# AuditPDF

**Leitura inteligente, transcrição com IA local, extração de tabelas e proteção de dados sensíveis em documentos PDF.**

[![Licença: GNU AGPL v3+](https://img.shields.io/badge/Licen%C3%A7a-GNU%20AGPL%20v3%2B-blue.svg)](LICENSE)
[![Python: 3.12+](https://img.shields.io/badge/Python-3.12%2B-green.svg)](pyproject.toml)
[![Interface: PySide6 (Qt6)](https://img.shields.io/badge/Interface-PySide6%20(Qt6)-orange.svg)](src/ui/)
[![Plataforma: Windows 10/11](https://img.shields.io/badge/Plataforma-Windows%2010%20%7C%2011%20(64--bit)-lightgrey.svg)](#requisitos-do-sistema)

---

## Sobre o AuditPDF

O **AuditPDF** é uma ferramenta desktop de código aberto desenvolvida originalmente pela equipe técnica da **Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)** para facilitar a leitura, a conferência contábil e a revisão de processos administrativos e documentos digitalizados.

Embora tenha nascido para atender à rotina de auditoria pública, o projeto é software livre e está aberto a qualquer pessoa, órgão público, empresa, pesquisador ou estudante que deseje baixar, usar, estudar ou aprimorar a aplicação.

Por padrão, todo o processamento acontece diretamente no seu computador: documentos, planilhas e registros de uso ficam armazenados localmente, sem exigir conexão com a internet ou envio de arquivos para terceiros. Quando o usuário precisar de mais poder computacional para documentos não sigilosos, também é possível configurar conexões opcionais com provedores externos de IA.

---

## O que o AuditPDF faz

### As 4 ferramentas principais

1. **OCR Inteligente Híbrido (`ocr`)**  
   Transforma PDFs digitalizados e imagens (`PNG`, `JPG`, `JPEG`, `TIFF`, `BMP`, `WEBP`) em documentos pesquisáveis (com metadados de preservação PDF/A-2b) sem recomprimir ou perder a qualidade das páginas originais. Combina a agilidade do **Tesseract OCR 5** com modelos multimodais locais nos trechos mais difíceis — como assinaturas, carimbos e anotações manuscritas —, além de oferecer alinhamento automático de páginas inclinadas e remoção opcional de folhas em branco.

2. **Transcrição com IA (`local-ai`)**  
   Lê despachos manuscritos, recibos antigos e documentos complexos e gera uma transcrição limpa e estruturada em **Markdown (`.md`)**, visualizável dentro do próprio aplicativo. Conta com 8 diretrizes configuráveis de formatação (como preservar o alinhamento de tabelas, ignorar cabeçalhos repetitivos e padronizar valores monetários) e suporte a instruções personalizadas.

3. **Extrair Tabelas para Excel (`tables`)**  
   Identifica quadros financeiros e demonstrativos — tanto tabelas com grades visíveis (*Lattice*) quanto tabelas alinhadas apenas por espaçamento (*Stream*) —, preserva células mescladas e exporta planilhas `.xlsx` prontas para cálculo imediato no Excel. Valores em Reais (`R$`) e números negativos entre parênteses são convertidos em números reais com formatação contábil brasileira e opção de linha total com `=SOMA()`.

4. **AuditNER & LGPD (`auditner`)**  
   Localiza automaticamente dados sensíveis e informações relevantes no processo: CPFs e CNPJs (com validação matemática dos dígitos verificadores para reduzir falsos positivos), valores em Reais, datas (numéricas e por extenso), números de processo, e-mails, telefones e nomes. Permite destacar ocorrências na tela, exportar um inventário em Excel (com CPFs mascarados) ou gerar uma cópia do PDF com **tarjamento digital definitivo** sobre os dados escolhidos.

### Recursos práticos para o dia a dia

- **Processamento de pastas em lote:** selecione ou arraste uma pasta inteira (incluindo subpastas) para processar dezenas ou centenas de arquivos em sequência. Documentos protegidos por senha, vazios ou corrompidos são sinalizados e ignorados sem interromper a fila.
- **Retomada automática em documentos longos:** o progresso é salvo em disco a cada 20 páginas processadas. Se o programa fechar ou faltar energia durante uma tarefa extensa, basta abrir o mesmo arquivo para retomar de onde parou.
- **Uso equilibrado de memória:** arquivos volumosos são lidos em blocos de 50 páginas para manter os buffers de processamento abaixo de 2 GB de RAM. Se o computador não tiver memória livre suficiente para os modelos de visão locais, o aplicativo muda automaticamente para o modo rápido com Tesseract para concluir o trabalho sem travamentos.
- **Interface clara e adaptável:** organizada em painéis laterais e palco central de leitura A4, com grade de miniaturas, busca rápida de comandos e texto (`Ctrl+K` / `Ctrl+F`), histórico local de execuções e alternância entre **Tema Claro** e **Tema Escuro**.

---

## Requisitos do sistema

| Requisito | Modo Rápido (somente Tesseract) | Modo Híbrido / IA Local (VLM) |
|---|---|---|
| **Sistema Operacional** | Windows 10 (Build 1909+) ou Windows 11 (64-bit) | Windows 10 (Build 1909+) ou Windows 11 (64-bit) |
| **Processador** | Intel Core i5 / AMD Ryzen 5 ou equivalente (x86_64) | Intel Core i5 / AMD Ryzen 5+ com instruções AVX2 |
| **Memória RAM** | 4 GB de RAM física | Mínimo de **5 GB de RAM livre** ao carregar o modelo |
| **Espaço em Disco** | ~2 GB livres | ~6 GB livres (incluindo pesos GGUF em `models/`) |
| **Permissões** | Usuário padrão (não requer privilégios de Administrador) | Usuário padrão (não requer privilégios de Administrador) |
| **Dependências Externas** | Python 3.12+ e Tesseract OCR 5 (com idioma `por`) | Mesmas do Modo Rápido + `llama-cpp-python` |

---

## Instalação e inicialização

### 1. Inicialização rápida no Windows (Recomendado)

O repositório inclui o script [`iniciar_auditpdf.bat`](iniciar_auditpdf.bat), que verifica Python e Tesseract, cria o ambiente virtual `.venv`, instala os pacotes necessários (aproveitando o wheel pré-compilado em `resources/wheels/` quando disponível) e abre o aplicativo:

```cmd
:: Iniciar a aplicação (duplo clique no arquivo ou via terminal)
.\iniciar_auditpdf.bat

:: Verificar ambiente sem abrir a interface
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

### 2. Instalação manual via terminal

```powershell
# 1. Clonar o repositório
git clone https://github.com/CGM-Rio/AuditPDF.git
cd AuditPDF

# 2. Criar e ativar o ambiente virtual (Python 3.12+)
python -m venv .venv
.venv\Scripts\activate

# 3. Instalar dependências principais, suporte a IA local e ferramentas de desenvolvimento
pip install -e ".[ai,dev]"

# 4. Iniciar a aplicação
python main.py
```

> **Dica no Windows:** se a instalação do `llama-cpp-python` via `pip` tentar compilar do zero e falhar por ausência do CMake/Visual Studio Build Tools, utilize o pacote pré-compilado universal (**CPU + GPU Vulkan** para NVIDIA, AMD e Intel) incluso no repositório:
> ```powershell
> pip install resources\wheels\llama_cpp_python-0.3.37-py3-none-win_amd64.whl
> ```

### 3. Configurando o Tesseract OCR 5

O AuditPDF utiliza o **Tesseract OCR 5** com o pacote de idioma português (`por`). No Windows, você pode instalá-lo via `winget`:

```powershell
winget install UB-Mannheim.TesseractOCR
```

Caso o Tesseract esteja instalado em uma pasta personalizada, basta informá-la na tela de **Configurações Locais** do aplicativo ou definir a variável `TESSERACT_CMD` em um arquivo `.env` (use [`.env.example`](.env.example) como referência).

---

## Modelos de IA local e provedores opcionais

### Modelos locais na pasta `models/`

Os arquivos de pesos neurais (`.gguf`) não são versionados no Git por excederem os limites de tamanho do repositório. O AuditPDF possui detecção automática (`Auto-Discovery`) na pasta [`models/`](models/): basta copiar o modelo base e seu projetor multimodal correspondente para que apareçam na interface.

Modelos compatíveis recomendados (consulte [`models/README.md`](models/README.md)):

- **NuExtract3 (Padrão Recomendado)**
  ```text
  Link: https://huggingface.co/numind/NuExtract3-GGUF
  Baixe:
          NuExtract3-Q5_K_M.gguf
          mmproj-NuExtract3-BF16.gguf (salve em models/ como NuExtract3-Q5_K_M-mmproj-BF16.gguf)
  ```

- **Qwen3-VL-4B-Instruct (Alternativo)**
  ```text
  Link: https://huggingface.co/noctrex/Huihui-Qwen3-VL-4B-Instruct-abliterated-GGUF
  Baixe:
          Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M.gguf
          mmproj-F16.gguf (salve em models/ como Huihui-Qwen3-VL-4B-Instruct-abliterated-Q5_K_M-mmproj-F16.gguf)
  ```

Qualquer outro par válido `{Nome}.gguf` e `{Nome}-mmproj*.gguf` adicionado em `models/` também é reconhecido automaticamente.

Se não houver modelos na pasta `models/`, o AuditPDF continua funcionando normalmente no **Modo Rápido** usando apenas o Tesseract 5.

### Uso opcional de API externa

Em equipamentos sem memória disponível para executar modelos multimodais locais — e apenas quando os documentos não contiverem dados sigilosos ou pessoais restritos — é possível ativar na tela de **Configurações Locais** o uso de provedores externos:

- **Google Gemini**, **OpenAI**, **Anthropic Claude**, **Ollama / vLLM** em servidor próprio ou endpoints compatíveis com a API OpenAI.
- As chaves de API são armazenadas no cofre de credenciais do sistema operacional (Windows Credential Manager, com fallback local cifrado via DPAPI).
- Antes de qualquer envio externo na sessão, o aplicativo exibe um aviso explícito solicitando autorização.
- Para ambientes com restrição rígida de rede, a opção **"Travar modo 100% Offline"** nas configurações oculta e desabilita qualquer envio para serviços externos.

---

## Estrutura do repositório

```text
AuditPDF/
├── main.py                     # Ponto de entrada da aplicação desktop
├── pyproject.toml              # Metadados, dependências e configuração do pytest
├── iniciar_auditpdf.bat        # Script de instalação e inicialização no Windows
├── .env.example                # Modelo opcional de variáveis de ambiente
├── models/                     # Diretório para pesos GGUF locais (ver models/README.md)
├── resources/                  # Ícones SVG, fontes, identidade visual, tema QSS e wheel Windows
├── src/
│   ├── config/                 # Constantes, settings.json (Pydantic) e cofre de credenciais
│   ├── core/                   # Controlador de jobs, streaming em lotes, checkpoints e memória
│   ├── db/                     # Persistência local SQLite (modo WAL), regras e histórico
│   ├── engines/                # Motores de OCR híbrido, IA local/externa, tabelas, Excel e NER
│   ├── ui/                     # Janela principal, painéis, visualizadores A4/Markdown e tema
│   └── utils/                  # Escrita atômica, formatação, hashing e utilitários
└── tests/                      # Testes automatizados unitários, de integração e interface
```

---

## Executando os testes

```powershell
# Suíte rápida (unitários, integração e UI, sem carregar modelos GGUF pesados)
python -m pytest -m "not slow" -q

# Testes de inferência real com modelo VLM na pasta models/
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
- **Avisos e licenças de bibliotecas, fontes e modelos:** [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)

O **AuditPDF** é software livre distribuído sob os termos da licença **GNU Affero General Public License v3.0 ou posterior (`AGPL-3.0-or-later`)**, disponível na íntegra no arquivo [`LICENSE`](LICENSE). Qualquer pessoa ou instituição pode baixar, usar, modificar e redistribuir o código respeitando os termos dessa licença.
