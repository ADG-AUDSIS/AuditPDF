# AuditPDF — OCR Inteligente com IA Local e Análise Documental
### Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)
#### Auditoria-Geral (ADG) / Subcontroladoria de Auditoria e Conformidade (SUBAC)

[![Licença: AGPL v3](https://img.shields.io/badge/Licen%C3%A7a-GNU%20AGPL%20v3%2B-blue.svg)](LICENSE)
[![Python: 3.12+](https://img.shields.io/badge/Python-3.12%2B-green.svg)](pyproject.toml)
[![Framework: PySide6](https://img.shields.io/badge/GUI-PySide6%20%28Qt6%29-orange.svg)](src/ui/)
[![Modo: 100% Offline](https://img.shields.io/badge/Seguran%C3%A7a-100%25%20Offline%20%28LGPD%29-darkgreen.svg)](#100-offline-e-soberania-de-dados)

---

## 1. Visão Geral

O **AuditPDF** é uma solução desktop corporativa *standalone*, unificada e **100% offline**, desenvolvida para os auditores e técnicos da CGM-Rio. A plataforma consolida um pipeline de **OCR Inteligente Híbrido (Tesseract 5 + VLM Local NuExtract3 / Qwen3-VL)** integrado a ferramentas especializadas de **Análise Documental Contábil e Conformidade com a LGPD**, assegurando calculabilidade matemática imediata e rastreabilidade total em autos do SEI-Rio.

### Principais Destaques e Diferenciais
- **100% On-Premise e Soberania de Dados (RNF01):** Zero telemetria, zero comunicação externa por padrão e total isolamento de rede, em estrita conformidade com a Lei Geral de Proteção de Dados (Lei nº 13.709/2018).
- **Interface Bento Grid com Dark Mode:** Layout modular e responsivo organizado em Top Bar, Left Sidebar, Center Workspace e Right Inspector, com suporte a Tema Claro institucional e Tema Escuro (*Dark Mode*).
- **As 4 Ferramentas Oficiais:**
  1. `ocr` — **OCR Inteligente Híbrido:** Roteamento de trechos degradados e manuscritos para o modelo de visão com injeção de camada invisível `GlyphLessFont` (`render_mode=3`) em conformidade com PDF/A (ISO 19005) sem perda de qualidade visual.
  2. `local-ai` — **Transcrição com IA:** Transcrição semântica estruturada em Markdown via NuExtract3 com *Thinking Mode* e as 8 regras institucionais da CGM-Rio.
  3. `tables` — **Extrair Tabelas:** Detecção morfológica Lattice e Stream com valores contábeis tratados como tipo `float` nativo IEEE-754 no Excel (`.xlsx`) e fórmula `=SOMA()` calculável de imediato.
  4. `auditner` — **AuditNER & LGPD:** Validação matemática de CPFs e CNPJs pelo algoritmo do Módulo 11 da Receita Federal, localização de valores/datas e tarjamento digital definitivo (*redaction*).
- **Processamento em Lote de Pastas (Batch Processing):** Varredura inteligente de pastas com destinos customizáveis e resiliência total contra arquivos protegidos por senha, corrompidos ou vazios.
- **Teto Rigoroso de Memória RAM (< 2,0 GB):** Streaming em lotes de 50 páginas gerenciado por `ChunkStreamer` e monitoramento em tempo real via `MemoryGovernor` com acionamento ativo de `gc.collect()`.
- **Retomada Automática de Falhas:** Salvamento atômico de checkpoints a cada 20 páginas em disco para continuidade de auditorias longas sem retrabalho.
- **Auto-Discovery de Modelos Neurais:** Detecção automática de qualquer modelo em formato GGUF colocado na pasta `models/`.
- **Trilha de Auditoria Imutável (RNF06):** Registro sequencial em SQLite WAL com hash criptográfico SHA-256 e tempo de execução por tarefa.

---

## 2. Requisitos de Sistema

- **Sistema Operacional:** Windows 10 (Build 1909+) ou Windows 11 (64-bit).
- **Processador:** Intel Core i5 / AMD Ryzen 5 ou superior (arquitetura x86_64 com SSE4.2 / AVX2).
- **Memória RAM:**
  - *Modo Rápido (Tesseract puro):* mínimo de 4 GB física.
  - *Modo Híbrido / VLM Local:* requer **≥ 5 GB de RAM livre no sistema** antes de carregar o modelo neural via `mmap`. Caso não haja memória livre suficiente, o sistema realiza degradação graciosa automática para o Modo Rápido sem travar.
- **Armazenamento:** 6 GB livres em disco (incluindo os modelos binários GGUF).
- **Privilégios:** Nível de **Usuário Padrão** (não necessita de permissões de Administrador / sem tela UAC).

---

## 3. Instalação e Inicialização

### 3.1 Instalação Automatizada em 1 Clique (Recomendado no Windows)
O AuditPDF inclui um script de bootstrap automatizado que verifica o ambiente, cria o `.venv`, instala dependências e inicia a aplicação:

- **Iniciar aplicação:** Duplo clique no script `iniciar_auditpdf.bat` (ou execute `.\iniciar_auditpdf.bat` no terminal).
- **Executar bateria de testes:** `.\iniciar_auditpdf.bat --test`
- **Reinstalar dependências:** `.\iniciar_auditpdf.bat --reinstall`

### 3.2 Instalação Manual via Terminal
```bash
# 1. Clonar o repositório
git clone https://github.com/CGM-Rio/AuditPDF.git
cd AuditPDF

# 2. Criar e ativar o ambiente virtual (Python 3.12+)
python -m venv .venv
.venv\Scripts\activate

# 3. Instalação completa com suporte a IA local e ferramentas de desenvolvimento
pip install -e ".[ai,dev]"

# 4. Executar a aplicação
python main.py
```

### 3.3 Configuração do Tesseract OCR 5
O AuditPDF requer o binário do Tesseract OCR 5 com o pacote de idioma português (`por`).
Instale rapidamente via Windows Package Manager:
```bash
winget install UB-Mannheim.TesseractOCR
```
O caminho do executável pode ser customizado via variável `TESSERACT_CMD` no arquivo `.env` ou diretamente na Central de Configurações da interface.

---

## 4. Modelos Neurais Locais (`models/`)

Os pesos binários quantizados devem residir no diretório `models/`:
- **NuExtract3 (Padrão Oficial Recomendado):**
  - `models/NuExtract3-Q5_K_M.gguf` (~2,4 GB)
  - `models/NuExtract3-Q5_K_M-mmproj-BF16.gguf` (~600 MB)
- **Qwen3-VL 4B Instruct (Alternativo):**
  - `models/4B.gguf` (~2,9 GB)
  - `models/4B-mmproj.gguf` (~836 MB)

> O AuditPDF conta com **Auto-Discovery**: qualquer arquivo `.gguf` acompanhado de seu projetor multimodal (`-mmproj*.gguf`) colocado na pasta `models/` é detectado e disponibilizado automaticamente na interface.

---

## 5. Bateria de Testes Automatizados

Para executar os testes automatizados da aplicação:

```bash
# Executa a suíte rápida de testes unitários e de interface gráfica (sem carregar VLM pesado):
python -m pytest -q -m "not slow"

# Executa o teste de aceitação com inferência real do modelo neural local:
python -m pytest -q -m slow

# Executa todos os testes da aplicação:
python -m pytest tests -v
```

---

## 6. Solução de Problemas Comuns (Troubleshooting)

| Sintoma | Causa Provável | Solução |
|---|---|---|
| **"Tesseract OCR não encontrado"** | Binário ausente ou caminho não indexado | Instale o Tesseract via winget ou aponte o caminho correto na Central de Configurações (`tesseract.exe`). |
| **Fallback para Modo Rápido** | Menos de 5 GB de RAM livre no sistema | O sistema protege a estação contra estouro de memória; feche programas pesados ou prossiga no Modo Rápido (Tesseract puro). |
| **Erro ao salvar planilha Excel** | Arquivo `.xlsx` já aberto no Microsoft Excel | Feche a planilha no Excel para liberar a trava de escrita do Windows e execute a ferramenta novamente. |
| **PDF protegido por senha** | Arquivo criptografado pelo órgão emissor | O sistema solicitará a senha de abertura interativamente; em lotes, o arquivo é sinalizado e pulado com segurança. |
| **Documento digitalizado torto** | Escaneamento desalinhado | Mantenha a opção de pré-processamento **Auto-Deskew** ativada para alinhamento automático via transformada de Hough. |

---

## 7. Licença e Termos de Uso

O **AuditPDF** é software livre distribuído sob os termos da licença **GNU Affero General Public License v3.0 ou posterior (GNU AGPL v3+)**, conforme publicado pela Free Software Foundation. Consulte o arquivo [`LICENSE`](LICENSE) para o texto completo.

Avisos sobre componentes e bibliotecas de terceiros estão detalhados em [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
