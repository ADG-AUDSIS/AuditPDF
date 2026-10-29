# AuditPDF — OCR Inteligente com IA Local e Análise Documental
### Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)
#### Auditoria-Geral (ADG) / Subcontroladoria de Auditoria e Conformidade (SUBAC) — Plano de Ação 2026

---

## 1. Visão Geral

O **AuditPDF** é um aplicativo desktop corporativo *standalone*, unificado e **100% offline**, desenvolvido especificamente para os auditores e técnicos da CGM-Rio. A solução consolida um pipeline de **OCR Inteligente com IA Local (Pipeline Híbrido Tesseract 5 + Qwen3-VL 4B)** integrado a ferramentas especializadas de **Análise Documental Contábil e LGPD**, eliminando vulnerabilidades de vazamento de dados na nuvem e assegurando integridade matemática e rastreabilidade documental em autos administrativos do SEI-Rio.

### Destaques e Diferenciais
- **100% On-Premise e Offline (RNF01):** Zero telemetria, zero sockets de rede e zero APIs externas. Totalmente conforme a LGPD (Lei nº 13.709/2018).
- **OCR Híbrido Tesseract 5 + Qwen3-VL 4B:** Roteamento inteligente de regiões complexas (manuscritos, carimbos, texto degradado) para o modelo de visão com guardas anti-alucinação, preservando o documento original via injeção de camada invisível (`GlyphLessFont`, `render_mode=3`) em conformidade PDF/A.
- **Teto de Memória RAM (< 2,0 GB no Pipeline) (RNF03):** Processamento streaming de autos volumosos (100 a 5.000 páginas) fracionados em lotes rígidos de **50 páginas** (`ChunkStreamer`), com medição por `MemoryGovernor` e acionamento ativo de `gc.collect()`.
- **Calculabilidade Contábil Imediata (RF02):** Tabelas extraídas para o Microsoft Excel (`.xlsx`) com tipagem numérica nativa `float` IEEE-754 e formatação monetária oficial (`R$ #,##0.00`), tornando colunas instantaneamente operáveis via `=SOMA()`.
- **AuditNER & Validação Módulo 11 (RF08):** Localização automática com destaque visual de CPFs e CNPJs validados matematicamente pelo algoritmo do Módulo 11 da Receita Federal, datas e valores em Reais, com suporte a tarjamento digital definitivo (*redaction*).
- **Transcrição com IA e Regras Institucionais CGM-Rio (RF09):** Transcrição semântica estruturada com o modelo multimodal Qwen3-VL 4B carregado dinamicamente sob demanda (`VLMSession`).
- **Design System CGM-Rio:** Interface moderna em 4 colunas desacopladas com padrão *Drawer* (*slide-out/slide-in*) e **4 ferramentas oficiais especializadas** organizadas em 3 grupos (`OCR com IA`, `Análise com IA` e `Análise Documental`).
- **Trilha de Auditoria Imutável (RNF06):** Registro sequencial em SQLite WAL (`auditpdf_workspace.db`) com hash criptográfico SHA-256 e tempo de execução.

---

## 2. Requisitos de Sistema e Configuração de Modelos

### 2.1 Requisitos de Hardware
- **Sistema Operacional:** Windows 10 (Build 1909+) ou Windows 11 (64-bit).
- **Processador:** Intel Core i5 / AMD Ryzen 5 ou superior (x86_64 com SSE4.2 / AVX2).
- **Memória RAM:**
  - Modo Rápido (somente Tesseract): mínimo de 4 GB física.
  - Modo Híbrido Inteligente / IA Local (Qwen3-VL): requer **≥ 5 GB de RAM livre no sistema** antes de inicializar o modelo VLM via `mmap`. Caso não haja RAM livre suficiente, o sistema realiza degradação graciosa automática para o modo Rápido.
- **Aceleração por Hardware:** Detecção e suporte automático a GPU NVIDIA via CUDA quando disponível para offload de camadas do VLM.
- **Armazenamento:** 6 GB livres em disco (incluindo modelos GGUF).
- **Privilégios:** **Usuário Padrão** (Não requer privilégios de Administrador / sem tela UAC).

### 2.2 Modelos VLM Locais (`models/`)
Os pesos dos modelos neurais devem residir no diretório `models/`:
- `models/4B.gguf`: Modelo de linguagem e visão quantizado Qwen3-VL 4B Instruct (`Q5_K_M`, ~2,9 GB).
- `models/4B-mmproj.gguf`: Projetor multimodal de visão (`mmproj-F16`, ~836 MB).

---

## 3. Instalação e Execução em Ambiente de Desenvolvimento

### 3.0 Pré-requisitos na Nova Máquina
1. **Python 3.12+** e **Git**.
2. **Tesseract OCR 5 (Windows):** instalar via instalador oficial (ex: UB-Mannheim Tesseract) selecionando o pacote de idioma **Portuguese (`por`)**, ou via comando:
   ```bash
   winget install UB-Mannheim.TesseractOCR
   ```
3. **Modelos de IA Local (Opcional para Modo Híbrido / VLM):** copiar `4B.gguf` e `4B-mmproj.gguf` para a pasta `models/` (consulte [`models/README.md`](models/README.md)). Sem estes arquivos, a aplicação funciona perfeitamente no Modo Rápido (Tesseract OCR).

### 3.1 Instalação e Inicialização Rápida (1 Clique via `.bat`) — Recomendado
Para configurar o ambiente e executar o AuditPDF de forma automatizada no Windows:

- **Iniciar aplicação:** dê um duplo clique no script `iniciar_auditpdf.bat` (ou execute `.\iniciar_auditpdf.bat` no terminal). O script verificará o Python e o Tesseract OCR, criará o ambiente virtual `.venv`, instalará todas as dependências necessárias e iniciará a aplicação.
- **Executar testes na nova máquina:** execute `.\iniciar_auditpdf.bat --test` para rodar a suíte de testes automatizados.
- **Forçar reinstalação:** execute `.\iniciar_auditpdf.bat --reinstall` para atualizar e reinstalar os pacotes Python.

### 3.2 Configuração Manual do Ambiente (Alternativa)
```bash
git clone https://github.com/CGM-Rio/AuditPDF.git
cd AuditPDF

# Criar ambiente virtual Python 3.12+
python -m venv .venv
.venv\Scripts\activate

# Instalação padrão (Modo Rápido / Tesseract):
pip install -e .

# OU instalação completa (com suporte a VLM local via llama-cpp-python e testes com pytest):
pip install -e ".[ai,dev]"
```

### 3.3 Executar a Aplicação Manualmente
```bash
python main.py
```

### 3.4 Rodar a Suíte de Testes Automatizados Manualmente
```bash
# Executa a suíte rápida de testes unitários e de integração (sem inferência real de VLM):
python -m pytest -q -m "not slow"

# Executa o teste de aceitação com inferência real do modelo VLM local:
python -m pytest -q -m slow

# Executa todos os testes da aplicação:
python -m pytest tests -v
```

---

## 4. Estrutura do Projeto

```
AuditPDF/
├── main.py                           # Ponto de entrada: bootstrap Qt6 e crash handler
├── pyproject.toml                    # Configuração de build e dependências
├── AGENT.md                          # Guia mestre de implementação autônoma
├── resources/                        # Folha de estilos QSS, ícones e fontes
│   ├── branding/                     # Brasão e logotipo oficial da CGM-Rio
│   ├── fonts/                        # Fontes embutidas (GlyphLessFont.ttf)
│   ├── icons/                        # Ícones SVG do Design System
│   └── styles/                       # Estilos QSS (theme.qss com paleta CGM-Rio)
├── models/                           # Pesos do modelo VLM local
│   ├── 4B.gguf                       # Qwen3-VL 4B Instruct quantizado Q5_K_M
│   └── 4B-mmproj.gguf                # Projetor multimodal mmproj-F16
├── src/
│   ├── config/                       # Constantes de hardware e settings
│   ├── core/                         # Streaming (50 pgs), memória RAM e JobController
│   ├── db/                           # SQLite WAL, schema, seed e trilha imutável
│   ├── engines/                      # Motores nativos C/C++ e lógicas de negócio
│   │   ├── ocr/                      # Pipeline de OCR Híbrido (layout, router, aligner, guards, text_layer)
│   │   ├── ocr_engine.py             # Fachada de OCR e orquestração PDF/A
│   │   ├── local_ai_engine.py        # llama-cpp: VLMSession e transcrição multimodal
│   │   ├── table_extractor.py        # OpenCV: detecção morfológica Lattice e Stream
│   │   ├── excel_exporter.py         # openpyxl: formatação BRL e float IEEE-754 (=SOMA)
│   │   ├── audit_ner.py              # Regex + Validador Módulo 11 (CPF/CNPJ)
│   │   └── pdf_structural.py         # PyMuPDF: inspeção e renderização de miniaturas
│   ├── ui/                           # Interface PySide6 (NavRail, Library, Stage, Drawers)
│   │   ├── components/               # NavRail, LibrarySidebar, StageViewport, A4Viewer, PageGrid
│   │   └── drawers/                  # DrawerManager, DrawerCatalogue, DrawerDetails, ToolOptions
│   └── utils/                        # Formatadores, hasher SHA-256 e auxiliares de imagem
└── tests/                            # Bateria de testes automatizados (unitários, integração e VLM)
```

---

## 5. Licença e Direitos Autorais

- **AuditPDF:** Distribuído sob a licença institucional **GNU AGPL v3+** para uso exclusivo no âmbito da **Prefeitura da Cidade do Rio de Janeiro** e órgãos de controle público. Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).
- **Fonte GlyphLessFont (`resources/fonts/GlyphLessFont.ttf`):** Derivada da fonte `pdf.ttf` do projeto Tesseract OCR, distribuída sob os termos da **Apache License 2.0**.
