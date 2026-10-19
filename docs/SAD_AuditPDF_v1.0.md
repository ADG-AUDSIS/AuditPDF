# Documento de Arquitetura de Software (SAD)
## AuditPDF — Solução Unificada de Manipulação de PDF, OCR Pesquisável, Extração Tabular e Inteligência Artificial Local
### Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)
#### Auditoria-Geral (ADG) / Subcontroladoria de Auditoria e Conformidade (SUBAC) — Plano de Ação 2026

---

## Controle do Documento
- **Versão:** 1.0
- **Autores:** Assessoria de Dados e Gestão da Informação (ADG), Auditoria de Sistemas (AUDSIS)
- **Data:** 09/10/2026
- **Aprovação:** Auditor-Geral (ADG) / Subcontrolador de Auditoria e Conformidade (SUBAC)
- **Histórico de Alterações:**

| Versão | Data | Autor | Descrição |
| :---: | :---: | :--- | :--- |
| 0.1 | 28/09/2026 | Grupo de Trabalho PDF/OCR | Levantamento preliminar de requisitos e diagnóstico dos sistemas legados (*Fiel Conversor* e *OCR-IA*). |
| 0.5 | 05/10/2026 | Equipe de Arquitetura ADG | Estudo de aderência da plataforma *Stirling-PDF* e análise de viabilidade de teto de hardware corporativo. |
| 1.0 | 09/10/2026 | Equipe Técnica ADG / AUDSIS | Versão inicial homologada do SAD. Definição da arquitetura nativa em Python (PySide6 / Qt6) baseada no Design System do Stirling-PDF, motor PyMuPDF/Tesseract 5, extração tabular contábil (OpenCV/openpyxl), IA sob demanda via `llama-cpp` (Qwen2.5-VL), persistência em SQLite WAL local e empacotamento standalone portátil sem privilégios administrativos. |

> [!NOTE]
> Este documento constitui a entrega oficial da **Etapa 4 (Definição de Arquitetura de Software e Seleção Tecnológica)** do Plano de Ação Institucional da CGM-Rio, estabelecendo a linha de base para o desenvolvimento do MVP (Etapa 6).

---

## Sumário

1. [Sumário Executivo](#1-sumário-executivo)
2. [Visão Geral da Arquitetura da Solução](#2-visão-geral-da-arquitetura-da-solução)
3. [Caso de Negócio](#3-caso-de-negócio)
4. [Resumo de Requisitos](#4-resumo-de-requisitos)
5. [Design de Alto Nível da Solução](#5-design-de-alto-nível-da-solução)
6. [Arquitetura Detalhada da Solução](#6-arquitetura-detalhada-da-solução)
7. [Arquitetura de Integração](#7-arquitetura-de-integração)
8. [Arquitetura de Dados](#8-arquitetura-de-dados)
9. [Arquitetura de Segurança](#9-arquitetura-de-segurança)
10. [Requisitos de Infraestrutura](#10-requisitos-de-infraestrutura)
11. [Requisitos Não Funcionais](#11-requisitos-não-funcionais)
12. [Estratégia de Transição e Implementação](#12-estratégia-de-transição-e-implementação)
13. [Riscos e Mitigações](#13-riscos-e-mitigações)
14. [Apêndices](#14-apêndices)
15. [Glossário](#15-glossário)

---

## 1. Sumário Executivo

### 1.1 Propósito

O **AuditPDF** é um aplicativo desktop corporativo *standalone*, unificado e **100% offline**, concebido para os auditores e técnicos da **Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)**. Seu propósito é centralizar e otimizar as rotinas de manipulação estrutural de documentos em formato PDF, reconhecimento óptico de caracteres (OCR) com geração de camada de texto pesquisável em conformidade com o padrão **PDF/A**, extração morfológica de grades e tabelas contábeis para planilhas editáveis no **Microsoft Excel (`.xlsx`)**, localização automatizada de entidades de auditoria (**AuditNER**) e transcrição semântica multimodal assistida por **Inteligência Artificial Local**.

### 1.2 Escopo

A solução unifica e substitui integralmente duas ferramentas legadas desenvolvidas internamente na instituição:
- **Fiel Conversor (v1.0.2):** Focado em manipulação estrutural e OCR determinístico (Tesseract 5), porém desprovido de conversão tabular para planilhas contábeis e vulnerável a falhas de subprocessos na geração de PDFs pesquisáveis.
- **OCR-IA (v1.13):** Focado em transcrição semântica multimodal com modelos de visão, porém com pegada de disco impraticável (13 GB), consumo de memória RAM proibitivo (> 6,0 GB) e incapacidade de gerar PDFs pesquisáveis (limitado a Markdown e texto puro).

O escopo do AuditPDF abrange:
- **Hub de Ferramentas Baseado em Cartões:** Interface moderna, responsiva e intuitiva inspirada no Design System do projeto *Stirling-PDF*, padronizada com a identidade visual da CGM-Rio.
- **Organizador Visual de Páginas:** Grid assíncrono para reordenação via *drag-and-drop*, rotação pontual ou em lote, fusão (*merge*), divisão (*split*) e exclusão de folhas de processos volumosos.
- **OCR Determinístico de Alto Rendimento (Tier 1):** Geração de PDFs pesquisáveis com camada oculta indexável preservando a imagem original, acompanhado de auto-deskew (correção de inclinação) e remoção de páginas em branco.
- **Extrator Tabular Contábil:** Identificação de grades regulares e células mescladas (*Lattice/Bordered*) com tipagem numérica nativa IEEE-754 e formatação monetária brasileira (`R$`), tornando as colunas instantaneamente calculáveis via fórmulas no Excel (`=SOMA()`).
- **Localizador de Entidades (AuditNER):** Mapeamento de CPFs e CNPJs validados matematicamente por algoritmo do Módulo 11 da Receita Federal, datas processuais e valores monetários com realce visual na página.
- **Motor de IA Especialista Sob Demanda (Tier 2):** Módulo de Visão-Linguagem local integrado via `llama-cpp` para decifração de manuscritos, notas fiscais degradadas e layouts complexos, operando com descarregamento dinâmico de memória para assegurar o teto de hardware institucional.
- **Operação 100% On-Premise e Offline:** Ausência completa de dependências de nuvem, telemetria externa ou tráfego de rede, garantindo conformidade rigorosa com a **LGPD (Lei nº 13.709/2018)** e o sigilo de investigações e auditorias em curso.

### 1.3 Objetivos Estratégicos

| # | Objetivo Estratégico | Indicador de Sucesso |
|---|----------------------|---------------------|
| 1 | **Eliminar o risco de vazamento de dados em serviços de nuvem** | 0% de uso de plataformas web de terceiros (ex.: iLovePDF) para tratamento de autos sigilosos da CGM-Rio |
| 2 | **Assegurar compatibilidade com o parque de estações da Prefeitura** | Consumo de memória RAM estritamente inferior a **2,0 GB** em qualquer operação e pacote portátil < 2,0 GB |
| 3 | **Garantir calculabilidade imediata de dados financeiros** | 100% das tabelas exportadas para `.xlsx` compatíveis com a fórmula `=SOMA()` do Excel sem intervenção manual |
| 4 | **Viabilizar processamento de autos volumosos** | Suporte estável e ininterrupto a processos de **100 a 5.000 páginas** via arquitetura de streaming em lotes |
| 5 | **Disponibilizar distribuição autônoma sem dependência de TI** | Binário único *standalone* executável no diretório do usuário sem exigir permissões de Administrador (`UAC`) |
| 6 | **Prover indexabilidade plena para autos processuais** | Documentos processados no padrão ISO 19005 (PDF/A) perfeitamente pesquisáveis no SEI-Rio e leitores de PDF |

### 1.4 Stack Tecnológica

| Camada / Função | Tecnologia Adotada | Versão / Lib | Justificativa Arquitetural |
|---|---|---|---|
| **Linguagem Principal** | Python | 3.12 / 3.13 | Linguagem padrão da equipe de dados da ADG; rica integração com bibliotecas de baixo nível em C/C++ e ferramentas de IA. |
| **Interface Gráfica (UI/UX)** | PySide6 (Qt 6) | 6.7+ | Framework de UI corporativo de alto desempenho com aceleração de renderização, suporte a estilos QSS modernos, sistema nativo de eventos/sinais e baixo consumo de memória. |
| **Design System** | Stirling-PDF Inspired QSS | Custom QSS | Replicabilidade da ergonomia e layout baseado em cartões modulares do Stirling-PDF, com paleta oficial da Prefeitura do Rio de Janeiro. |
| **Motor Estrutural de PDF** | PyMuPDF (MuPDF C-API) | 1.24+ | Biblioteca C ultrarrápida para manipulação estrutural sem recompressão (merge, split, rotate) e renderização assíncrona de miniaturas em 72 DPI. |
| **Motor de OCR (Tier 1)** | Tesseract 5 (C-Bindings) | 5.3+ | Padrão da indústria para OCR determinístico; geração direta de camada de texto invisível em conformidade com PDF/A sem chamadas a processos CLI instáveis. |
| **Visão Computacional & Deskew** | OpenCV (Headless) | 4.10+ | Detecção de ângulo de rotação via transformada de Hough e segmentação morfológica de grades horizontais e verticais de tabelas. |
| **Geração de Planilhas** | openpyxl | 3.1+ | Criação de arquivos `.xlsx` nativos com suporte estrito a tipos numéricos float IEEE-754, mesclagem de células (`merge_cells`) e estilos contábeis. |
| **Motor de IA Local (Tier 2)** | llama-cpp (llama-cpp-python) | 0.2+ | Bindings nativos em C/C++ para inferência quantizada de alta performance em CPU (AVX2/AVX-512) ou GPU discreta com alocação e desalocação dinâmica de RAM. |
| **Modelo Multimodal (VLM)** | Qwen2.5-VL / Qwen3-VL GGUF | 2B / 3B (Q4_K_M) | Modelo compacto de visão de alta resolução e precisão de layout em português, consumindo ~1,4 GB de disco e cabendo folgadamente no teto de RAM. |
| **Persistência Relacional Local** | SQLite 3 (WAL Mode) | Embutido | Banco relacional leve armazenado no perfil do usuário (`auditpdf_workspace.db`) para controle de sessões, histórico de auditoria e catálogo de prompts. |
| **Modelagem e Validação** | Pydantic / Dataclasses | 2.7+ | Estruturas de dados tipadas em memória para representação de páginas, lotes, grades, células e checkpoints com validação estrita. |
| **Distribuição / Packaging** | PyInstaller | 6.5+ | Compilação em pacote portátil único (*standalone / onedir*), contendo runtimes C++, binários e dicionários sem requisição de privilégios de Administrador. |

---

## 2. Visão Geral da Arquitetura da Solução

### 2.1 Diagrama de Contexto (C4 — Nível 1)

O diagrama a seguir contextualiza o AuditPDF na estação de trabalho do auditor e demonstra seu total desacoplamento e isolamento da rede pública:

```mermaid
flowchart TD
    subgraph AuditorStation["Estação de Trabalho do Auditor (Windows 10 / 11)"]
        direction TB
        Auditor["👤 Auditor / Servidor CGM-Rio<br/>(Sem privilégios de Admin)"]
        
        subgraph LocalFileSystem["Armazenamento em Disco Local"]
            InputDocs["📄 Documentos de Entrada<br/>(PDFs escaneados, autos SEI-Rio, notas fiscais)"]
            OutputDocs["📊 Documentos de Saída<br/>(PDF/A pesquisável, planilhas .xlsx, relatórios)"]
            LocalDB[("💾 SQLite WAL<br/>auditpdf_workspace.db<br/>(Histórico & Prompts)")]
            CheckpointFile["📁 Checkpoint JSON<br/>.audit_job/checkpoint.json"]
        end

        subgraph AuditPDFApp["Sistema AuditPDF (Processo Standalone Local)"]
            UI["🖥️ Camada de Interface (PySide6 / Qt6)<br/>Hub de Cartões & Grid de Páginas"]
            Core["⚙️ Motor de Processamento Multithread<br/>Streaming de Lotes & Gerenciador de Tarefas"]
            Engines["⚡ Motores Nativos Integrados<br/>MuPDF | Tesseract 5 | OpenCV | openpyxl"]
            LLMEngine["🧠 Motor de IA Especialista Sob Demanda<br/>llama-cpp (Qwen2.5-VL GGUF)"]
        end
    end

    subgraph ExternalWorld["Rede Externa / Internet (Totalmente Bloqueada)"]
        CloudOCR["🚫 Serviços de Nuvem (iLovePDF, etc.)<br/>(Tráfego Zero / Proibido por LGPD)"]
    end

    Auditor -->|"1. Interage e comanda ações"| UI
    InputDocs -->|"2. Carregamento de arquivos"| Core
    UI <-->|"Sinais e Slots Qt"| Core
    Core -->|"Orquestra chamadas C/C++"| Engines
    Core -->|"Ativa sob demanda"| LLMEngine
    Engines -->|"Persiste estado incremental"| CheckpointFile
    Core -->|"Registra logs imutáveis"| LocalDB
    Core -->|"3. Exporta resultados"| OutputDocs
    OutputDocs -.->|"Consulta no SEI / Excel"| Auditor
```

### 2.2 Topologia de Comunicação e Execução

O AuditPDF é estruturado sob o padrão arquitetural **Desktop Modular em Camadas Orientado a Eventos (*Event-Driven Multithread Architecture*)**:

1. **Camada de Apresentação (GUI Layer):** Executa na thread principal de interface (*Main Event Loop* do Qt). Responsável pelo rendering da interface, captura de ações do usuário, atualização de barras de progresso reativas e visualização instantânea de miniaturas.
2. **Camada de Coordenação e Tarefas (Worker / Job Manager):** Opera em segundo plano através de instâncias de `QRunnable` distribuídas em um pool de threads gerenciado (`QThreadPool`). Nenhuma operação de I/O em disco, decodificação de imagem ou inferência computacional ocorre na thread de interface, prevenindo qualquer travamento perceptível.
3. **Módulos de Execução Nativa (Engines C-API):** As operações de alta volumetria (descompressão de streams PDF, binarização de imagens e OCR) invocam diretamente as bibliotecas dinâmicas C/C++ compiladas (`libmupdf.dll`, `libtesseract.dll`, `libopencv.dll`), usufruindo de aceleração por instruções vetoriais da CPU e operando com custo computacional mínimo do interpretador Python.
4. **Motor de IA Local (llama-cpp Subsystem):** Carregado em memória exclusivamente quando o usuário aciona uma ação que demande análise multimodal (Tier 2). O modelo GGUF é mapeado via memória compartilhada (*mmap*) e a memória é forçadamente liberada ao encerramento do lote para preservar o teto operacional de hardware.

### 2.3 Princípios Arquiteturais

| Princípio | Implementação no AuditPDF |
|---|---|
| **Operação 100% Offline (Soberania de Dados)** | A aplicação é desenvolvida sem qualquer cliente HTTP, telemetria ou socket de rede. Arquivos confidenciais de auditoria nunca deixam a estação de trabalho. |
| **Respeito Estrito ao Teto de Hardware** | Consumo teto de **2,0 GB de RAM** assegurado por paginação de documentos em lotes (*streaming chunks* de 50 páginas) e coleta ativa de lixo (`gc.collect()`). |
| **Ergonomia e Simplicidade em 1-Clique** | Design System em cartões temáticos autoexplicativos que dispensam parametrizações técnicas complexas para as tarefas rotineiras de auditoria. |
| **Preservação e Não Degradação Documental** | Rotações, extrações e recombinações de páginas são executadas no nível estrutural da árvore de objetos do PDF, sem recompressão com perda das imagens originais. |
| **Calculabilidade Contábil Imediata** | Exportação de tabelas com tratamento algorítmico rigoroso de moedas e números, eliminando valores salvos como texto que impedem cálculos no Excel. |
| **Imutabilidade e Rastreabilidade Local** | Registro em banco SQLite local de cada ação efetuada (arquivo de entrada, hash SHA-256, páginas processadas, carimbo de data/hora e tempo de execução). |
| **Resiliência e Tolerância a Falhas** | Gravação incremental de checkpoints em disco a cada lote processado, permitindo recuperação instantânea em caso de desligamento acidental da máquina. |

---

## 3. Caso de Negócio

### 3.1 Problema

Com o advento do processo administrativo eletrônico (SEI-Rio) e a volumosa digitalização de autos processuais, prestações de contas e demonstrativos de despesas, os auditores da CGM-Rio passaram a enfrentar severos gargalos operacionais:

- **Risco Crítico de Vazamento de Dados (LGPD):** A pesquisa institucional revelou que **47,6% dos auditores utilizam plataformas web de terceiros na nuvem (como iLovePDF)** para unir, dividir ou aplicar OCR em documentos sigilosos. Essa conduta expõe autos com sigilo fiscal, dados bancários e investigações a servidores desprovidos de garantia de privacidade.
- **Corrupção de Tabelas Contábeis:** **42,9% dos auditores apontam a desconfiguração de grades e células mescladas como a falha mais grave do OCR legada**, seguida de algarismos numéricos alterados (38,1%) e valores monetários corrompidos (38,1%). A necessidade de reescrever planilhas manualmente consome mais de duas horas diárias de 42,9% dos servidores.
- **Inviabilidade Operacional das Ferramentas Legadas:**
  - O *Fiel Conversor* possui interface defasada, não extrai tabelas para planilhas e apresenta falhas frequentes de subprocesso ao gerar PDFs pesquisáveis.
  - O *OCR-IA* exige mais de 13 GB de armazenamento em disco, demanda mais de 6 GB de RAM e gera apenas arquivos `.md` e `.txt`, sendo incapaz de criar o PDF pesquisável padrão exigido pelos autos do SEI-Rio.
- **Volumetria Elevada:** Processos de auditoria variam comumente entre 100 e 600 páginas, com casos atípicos ultrapassando **5.000 páginas**, os quais esgotavam a memória das soluções anteriores.

### 3.2 Oportunidade

O desenvolvimento do **AuditPDF** como solução oficial e padronizada da CGM-Rio viabiliza:
- Oferecer uma ferramenta moderna, atraente e ágil que **desestimule definitivamente o uso de soluções web inseguras na nuvem**.
- Automatizar a montagem de papéis de trabalho contábeis através de um extrator confiável de tabelas para Excel.
- Habilitar pesquisa textual de precisão em autos digitalizados antigos através de OCR determinístico de ponta e detecção automática de CPFs/CNPJs.
- Fornecer assistência de IA multimodal para situações excepcionais sem demandar estações com GPUs dedicadas caras.

### 3.3 Benefícios Esperados

| Benefício Institucional | Métrica / Impacto Esperado |
|---|---|
| **Conformidade Legal Rigorosa (LGPD)** | **100% de conformidade** com a Lei 13.709/2018; zero tráfego de dados para a internet |
| **Ganhos de Produtividade em Análise Contábil** | Redução de até **80% no tempo gasto** na digitação e conciliação manual de tabelas e notas fiscais |
| **Redução do Tempo de Busca Processual** | Localização instantânea de termos, números de empenho e CPFs em processos de mais de 1.000 folhas |
| **Adesão Espontânea dos Auditores** | Elevação da taxa de adoção interna das ferramentas oficiais de 28,6% para mais de **85%** no primeiro ciclo |
| **Eficiência de Infraestrutura** | Redução do tamanho da instalação de 13 GB (*OCR-IA*) para **~1,8 GB** (incluindo modelo VLM compacto) |

---

## 4. Resumo de Requisitos

### 4.1 Requisitos Funcionais

| ID | Requisito | Descrição | Status no SAD |
|---|---|---|---|
| **RF01** | **Geração de PDF/A Pesquisável** | Execução de OCR com inserção de camada invisível de texto sob a imagem original, preservando o documento visual íntegro e aderente ao padrão ISO 19005. | ✅ Especificado |
| **RF02** | **Extração Tabular para Excel (`.xlsx`)** | Detecção de tabelas e conversão com tipagem numérica float IEEE-754 e formatação contábil BRL, assegurando compatibilidade com a função `=SOMA()`. | ✅ Especificado |
| **RF03** | **Suporte a Células Mescladas** | Identificação morfológica de divisores de linhas/colunas e mapeamento de spans verticais e horizontais (`rowspan` e `colspan`). | ✅ Especificado |
| **RF04** | **Manipulação Estrutural Completa** | Fusão de múltiplos arquivos (*merge*), divisão por intervalo (*split*), rotação individual/em lote (90°/180°) e reordenação interativa via *drag-and-drop*. | ✅ Especificado |
| **RF05** | **Alinhamento Automático (*Auto-Deskew*)** | Detecção do ângulo de inclinação de páginas digitalizadas tortas (±0,5° a ±45°) e retificação automática antes da vetorização. | ✅ Especificado |
| **RF06** | **Suporte a Autos Volumosos** | Capacidade de processar arquivos de 100 a 5.000 páginas sem exaustão de memória através de particionamento em lotes de 50 páginas. | ✅ Especificado |
| **RF07** | **Saneamento Rápido de Documentos** | Identificação e descarte opcional de páginas em branco (*blank page removal*) e correção de páginas invertidas em 1-clique. | ✅ Especificado |
| **RF08** | **Localizador de Entidades (AuditNER)** | Detecção com realce visual na página de CPFs e CNPJs validados pelo Módulo 11 da Receita Federal, datas processuais e valores em moeda nacional (`R$`). | ✅ Especificado |
| **RF09** | **IA Especialista Multimodal Sob Demanda** | Transcrição assistida de documentos manuscritos ou degradados utilizando modelo VLM local compacto (Qwen2.5-VL via `llama-cpp`). | ✅ Especificado |
| **RF10** | **Catálogo Integrado de Prompts de Auditoria** | Biblioteca de diretrizes com as 8 regras consagradas do *OCR-IA* (manter tabelas, ignorar cabeçalhos, etc.) e gerenciador de regras personalizadas. | ✅ Especificado |
| **RF11** | **Painel de Telemetria e Cancelamento** | Monitoramento de taxa de processamento (páginas/min), estimativa de término e cancelamento seguro com preservação de páginas parciais. | ✅ Especificado |
| **RF12** | **Exportação Flexível de Conteúdo** | Possibilidade de exportar textos e tabelas nos formatos `.xlsx`, `.pdf` pesquisável, `.docx`, `.txt` e `.md` (Markdown formatado). | ✅ Especificado |

### 4.2 Requisitos Não Funcionais

| ID | Requisito | Descrição | Status no SAD |
|---|---|---|---|
| **RNF01** | **Isolamento Total de Rede (Offline)** | A aplicação não deve abrir sockets externos nem realizar chamadas HTTP/HTTPS, operando estritamente em ambiente local desconectado. | ✅ Especificado |
| **RNF02** | **Acurácia Numérica Tabular (> 99,5%)** | O pipeline de extração tabular deve empregar OCR restrito a caracteres monetários e numéricos em zonas de valores para evitar confusão entre dígitos e letras. | ✅ Especificado |
| **RNF03** | **Teto de Memória RAM (< 2,0 GB)** | O consumo de memória de trabalho não pode exceder 2,0 GB durante qualquer operação em documentos de até 5.000 páginas em regime contínuo. | ✅ Especificado |
| **RNF04** | **Distribuição Portátil sem Administrador** | O software deve ser empacotado como binário portátil autossuficiente (*standalone*), instalável e executável na pasta do usuário sem direitos de Admin. | ✅ Especificado |
| **RNF05** | **Tolerância a Falhas e Checkpoint** | Persistência incremental do estado de processamento a cada 20 páginas em arquivo JSON, permitindo retomada do ponto de interrupção. | ✅ Especificado |
| **RNF06** | **Trilha de Auditoria Imutável Local** | Registro em banco SQLite local de todas as tarefas de processamento executadas (nome, hash SHA-256, páginas, duração e carimbo temporal). | ✅ Especificado |
| **RNF07** | **Responsividade de Interface (UI)** | A interface deve permanecer responsiva durante qualquer processamento longo, garantindo taxa de atualização de 60 FPS no loop do Qt. | ✅ Especificado |
| **RNF08** | **Ergonomia e Acessibilidade** | Suporte a atalhos de teclado para todas as ações principais, alto contraste e conformidade com os princípios da norma WCAG 2.1 AA. | ✅ Especificado |
| **RNF09** | **Compatibilidade de Sistema Operacional** | Suporte nativo a estações de trabalho corporativas executando Windows 10 e Windows 11 (64-bit), com suporte extensível a Linux corporativo. | ✅ Especificado |
| **RNF10** | **Tematização Institucional** | Disponibilização de tema Claro institucional (azul CGM-Rio) e tema Escuro para redução de fadiga visual em jornadas prolongadas de análise. | ✅ Especificado |

---

## 5. Design de Alto Nível da Solução

### 5.1 Diagrama de Componentes Lógicos

```mermaid
flowchart TB
    subgraph UI_Layer["Camada de Interface (PySide6 / Qt6)"]
        direction TB
        MainWindow["Janela Principal Unificada (Shell)"]
        CardHub["Hub de Ferramentas em Cartões (Design System Stirling)"]
        GridWorkspace["Workspace do Grid de Páginas (Miniaturas Assíncronas)"]
        SideDrawers["Gavetas e Painéis Retráteis (OCR, Excel, AuditNER, Prompts)"]
        ProgressOverlay["Modal Reativo de Telemetria & Cancelamento"]
    end

    subgraph Controller_Layer["Camada de Controle e Tarefas (Job Manager)"]
        direction TB
        JobController["Controlador Mestre de Tarefas (JobController)"]
        ThreadPool["Pool de Threads Assíncrono (QThreadPool)"]
        ChunkStreamer["Controlador de Streaming em Lotes (ChunkStreamer - 50 pgs)"]
        CheckpointManager["Gerenciador de Checkpoint Incremental (CheckpointManager)"]
        MemoryGovernor["Controlador Ativo de Memória RAM (MemoryGovernor / gc)"]
    end

    subgraph Engine_Layer["Camada de Motores Especialistas (Tier 1 & Tier 2)"]
        direction TB
        subgraph Tier1["Tier 1: Pipeline Determinístico de Alto Desempenho"]
            MuPDFEngine["Motor Estrutural PDF (PyMuPDF / MuPDF C-API)"]
            TesseractEngine["Motor OCR Pesquisável (Tesseract 5 C-Bindings)"]
            CVTableEngine["Motor Morfológico de Tabelas (OpenCV + openpyxl)"]
            NEREngine["Motor Localizador AuditNER (Regex + Módulo 11)"]
        end
        
        subgraph Tier2["Tier 2: IA Local Especialista Sob Demanda"]
            LLMEngine["Motor llama-cpp (Qwen2.5-VL 2B/3B GGUF)"]
            PromptManager["Gerenciador do Repositório de Prompts (8 Regras CGM)"]
        end
    end

    subgraph Data_Layer["Camada de Dados e Persistência Local"]
        direction TB
        SQLiteStore[("SQLite WAL (auditpdf_workspace.db)<br/>Sessões, Histórico, Metadados e Prompts")]
        JSONCheckpoint["Arquivo JSON Incremental (.audit_job/checkpoint.json)"]
        FileSystemExport["Arquivos Finais Exportados (.pdf, .xlsx, .docx, .md)"]
    end

    MainWindow --> CardHub
    MainWindow --> GridWorkspace
    MainWindow --> SideDrawers
    MainWindow --> ProgressOverlay

    CardHub & GridWorkspace & SideDrawers -->|"Disparam Ações (Signals)"| JobController
    JobController --> ThreadPool
    ThreadPool --> ChunkStreamer
    ChunkStreamer --> MemoryGovernor

    ChunkStreamer --> MuPDFEngine
    ChunkStreamer --> TesseractEngine
    ChunkStreamer --> CVTableEngine
    ChunkStreamer --> NEREngine
    ChunkStreamer -.->|"Sob demanda"| LLMEngine
    LLMEngine <--> PromptManager

    JobController --> CheckpointManager
    CheckpointManager --> JSONCheckpoint
    JobController --> SQLiteStore
    MuPDFEngine & CVTableEngine & TesseractEngine --> FileSystemExport
```

### 5.2 Mapa de Navegação da Interface (UX)

O fluxo de trabalho foi desenhado para ser **unificado, fluido e sem sobreposição caótica de janelas**, mantendo o auditor sempre no contexto do documento:

```mermaid
flowchart TD
    AppLaunch(("🚀 Inicialização do AuditPDF")) --> MainShell["🖥️ Janela Principal Unificada"]
    
    MainShell -->|"Nenhum documento carregado"| CardHubView["📌 Hub de Ferramentas (Cartões de Ação Rápida)<br/>[Organizar] [OCR Pesquisável] [Extrair Excel] [Saneamento] [AuditNER] [IA Sob Demanda]"]
    
    CardHubView -->|"Arrastar arquivo ou clicar em 'Abrir PDF'"| LoadDoc["📂 Carregamento & Extração Assíncrona de Miniaturas (72 DPI)"]
    
    LoadDoc --> GridView["📑 Workspace Central: Grid de Miniaturas Interativo"]
    
    GridView --> Action1["🔄 Reorganização Visual:<br/>Arrastar páginas (Reorder), Rotacionar 90°/180°, Excluir folhas, Inserir outro PDF"]
    
    GridView --> Action2["🔍 Ação: [Gerar PDF Pesquisável]"] --> DrawerOCR["📋 Gaveta Lateral de OCR & PDF/A:<br/>• Idioma (Português/Inglês)<br/>• Auto-Deskew (Correção de Inclinação)<br/>• Binarização Adaptativa"]
    
    GridView --> Action3["📊 Ação: [Extrair para Excel]"] --> DrawerExcel["📋 Gaveta Lateral de Tabelas Contábeis:<br/>• Detecção de Grades (Lattice)<br/>• Unir Células Mescladas<br/>• Formato Monetário Brasileiro (=SOMA)"]
    
    GridView --> Action4["🛡️ Ação: [AuditNER & LGPD]"] --> DrawerNER["📋 Gaveta Lateral de Entidades:<br/>• CPFs/CNPJs Validados (Módulo 11)<br/>• Valores Monetários e Datas<br/>• Clique na lista faz highlight na folha"]
    
    GridView --> Action5["🧠 Ação: [IA Especialista]"] --> DrawerAI["📋 Gaveta Lateral de IA Local:<br/>• 8 Regras Oficiais do OCR-IA<br/>• Editor de Prompts Personalizados<br/>• Transcrição de Manuscritos / Selos"]

    DrawerOCR & DrawerExcel & DrawerNER & DrawerAI -->|"Clicar em [Executar Tarefa]"| ProgressModal["⏳ Modal Reativo de Execução em Lotes:<br/>• Barra de progresso real (0 a 100%)<br/>• Lote atual (Folhas X a Y de Z)<br/>• Memória RAM utilizada e tempo restante<br/>• Botão seguro de [Cancelar]"]
    
    ProgressModal -->|"Conclusão com Sucesso"| OutputView["✅ Toast de Sucesso + Botões:<br/>[Abrir Arquivo Gerado] [Abrir Pasta de Destino] [Auditar Histórico]"]
    
    ProgressModal -->|"Usuário Cancela ou Ocorre Erro"| SafeRestore["💾 Checkpoint Seguro:<br/>Páginas concluídas salvas; possibilidade de retomar mais tarde"]
```

### 5.3 Protótipos das Telas (Wireframes)

A interface unificada do AuditPDF adota a paleta corporativa oficial da CGM-Rio (Azul Institucional `#003366`, Azul Cobalto `#0055A5`, Cinza Fundo `#F5F6F8`, Cinza Borda `#DDE2E5` e Branco `#FFFFFF`), combinada com cantos arredondados (8px) e tipografia padronizada (Segoe UI).

#### 5.3.1 Janela Principal e Hub de Ferramentas em Cartões (Design System Stirling-PDF)

Ao abrir o aplicativo sem arquivo carregado, ou ao selecionar a aba inicial do Hub, o auditor visualiza o painel modular de cartões temáticos:

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│  [Logo CGM-Rio]  AuditPDF — Sistema Unificado de Manipulação e Inteligência em PDF          [_] [□] [X]│
├────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│  Arquivo: [ Abrir PDF ou Autos do SEI ]   Pasta de Trabalho: C:\Users\Auditor\Processos\   [⚙ Config]   │
├────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                                        │
│   FERRAMENTAS EM 1-CLIQUE (SELECIONE UMA AÇÃO OU ARRASTE SEU ARQUIVO PDF DIRETAMENTE ABAIXO)           │
│                                                                                                        │
│   ┌────────────────────────┐  ┌────────────────────────┐  ┌────────────────────────┐                   │
│   │ 📑 ORGANIZADOR VISUAL  │  │ 🔍 OCR & PDF/A         │  │ 📊 TABELAS PARA EXCEL  │                   │
│   │                        │  │                        │  │                        │                   │
│   │ Arrastar, girar, unir, │  │ Torne autos de 5.000   │  │ Converta demonstrativos│                   │
│   │ dividir e excluir      │  │ páginas pesquisáveis no│  │ e notas fiscais em     │                   │
│   │ páginas em lote.       │  │ padrão ISO PDF/A.      │  │ planilhas com =SOMA(). │                   │
│   │                        │  │                        │  │                        │                   │
│   │ [ Abrir Organizador ]  │  │ [ Configurar OCR ]     │  │ [ Extrair Tabelas ]    │                   │
│   └────────────────────────┘  └────────────────────────┘  └────────────────────────┘                   │
│                                                                                                        │
│   ┌────────────────────────┐  ┌────────────────────────┐  ┌────────────────────────┐                   │
│   │ 🛡️ AUDITNER & LGPD     │  │ 🧹 SANEAMENTO RÁPIDO   │  │ 🧠 IA ESPECIALISTA     │                   │
│   │                        │  │                        │  │                        │                   │
│   │ Localize CPFs/CNPJs com│  │ Remova páginas brancas,│  │ Transcreva manuscritos │                   │
│   │ Módulo 11, valores e   │  │ endireite folhas tortas│  │ e selos com modelo de  │                   │
│   │ datas com highlight.   │  │ e comprima o processo. │  │ visão local e prompts. │                   │
│   │                        │  │                        │  │                        │                   │
│   │ [ Inspecionar Dados ]  │  │ [ Sanear Arquivo ]     │  │ [ Abrir Painel IA ]    │                   │
│   └────────────────────────┘  └────────────────────────┘  └────────────────────────┘                   │
│                                                                                                        │
│   ÁREA DE ARRASTO RÁPIDO: [ 📁 Solte aqui seus arquivos PDF ou imagens (TIFF, PNG, JPEG) ]            │
├────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│  Status: Sistema 100% Offline (Pronto) | Memória: 340 MB / 2.000 MB | Sessão: Nova                     │
└────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

#### 5.3.2 Workspace Central do Organizador Visual de Páginas (Grid de Miniaturas)

Quando um documento é aberto, a área central transforma-se no grid visual de alta performance:

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│  Processo: 04-200.123-2026_SEI.pdf  |  Total: 342 Páginas  |  Tamanho: 84,2 MB             [_] [□] [X]│
├────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│  [➕ Adicionar PDF] [💾 Salvar Alterações] [📑 Exportar PDF/A] [📊 Extrair Excel]  [ Zoom: ──●── 100% ] │
├────────────────────────────────────────────────────────┬───────────────────────────────────────────────┤
│  GRID DE PÁGINAS (ARRASTE PARA REORDENAR):             │  PAINEL LATERAL DE FERRAMENTA ATIVA           │
│                                                        │                                               │
│  ┌────────────┐  ┌────────────┐  ┌────────────┐        │  ▶ FERRAMENTA: OCR & GERAÇÃO DE PDF/A         │
│  │ ┌────────┐ │  │ ┌────────┐ │  │ ┌────────┐ │        │                                               │
│  │ │ Fls. 1 │ │  │ │ Fls. 2 │ │  │ │ Fls. 3 │ │        │  Páginas a Processar:                         │
│  │ │        │ │  │ │        │ │  │ │        │ │        │  (●) Todas as Páginas (1 a 342)               │
│  │ └────────┘ │  │ └────────┘ │  │ └────────┘ │        │  ( ) Intervalo: [ 10-50, 80-120 ]             │
│  │ [↺] [🗑] [🔍]│  │ [↺] [🗑] [🔍]│  │ [↺] [🗑] [🔍]│        │  ( ) Páginas Selecionadas no Grid (12)        │
│  │ Folha 1    │  │ Folha 2    │  │ Folha 3    │        │                                               │
│  └────────────┘  └────────────┘  └────────────┘        │  Opções do Reconhecimento:                    │
│                                                        │  [X] Idioma: Português (Brasil)               │
│  ┌────────────┐  ┌────────────┐  ┌────────────┐        │  [X] Auto-Deskew (Desentortar páginas)        │
│  │ ┌────────┐ │  │ ┌────────┐ │  │ ┌────────┐ │        │  [X] Remover páginas em branco detectadas     │
│  │ │ Fls. 4 │ │  │ │ Fls. 5 │ │  │ │ Fls. 6 │ │        │  [X] Camada de texto oculta padrão PDF/A-1b   │
│  │ │ (Tabela)│ │  │ │ (Branca)│ │  │ │(Empenho)│ │        │                                               │
│  │ └────────┘ │  │ └────────┘ │  │ └────────┘ │        │  Destino do Arquivo:                          │
│  │ [↺] [🗑] [🔍]│  │ [↺] [🗑] [🔍]│  │ [↺] [🗑] [🔍]│        │  [ C:\Users\Auditor\...\processo_pesquisavel.p]│
│  │ Folha 4    │  │ Folha 5 (❌)│  │ Folha 6    │        │                                               │
│  └────────────┘  └────────────┘  └────────────┘        │  [ ▶ INICIAR PROCESSAMENTO DO LOTE ]          │
├────────────────────────────────────────────────────────┴───────────────────────────────────────────────┤
│  Páginas selecionadas: 01, 04, 06 | Miniaturas carregadas em 72 DPI | Teto de RAM: Respeitado (410 MB) │
└────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

#### 5.3.3 Gaveta Lateral de Extração Tabular para Microsoft Excel (`.xlsx`)

Permite a extração seletiva ou integral de tabelas contábeis com pré-visualização de grades:

```
┌────────────────────────────────────────────────────────┐
│ ▶ FERRAMENTA: EXTRAÇÃO TABULAR CONTÁBIL                │
├────────────────────────────────────────────────────────┤
│ Método de Detecção de Tabela:                          │
│ [X] Grade Estruturada (Lattice / Linhas demarcadas)    │
│ [ ] Tabela Aberta Sem Bordas (Stream / Espaçamento)    │
│                                                        │
│ Regras Contábeis e Tratamento Numérico:                │
│ [X] Mesclar Células Idênticas / Spans Detectados       │
│ [X] Converter valores 'R$ 1.234,56' em float puro      │
│ [X] Tratar parênteses '(500,00)' como número negativo  │
│ [X] Aplicar formatação visual: R$ #.##0,00;[Red]-R$... │
│                                                        │
│ Pré-visualização da Folha 4 (Tabela Detectada):        │
│ ┌────────────────────────────────────────────────────┐ │
│ │ Item │ Descrição         │ Qtd │ Total (R$)        │ │
│ ├──────┼───────────────────┼─────┼───────────────────┤ │
│ │ 01   │ Licença Software  │ 10  │ 45.200,00 [FLOAT] │ │
│ │ 02   │ Suporte Técnico   │ 12  │ 18.500,50 [FLOAT] │ │
│ └────────────────────────────────────────────────────┘ │
│                                                        │
│ Destino da Planilha:                                   │
│ [ C:\Users\Auditor\Planilhas\Demonstrativo_Fls4.xlsx ] │
│                                                        │
│ [ ▶ EXPORTAR PARA EXCEL SOMÁVEL (=SOMA) ]              │
└────────────────────────────────────────────────────────┘
```

#### 5.3.4 Gaveta Lateral de Inspeção AuditNER e Conformidade LGPD

Lista as entidades institucionais encontradas no processo com navegação instantânea e realce (*highlight*):

```
┌────────────────────────────────────────────────────────┐
│ ▶ LOCALIZADOR DE ENTIDADES (AUDITNER)                  │
├────────────────────────────────────────────────────────┤
│ Filtro de Entidades:                                   │
│ [X] CPFs (Módulo 11)   [X] CNPJs   [X] Valores (R$)    │
├────────────────────────────────────────────────────────┤
│ Entidades Identificadas no Documento:                  │
│                                                        │
│ ▼ CPF (Validados pela Receita Federal)                 │
│   • 024.***.***-89 (Folha 12) ──► [ Ir para folha ]    │
│   • 108.***.***-34 (Folha 45) ──► [ Ir para folha ]    │
│                                                        │
│ ▼ CNPJ                                                 │
│   • 42.498.600/0001-71 (PCRJ / CGM) (Folha 1)         │
│   • 33.000.111/0001-90 (Contratada) (Folha 4)          │
│                                                        │
│ ▼ Valores Monetários Relevantes                        │
│   • R$ 1.450.000,00 (Folha 4 - Termo de Contrato)      │
│   • R$ 234.500,00   (Folha 18 - Nota de Empenho)       │
├────────────────────────────────────────────────────────┤
│ Ações em Lote:                                         │
│ [ 📋 Copiar Tabela de Entidades ] [ 🛡️ Tarjar p/ LGPD ]│
└────────────────────────────────────────────────────────┘
```

#### 5.3.5 Gaveta de IA Local Especialista e Repositório de Prompts

Gerencia o motor multimodal offline via `llama-cpp` para decifrar conteúdos que o OCR determinístico não atende:

```
┌────────────────────────────────────────────────────────┐
│ ▶ IA LOCAL ESPECIALISTA SOB DEMANDA (VLM)              │
├────────────────────────────────────────────────────────┤
│ Status do Motor: llama-cpp Qwen2.5-VL 3B (Offline)     │
│ Alocação Atual: Descarregado (0 MB RAM em uso)         │
├────────────────────────────────────────────────────────┤
│ Seleção de Diretrizes do Repositório (OCR-IA CGM):     │
│ [X] Regra 1: Preservar estritamente o layout original  │
│ [X] Regra 2: Ignorar cabeçalhos e rodapés repetitivos  │
│ [X] Regra 3: Transcrever carimbos e notas manuscritas  │
│ [ ] Regra 4: Converter tabelas complexas em Markdown   │
│ [ ] Regra 5: Corrigir pontuação e erros óbvios de scan │
├────────────────────────────────────────────────────────┤
│ Prompt Customizado do Auditor:                         │
│ ┌────────────────────────────────────────────────────┐ │
│ │ "Extraia apenas as assinaturas dos fiscais e as    │ │
│ │ observações manuscritas na margem direita."        │ │
│ └────────────────────────────────────────────────────┘ │
│                                                        │
│ Modo de Execução:                                      │
│ (●) Apenas na Folha Selecionada (Fls. 14)              │
│ ( ) Nas folhas marcadas para IA (3 páginas)            │
│                                                        │
│ [ ▶ TRANSCREVER COM IA E LIBERAR MEMÓRIA ]             │
└────────────────────────────────────────────────────────┘
```

#### 5.3.6 Modal Reativo de Telemetria e Cancelamento Seguro

Exibido sobreposto à interface durante tarefas em lote, informando dados precisos ao usuário:

```
┌────────────────────────────────────────────────────────────────────────┐
│  Executando Tarefa: Geração de PDF/A Pesquisável                       │
├────────────────────────────────────────────────────────────────────────┤
│                                                                        │
│  Processando Lote 3 de 7 (Folhas 101 a 150 de 342)...                  │
│                                                                        │
│  [████████████████████████████░░░░░░░░░░░░░░░░░░░░░░░░] 44% Concluído  │
│                                                                        │
│  • Velocidade Média: 42 páginas/minuto                                 │
│  • Tempo Decorrido: 00:03:15 | Tempo Estimado Restante: 00:04:05       │
│  • Memória RAM em Uso: 485 MB (Teto de 2.000 MB plenamente seguro)     │
│  • Checkpoint: Salvo na folha 100 (.audit_job/checkpoint.json)         │
│                                                                        │
│  [ ⏸ Pausar ]             [ ⏹ Cancelar e Salvar Páginas Concluídas ]   │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 6. Arquitetura Detalhada da Solução

### 6.1 Estrutura Modular de Código-Fonte

O código-fonte do AuditPDF é estruturado de forma desacoplada, separando a camada de interface (PySide6), o núcleo de orquestração de tarefas e os motores de baixo nível:

```
AuditPDF/
├── main.py                           # Ponto de entrada: inicialização Qt, checagem de lock e crash reporter
├── pyproject.toml                    # Metadados do projeto, dependências e configurações de build
├── README.md                         # Documentação técnica e instruções de empacotamento
├── resources/                        # Ativos visuais estáticos
│   ├── icons/                        # Ícones SVG do Design System (Stirling-PDF style)
│   ├── styles/                       # Folhas de estilo QSS (light_theme.qss, dark_theme.qss)
│   └── branding/                     # Brasão e logotipos oficiais da CGM-Rio
├── models/                           # Pesos do modelo VLM local
│   └── qwen2.5-vl-3b-q4_k_m.gguf     # Modelo multimodal quantizado empacotado para o llama-cpp
├── src/
│   ├── __init__.py
│   ├── config/                       # Constantes, caminhos de AppData e limites de hardware
│   │   ├── settings.py               # Singleton de configurações do usuário
│   │   └── constants.py              # Teto de RAM (2048 MB), tamanho de lote (50) e cores
│   ├── core/                         # Motor de orquestração e gerenciamento assíncrono
│   │   ├── job_controller.py         # Orquestrador mestre de tarefas e sinais
│   │   ├── chunk_streamer.py         # Fracionador de documentos em lotes de 50 páginas
│   │   ├── checkpoint_manager.py     # Leitura e escrita de checkpoints JSON para recuperação
│   │   ├── memory_governor.py        # Monitor de RAM em tempo real com disparo forçado de gc
│   │   └── thread_pool.py            # Instância centralizada de QThreadPool com prioridades
│   ├── engines/                      # Motores especializados de processamento (Tier 1 e Tier 2)
│   │   ├── pdf_structural.py         # PyMuPDF: merge, split, rotate, zoom e miniaturas 72 DPI
│   │   ├── ocr_engine.py             # Tesseract 5: OCR direto, auto-deskew e geração de PDF/A
│   │   ├── table_extractor.py        # OpenCV: detecção Lattice morfológica de grades contábeis
│   │   ├── excel_exporter.py         # openpyxl: formatação monetária BRL e tipos float nativos
│   │   ├── audit_ner.py              # Regex + Módulo 11 para CPFs, CNPJs, valores e datas
│   │   └── local_ai_engine.py        # llama-cpp: carregamento dinâmico e inferência de visão
│   ├── db/                           # Persistência relacional local (SQLite WAL)
│   │   ├── connection.py             # Gerenciamento de conexão e pragmas de performance
│   │   ├── schema.py                 # Criação de tabelas, índices e migrações
│   │   └── repository.py             # Repositório de histórico de jobs, logs e prompts
│   ├── ui/                           # Camada de apresentação gráfica (PySide6)
│   │   ├── main_window.py            # Janela principal e casca da aplicação (Shell)
│   │   ├── components/               # Widgets modulares reutilizáveis
│   │   │   ├── card_hub.py           # Dashboard de ferramentas em cartões estilo Stirling
│   │   │   ├── page_grid.py          # Grid interativo de miniaturas de páginas
│   │   │   ├── page_card.py          # Componente visual da miniatura individual com ações
│   │   │   └── progress_modal.py     # Diálogo modal de telemetria, tempo e cancelamento
│   │   ├── drawers/                  # Painéis laterais e gavetas funcionais
│   │   │   ├── ocr_drawer.py         # Painel de parâmetros de OCR e conformidade PDF/A
│   │   │   ├── excel_drawer.py       # Painel de extração contábil e visualização de tabelas
│   │   │   ├── ner_drawer.py         # Painel de busca e navegação de entidades e LGPD
│   │   │   └── ai_drawer.py          # Painel de prompts de auditoria e transcrição VLM
│   │   └── utils/                    # Utilitários de interface e renderização
│   │       ├── image_helpers.py      # Conversão de pixmaps MuPDF para QPixmap/QImage
│   │       └── validator_ui.py       # Validação de intervalos de páginas digitados
│   └── utils/                        # Utilitários gerais do sistema
│       ├── formatters.py             # Parser contábil de moeda brasileira e máscara de CPF
│       ├── hasher.py                 # Cálculo de hash SHA-256 de integridade documental
│       └── system_info.py            # Consulta a núcleos de CPU e memória física disponível
└── tests/                            # Testes unitários e de integração
    ├── test_pdf_structural.py        # Testes de rotação e fusão sem corrupção
    ├── test_table_accuracy.py        # Verificação da tipagem float em planilhas geradas
    ├── test_ner_modulo11.py          # Validação matemática dos dígitos de CPF e CNPJ
    └── test_memory_limits.py         # Teste de estresse com processo de 1.000 páginas
```

### 6.2 Componentes de Interface do PySide6

A interface emprega widgets Qt especializados organizados hierarquicamente:
- **`QGraphicsView` e `QGraphicsScene` (em `page_grid.py`):** Utilizados para gerenciar o grid de miniaturas com virtualização. Apenas as páginas visíveis na janela do auditor mantêm bitmaps em memória; as demais são descarregadas e recarregadas sob demanda via cache em disco temporário.
- **Sinais e Slots Fortemente Tipados (`Signal` / `Slot`):** Toda comunicação entre a GUI e os workers utiliza assinaturas estritas, desacoplando completamente as threads de execução:
  ```python
  class JobSignals(QObject):
      progress = Signal(int, int, str)       # current_page, total_pages, message
      metrics = Signal(float, float)          # pages_per_min, ram_usage_mb
      page_completed = Signal(int, str)       # page_index, thumbnail_path
      finished = Signal(bool, str)            # success, output_filepath
      error = Signal(str, str)                # error_title, error_details
  ```

### 6.3 Diagramas de Sequência — Fluxos Críticos

#### 6.3.1 Fluxo de OCR e Geração de PDF/A Pesquisável com Streaming de Páginas

```mermaid
sequenceDiagram
    actor Auditor
    participant UI as PySide6 GUI (page_grid)
    participant Ctrl as JobController
    participant Stream as ChunkStreamer
    participant OCR as OCREngine (Tesseract 5)
    participant MuPDF as PyMuPDF (C-API)
    participant Checkpoint as CheckpointManager
    participant DB as SQLite (audit_logs)

    Auditor->>UI: Clica em [Gerar PDF Pesquisável]
    UI->>Ctrl: start_ocr_job(doc_path, options)
    Ctrl->>DB: INSERT INTO jobs (status='RUNNING', type='OCR_PDFA')
    Ctrl->>UI: Exibe ProgressModal (0%)

    loop Para cada Lote de 50 Páginas
        Ctrl->>Stream: get_next_chunk(batch_size=50)
        Stream-->>Ctrl: [Páginas N a N+49]
        
        loop Para cada Página do Lote
            Ctrl->>OCR: process_page(pixmap, deskew=True)
            OCR->>OCR: Detecta ângulo (Hough) e corrige
            OCR->>OCR: Executa OCR (Tesseract C-API)
            OCR-->>Ctrl: textpage_invisible_layer
            Ctrl->>MuPDF: append_searchable_page(textpage)
            Ctrl->>UI: emit progress(current_page, total, ram_mb)
        end
        
        Ctrl->>Checkpoint: save_checkpoint(last_page=N+49)
        Ctrl->>Ctrl: gc.collect() (Libera buffers de imagem)
    end

    Ctrl->>MuPDF: save(output_pdfa_path, deflate=True)
    Ctrl->>DB: UPDATE jobs SET status='COMPLETED'
    Ctrl->>DB: INSERT INTO audit_logs (action='OCR_PDFA_GENERATED')
    Ctrl-->>UI: emit finished(output_pdfa_path)
    UI-->>Auditor: Fecha modal e exibe Toast de Sucesso com atalho
```

#### 6.3.2 Fluxo de Detecção e Extração de Tabelas Contábeis para Excel (`.xlsx`)

```mermaid
sequenceDiagram
    actor Auditor
    participant UI as PySide6 GUI (excel_drawer)
    participant Ctrl as JobController
    participant CV as TableExtractor (OpenCV)
    participant XLS as ExcelExporter (openpyxl)
    participant Disk as Sistema de Arquivos

    Auditor->>UI: Seleciona Folhas e clica em [Extrair para Excel]
    UI->>Ctrl: extract_tables_to_excel(pages, options)
    Ctrl->>UI: Exibe barra de progresso
    
    loop Para cada folha selecionada
        Ctrl->>CV: detect_lattice_tables(page_pixmap)
        CV->>CV: Binarização + Erosão/Dilatação Morfológica
        CV->>CV: Mapeia vértices e detecta células mescladas (spans)
        CV->>CV: Extrai texto de cada célula via OCR restrito
        CV-->>Ctrl: Matriz de células tipadas (GridData)
        
        Ctrl->>XLS: append_sheet(sheet_name=f"Fls_{page_num}")
        loop Para cada célula
            XLS->>XLS: sanitize_currency(val) -> Converte para float puro
            XLS->>XLS: write_cell(value=float, format='R$ #,##0.00')
            opt Possui mesclagem
                XLS->>XLS: merge_cells(start_row, start_col, end_row, end_col)
            end
        end
    end

    XLS->>Disk: save(workbook_path)
    Ctrl-->>UI: Notifica conclusão
    UI-->>Auditor: Abre pasta de destino com o arquivo .xlsx gerado
```

#### 6.3.3 Fluxo de Inferência de IA Especialista via `llama-cpp` com Descarregamento de Memória

```mermaid
sequenceDiagram
    actor Auditor
    participant UI as PySide6 GUI (ai_drawer)
    participant Ctrl as JobController
    participant AI as LocalAIEngine (llama-cpp)
    participant ModelFile as models/qwen2.5-vl-3b.gguf
    participant Memory as MemoryGovernor

    Auditor->>UI: Clica em [Transcrever com IA Especialista]
    UI->>Ctrl: run_vlm_transcription(page_index, prompt_text)
    
    Ctrl->>Memory: check_available_ram()
    Memory-->>Ctrl: RAM suficiente (> 1,5 GB livre)
    
    Ctrl->>AI: load_model_on_demand()
    AI->>ModelFile: mmap dos pesos quantizados (Q4_K_M)
    AI-->>Ctrl: Modelo pronto em memória (~1,2 GB)
    
    Ctrl->>AI: generate_transcription(image_bytes, system_rules, prompt)
    AI->>AI: Processa imagem de alta resolução e gera texto
    AI-->>Ctrl: Texto formatado (Markdown / Tabela)
    
    Ctrl->>AI: unload_model()
    AI->>AI: Libera ponteiros C e fecha contexto llama
    Ctrl->>Memory: gc.collect() -> RAM retorna a 380 MB
    
    Ctrl-->>UI: Exibe texto transcrevido no painel de visualização
    UI-->>Auditor: Permite copiar para clipboard ou salvar em documento
```

---

## 7. Arquitetura de Integração

### 7.1 Natureza da Integração

O AuditPDF é projetado como uma **solução cliente autônoma (*Self-Contained Client*)**, operando com **zero integrações de rede externas**:
- **Ausência de Tráfego de Rede:** O software não consome APIs corporativas externas, dispensando conexões com serviços de nuvem e protegendo a integridade das auditorias em andamento.
- **Integração Exclusiva com o Sistema Operacional Local:** A comunicação ocorre exclusivamente com o sistema de arquivos local (`NTFS`), a área de transferência do Windows (*Clipboard API*) e as ferramentas locais do auditor (Microsoft Office e visualizadores padrão de PDF).

### 7.2 Fluxo de Dados Interno

```mermaid
flowchart LR
    subgraph Inputs["Arquivos de Entrada (Entrada Local)"]
        PDF["📄 Arquivos PDF<br/>(Processos SEI-Rio, Relatórios)"]
        IMG["🖼️ Imagens Escaneadas<br/>(TIFF, PNG, JPEG)"]
    end

    subgraph Internal_Pipeline["Pipeline de Processamento AuditPDF (Memória de Trabalho)"]
        direction TB
        MuPDF_Core["PyMuPDF C-API<br/>Descompressão de Streams"]
        Tess_Core["Tesseract 5 C-API<br/>Vetorização de Caracteres"]
        CV_Core["OpenCV Morfologia<br/>Segmentação de Grades"]
        Llama_Core["llama-cpp Subsystem<br/>VLM Qwen2.5-VL"]
    end

    subgraph Outputs["Artefatos de Saída (Disco Local)"]
        PDFA["📑 PDF/A Pesquisável<br/>(Camada de texto invisível indexável)"]
        XLSX["📊 Planilhas Excel (.xlsx)<br/>(Células somáveis via =SOMA())"]
        TXT_MD["📝 Arquivos TXT / MD<br/>(Transcrições semânticas)"]
        LocalDB["💾 Histórico SQLite WAL<br/>(Trilha de auditoria local)"]
    end

    Inputs --> Internal_Pipeline
    Internal_Pipeline --> Outputs
```

### 7.3 Interfaces Internas e Binários Nativos C/C++

A performance do sistema decorre do desacoplamento e invocação direta de bibliotecas de baixo nível compiladas para a arquitetura x86_64:

| Módulo / Interface | Tipo de Ligação | Responsabilidade Técnica |
|---|---|---|
| **`fitz` (PyMuPDF)** | C-Python Binding nativo | Renderização de páginas em miniaturas 72 DPI e manipulação direta da árvore de objetos do documento PDF sem recodificação de fluxos. |
| **`libtesseract.dll`** | C-Shared Library | Execução de OCR determinístico em multithreading nativo da CPU com suporte aos dicionários oficiais da língua portuguesa (`por.traineddata`). |
| **`cv2` (OpenCV Headless)** | C++ Native DLLs | Processamento morfológico de imagens de matrizes e operadores de filtro para identificação de grades e correção de inclinação (*deskew*). |
| **`llama_cpp` (llama-cpp-python)** | C++ Ctypes / Native Binding | Execução de inferência quantizada de tensores para o modelo de visão Qwen2.5-VL com suporte a aceleração por instruções vetoriais da CPU (AVX2/AVX-512). |
| **Windows Clipboard API** | Win32 nativo via PySide6 | Cópia estruturada de blocos de texto, tabelas tab-separated e entidades para a área de transferência do Windows. |

### 7.4 Integrações e Exportações Futuras Potenciais

Embora opere 100% desconectado, o sistema é arquitetado com pontos de extensão para o momento em que a infraestrutura da CGM-Rio permitir:
- **Conector Local SEI-Rio:** Script complementar para importação direta de blocos de processos baixados do SEI-Rio e devolução de PDFs assinados digitalmente via certificado ICP-Brasil (A1/A3).
- **Exportação de Matrizes de Risco:** Integração de saída das entidades capturadas pelo AuditNER para o sistema institucional de auditoria interna da CGM-Rio (**e-Aud**).

---

## 8. Arquitetura de Dados

### 8.1 Diagrama Entidade-Relacionamento (ER)

O banco de dados relacional local (`auditpdf_workspace.db`) é gerenciado pelo SQLite em modo WAL no diretório de perfil do usuário (`%APPDATA%\CGM-Rio\AuditPDF\data\`):

```mermaid
erDiagram
    sessions ||--o{ pages : "contém (1:N)"
    sessions ||--o{ jobs : "executa (1:N)"
    pages ||--o{ table_grids : "possui (1:N)"
    table_grids ||--o{ table_cells : "composta por (1:N)"
    pages ||--o{ ner_entities : "contém (1:N)"
    prompt_rules ||--o{ jobs : "parametriza (1:N)"
    jobs ||--o{ audit_logs : "registra (1:N)"

    sessions {
        INTEGER id PK "AUTOINCREMENT"
        TEXT file_path "NOT NULL (caminho absoluto do arquivo)"
        TEXT original_hash "NOT NULL (SHA-256 do arquivo original)"
        INTEGER page_count "NOT NULL (quantidade total de folhas)"
        INTEGER file_size_bytes "NOT NULL (tamanho do arquivo)"
        TEXT status "DEFAULT 'ACTIVE' (ACTIVE, ARCHIVED)"
        TEXT created_at "NOT NULL (ISO-8601 UTC)"
        TEXT updated_at "NOT NULL (ISO-8601 UTC)"
    }

    pages {
        INTEGER id PK "AUTOINCREMENT"
        INTEGER session_id FK "REFERENCES sessions(id) ON DELETE CASCADE"
        INTEGER page_number "NOT NULL (número visual da folha)"
        INTEGER original_index "NOT NULL (índice 0-based no PDF de origem)"
        INTEGER rotation "DEFAULT 0 (0, 90, 180, 270)"
        INTEGER is_blank "DEFAULT 0 (booleano detecção folha em branco)"
        INTEGER is_deleted "DEFAULT 0 (marcação lógica de exclusão)"
        TEXT thumbnail_path "DEFAULT '' (caminho em cache da miniatura 72 DPI)"
        TEXT extracted_text "DEFAULT NULL (texto puro indexado)"
    }

    jobs {
        INTEGER id PK "AUTOINCREMENT"
        INTEGER session_id FK "REFERENCES sessions(id) ON DELETE CASCADE"
        TEXT job_type "NOT NULL (OCR_PDFA, EXCEL, SANEAMENTO, AI_TRANSCRIPTION)"
        TEXT status "NOT NULL (PENDING, RUNNING, COMPLETED, FAILED, CANCELLED)"
        INTEGER total_pages "NOT NULL (total a processar no lote)"
        INTEGER processed_pages "DEFAULT 0 (páginas concluídas)"
        INTEGER checkpoint_page "DEFAULT 0 (último checkpoint gravado)"
        TEXT error_details "DEFAULT NULL (detalhes em caso de erro)"
        TEXT started_at "NOT NULL (ISO-8601 UTC)"
        TEXT completed_at "DEFAULT NULL (ISO-8601 UTC)"
    }

    table_grids {
        INTEGER id PK "AUTOINCREMENT"
        INTEGER page_id FK "REFERENCES pages(id) ON DELETE CASCADE"
        INTEGER table_index "NOT NULL (índice da tabela na folha)"
        INTEGER row_count "NOT NULL (número de linhas)"
        INTEGER col_count "NOT NULL (número de colunas)"
        TEXT bbox_coords "NOT NULL (x0, y0, x1, y1 da grade)"
    }

    table_cells {
        INTEGER id PK "AUTOINCREMENT"
        INTEGER grid_id FK "REFERENCES table_grids(id) ON DELETE CASCADE"
        INTEGER row_idx "NOT NULL (índice da linha 0-based)"
        INTEGER col_idx "NOT NULL (índice da coluna 0-based)"
        INTEGER rowspan "DEFAULT 1 (extensão de linhas mescladas)"
        INTEGER colspan "DEFAULT 1 (extensão de colunas mescladas)"
        TEXT raw_text "NOT NULL (texto extraído)"
        REAL numeric_value "DEFAULT NULL (valor float IEEE-754 puro)"
        TEXT number_format "DEFAULT NULL (formato contábil sugerido)"
    }

    ner_entities {
        INTEGER id PK "AUTOINCREMENT"
        INTEGER page_id FK "REFERENCES pages(id) ON DELETE CASCADE"
        TEXT entity_type "NOT NULL (CPF, CNPJ, VALOR_BRL, DATA)"
        TEXT raw_value "NOT NULL (valor como impresso no documento)"
        TEXT normalized_value "NOT NULL (valor limpo e formatado)"
        INTEGER is_valid_mod11 "DEFAULT 0 (booleano validação matemática)"
        TEXT bbox_coords "NOT NULL (coordenadas de destaque na folha)"
    }

    prompt_rules {
        INTEGER id PK "AUTOINCREMENT"
        TEXT code "NOT NULL, UNIQUE (identificador mnemônico)"
        TEXT title "NOT NULL (título da regra institucional)"
        TEXT description "NOT NULL (orientação técnica para a IA)"
        TEXT system_prompt "NOT NULL (instrução formal injetada)"
        INTEGER is_builtin "DEFAULT 1 (1=regra padrão CGM, 0=custom)"
        INTEGER is_active "DEFAULT 1 (booleano seleção padrão)"
    }

    audit_logs {
        INTEGER id PK "AUTOINCREMENT"
        INTEGER job_id FK "REFERENCES jobs(id) ON DELETE SET NULL"
        TEXT action "NOT NULL (tipo da ação executada)"
        TEXT file_name "NOT NULL (nome do arquivo processado)"
        TEXT file_hash "NOT NULL (hash SHA-256 do arquivo)"
        INTEGER pages_affected "NOT NULL (número de páginas impactadas)"
        INTEGER duration_ms "NOT NULL (tempo total de processamento)"
        TEXT status "NOT NULL (SUCCESS, ERROR, CANCELLED)"
        TEXT details "DEFAULT '' (informações técnicas adicionais)"
        TEXT timestamp "NOT NULL (ISO-8601 UTC)"
    }
```

### 8.2 Dicionário de Modelos e Tabelas

#### `sessions` — Sessões de Documentos
Representa cada documento aberto no AuditPDF. Garante rastreabilidade através do hash criptográfico SHA-256 do arquivo original antes de qualquer edição.

#### `pages` — Metadados Estruturais de Páginas
Mantém o estado de cada folha do processo (rotação ativa, se é branca, se foi excluída no grid e o caminho de sua miniatura em baixa resolução).

#### `jobs` — Controle de Lotes e Processamentos
Gerencia tarefas assíncronas em execução, registrando o progresso incremental e o ponto do último checkpoint para permitir recuperação.

#### `table_grids` e `table_cells` — Estruturas Morfológicas de Tabelas
Armazena a geometria das grades identificadas pelo OpenCV e as células correspondentes, persistindo tanto a representação textual quanto o número puramente decimal (`REAL`).

#### `ner_entities` — Entidades Identificadas da Auditoria
Guarda todas as ocorrências de identificadores fiscais (com o flag de aprovação pelo Módulo 11) e valores financeiros vinculados às coordenadas da página para permitir a função de *highlight*.

#### `prompt_rules` — Repositório de Diretrizes de IA
Mantém as 8 regras institucionais concebidas no projeto *OCR-IA* e permite aos auditores cadastrar novas diretrizes de engenharia de prompts.

#### `audit_logs` — Trilha de Auditoria Imutável Local (RNF06)
Registro estritamente sequencial (*append-only*) de todas as operações sensíveis concluídas no sistema, contendo carimbo temporal e hash documental para respaldar a fé pública dos trabalhos de auditoria.

### 8.3 Índices de Otimização e Pragmas SQLite

```sql
-- Configuração de Pragmas de Alto Rendimento no SQLite Local
PRAGMA journal_mode = WAL;          -- Leituras e escritas concorrentes sem bloqueio
PRAGMA synchronous = NORMAL;         -- Durabilidade otimizada para WAL em disco local
PRAGMA foreign_keys = ON;            -- Garantia estrita de integridade referencial
PRAGMA temp_store = MEMORY;          -- Estruturas temporárias em RAM
PRAGMA cache_size = -32000;          -- Cache de 32 MB de RAM dedicado ao SQLite

-- Índices de Consulta Rápida
CREATE INDEX idx_pages_session_id ON pages(session_id);
CREATE INDEX idx_pages_number ON pages(session_id, page_number);
CREATE INDEX idx_jobs_session ON jobs(session_id);
CREATE INDEX idx_jobs_status ON jobs(status);
CREATE INDEX idx_ner_page_id ON ner_entities(page_id);
CREATE INDEX idx_ner_type ON ner_entities(entity_type);
CREATE INDEX idx_audit_logs_timestamp ON audit_logs(timestamp);
CREATE INDEX idx_audit_logs_hash ON audit_logs(file_hash);
```

### 8.4 Estrutura de Checkpoint JSON para Recuperação de Falhas

Para garantir o requisito **RNF05 (Tolerância a Falhas)** sem gerar sobrecarga no banco relacional durante o processamento de lotes pesados, o sistema grava incrementalmente a cada 20 páginas um arquivo de checkpoint rápido (`.audit_job/checkpoint.json`):

```json
{
  "checkpoint_version": "1.0",
  "job_id": 42,
  "session_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "total_pages": 342,
  "last_completed_page": 100,
  "batch_size": 50,
  "output_partial_file": "C:\\Users\\Auditor\\AppData\\Local\\Temp\\AuditPDF_part_100.pdf",
  "timestamp_utc": "2026-10-09T13:45:10Z"
}
```

Ao iniciar o aplicativo ou carregar um arquivo previamente interrompido, o sistema detecta a assinatura do checkpoint e oferece o diálogo: *"Identificado processamento anterior interrompido na página 100 de 342. Deseja retomar a partir deste ponto?"*.

### 8.5 Dados de Carga Inicial (Seed): As 8 Regras Institucionais da CGM-Rio

O banco de dados é inicializado automaticamente com as 8 regras fundamentais validadas pela equipe da ADG no projeto *OCR-IA*:

| # | Código | Título da Diretriz | Finalidade Técnica na Transcrição |
|---|---|---|---|
| 1 | `KEEP_LAYOUT` | Preservar Layout de Tabelas | Obriga a IA a respeitar rigorosamente o alinhamento visual de colunas e dados contábeis. |
| 2 | `STRIP_HEADERS` | Ignorar Cabeçalhos e Rodapés | Remove repetições desnecessárias de brasões, numeração de páginas e cabeçalhos de processos. |
| 3 | `TRANSCRIBE_HAND` | Transcrever Manuscritos e Selos | Força o modelo de visão a decifrar anotações marginais feitas à caneta e despachos manuais. |
| 4 | `ASCII_DIAGRAMS` | Converter Fluxos em ASCII | Transcreve organogramas e diagramas processuais para representação textual limpa em caixas ASCII. |
| 5 | `FIX_PUNCTUATION` | Normalizar Pontuação e Quebras | Corrige quebras de linha artificiais geradas pela margem estreita de autos digitalizados. |
| 6 | `HIGHLIGHT_SIGNS` | Mapear Assinaturas e Carimbos | Identifica a presença de carimbos de órgãos municipais e assinaturas de fiscais de contrato. |
| 7 | `STANDARDIZE_CURR`| Padronização de Moeda | Unifica a grafia de valores monetários para o formato oficial brasileiro (`R$ 1.234,56`). |
| 8 | `CONSOLIDATE_MD` | Consolidação Estruturada | Gera marcações de títulos (H1, H2, H3) coerentes com a hierarquia dos autos do processo. |

---

## 9. Arquitetura de Segurança

### 9.1 Visão Geral da Segurança em Profundidade

O modelo de segurança do AuditPDF adota o conceito de **Defesa em Profundidade (*Defense in Depth*)** ajustado para um aplicativo cliente *desktop*:

```mermaid
flowchart TB
    subgraph Layer1["Camada 1 — Isolamento de Rede e Perímetro"]
        NoSockets["Bloqueio Absoluto de Sockets de Rede (Zero Telemetria)"]
        NoCloud["Proibição de APIs Externas (100% On-Premise)"]
    end

    subgraph Layer2["Camada 2 — Sistema Operacional e Execução"]
        NoAdmin["Execução sem Privilégios de Administrador (Standard User)"]
        IsolatedSandbox["Operação em Diretório de Usuário (%APPDATA% / Temp)"]
        CleanExit["Exclusão Automática de Buffers e Arquivos Temporários ao Sair"]
    end

    subgraph Layer3["Camada 3 — Aplicação e Validações"]
        PathSanitizer["Sanitização Estrita de Caminhos de Arquivo (Anti-Path Traversal)"]
        PDFDecompressionBomb["Proteção contra PDF Decompression Bombs"]
        Mod11Validation["Validador Algorítmico Módulo 11 (LGPD / Proteção CPF/CNPJ)"]
    end

    subgraph Layer4["Camada 4 — Dados e Integridade"]
        ImmutableAudit["Trilha de Auditoria Imutável (SQLite Local Append-Only)"]
        FileHasher["Validação de Integridade por Hash Criptográfico SHA-256"]
    end

    Layer1 --> Layer2 --> Layer3 --> Layer4
```

### 9.2 Isolamento de Rede e Prevenção de Exfiltração de Dados

- **Zero Sockets / Zero Telemetria:** O software não instancia bibliotecas que realizem conexões de rede (`urllib`, `requests`, sockets TCP/UDP brutos). Não há envio de métricas de uso para a internet.
- **Conformidade Estrita com a LGPD (Lei nº 13.709/2018):** Como nenhum documento deixa a estação de trabalho do auditor, o AuditPDF elimina por completo a possibilidade de vazamento de dados fiscais ou pessoais em servidores de terceiros no exterior.

### 9.3 Conformidade com a LGPD e Detecção de Dados Pessoais

O módulo **AuditNER** emprega expressões regulares associadas à checagem algorítmica matemática do **Módulo 11 da Receita Federal**:
- Identifica números de CPF e CNPJ expostos em notas fiscais e relatórios.
- Permite ao auditor aplicar **tarjamento digital (*redaction*)** definitivo na camada visual e na camada de OCR antes de disponibilizar o processo para acesso público ou Lei de Acesso à Informação (LAI).

### 9.4 Sanitização e Proteção contra Vulnerabilidades Locais

| Vetor de Risco | Medida de Mitigação Implementada no AuditPDF |
|---|---|
| **Path Traversal / Sobregravação Indesejada** | Todos os caminhos de saída são normalizados via `os.path.abspath()` e validados contra diretórios permitidos, impedindo a sobregravação de binários do sistema operacional. |
| **PDF Decompression Bomb (Ataque de Negação de Serviço Local)** | Limite estrito de alocação de memória na descompressão de fluxos do MuPDF; se um arquivo expandido ultrapassar 1,5 GB, o streaming interrompe a página com aviso seguro ao usuário. |
| **Injeção de Comandos em Subprocessos** | **Eliminação de subprocessos CLI.** Todas as chamadas para Tesseract e MuPDF são realizadas por vinculação C direta (*C-Bindings*), eliminando a vulnerabilidade fatal do *Fiel Conversor*. |
| **Vazamento em Arquivos Temporários** | Todo arquivo temporário gerado durante o processamento em lotes é criado sob contexto seguro (`tempfile.TemporaryDirectory`) e destruído automaticamente via manipulador de encerramento (*graceful shutdown*). |

---

## 10. Requisitos de Infraestrutura

### 10.1 Diagrama de Implantação Desktop

```mermaid
flowchart TD
    subgraph UserMachine["Estação de Trabalho do Usuário (Windows 10 / 11 x64)"]
        direction TB
        
        subgraph AppDir["Diretório Portátil da Aplicação (C:\Users\Auditor\AuditPDF\)"]
            Exe["AuditPDF.exe (Executável Standalone PyInstaller)"]
            subgraph InternalLibs["_internal/"]
                PyRuntime["Python 3.12 Runtime Embarcado"]
                QtDlls["Qt6 / PySide6 DLLs"]
                NativeDlls["libmupdf.dll | libtesseract.dll | opencv.dll"]
                TessData["tessdata/ (por.traineddata)"]
            end
            subgraph ModelsDir["models/"]
                GGUFModel["qwen2.5-vl-3b-q4_k_m.gguf (Modelo VLM Local ~1,4 GB)"]
            end
        end

        subgraph UserProfile["Perfil do Usuário (%APPDATA%\CGM-Rio\AuditPDF\)"]
            ConfigFile["settings.json (Preferências de Interface e Temas)"]
            DBLocal[("auditpdf_workspace.db (SQLite WAL Mode)")]
        end

        subgraph UserTemp["Diretório Temporário (%LOCALAPPDATA%\Temp\AuditPDF\)"]
            Checkpoints[".audit_job/checkpoint.json"]
            ThumbnailsCache["Cache de Miniaturas (72 DPI)"]
        end
    end

    Exe --> InternalLibs
    Exe --> ModelsDir
    Exe <--> UserProfile
    Exe <--> UserTemp
```

### 10.2 Requisitos de Software

| Componente | Requisito Mínimo | Requisito Recomendado |
|---|---|---|
| **Sistema Operacional** | Windows 10 (64-bit, versão 1909 ou superior) | Windows 11 (64-bit, versão 22H2 ou superior) |
| **Arquitetura de CPU** | x86_64 com suporte a instruções SSE4.2 | x86_64 com suporte a instruções AVX2 / AVX-512 |
| **Dependências do SO** | Microsoft Visual C++ 2015–2022 Redistributable (x64) | Já incluso no pacote empacotado via PyInstaller |
| **Privilégios de Acesso** | **Usuário Padrão (Sem privilégios de Administrador / Sem UAC)** | Não requer nenhuma permissão elevada |

### 10.3 Requisitos de Hardware

| Recurso | Mínimo Suportado | Configuração Recomendada | Justificativa Técnica |
|---|---|---|---|
| **Processador (CPU)** | Intel Core i3 / AMD Ryzen 3 (4 núcleos) | Intel Core i5/i7 / AMD Ryzen 5/7 (6+ núcleos) | Tesseract e MuPDF escalam proporcionalmente à quantidade de núcleos de processamento. |
| **Memória RAM** | 4 GB física | 8 GB a 16 GB física | O AuditPDF consome **entre 350 MB e 600 MB** em Tier 1 e **~1,6 GB** com VLM ativo, operando com folga dentro do teto institucional. |
| **Armazenamento (Disco)** | 3,0 GB de espaço livre | 10,0 GB de espaço livre (SSD) | 1,8 GB para a aplicação e modelo VLM + margem para arquivos temporários de processos volumosos. |
| **Placa de Vídeo (GPU)** | Não necessária (100% de execução em CPU) | Opcional (NVIDIA GeForce com suporte CUDA/Vulkan) | Caso presente, o `llama-cpp` acelera a inferência do VLM; sua ausência não impede o uso. |

### 10.4 Empacotamento e Distribuição Standalone

- **Tecnologia de Build:** O AuditPDF é compilado através do **PyInstaller** em modo pasta única portátil (*onedir*) ou instalador silencioso para o diretório do usuário:
  - Não requer instalação no diretório `C:\Program Files\`.
  - Não grava chaves no Registro do Windows que exijam elevação administrativa.
  - Pode ser executado diretamente a partir de um pen drive corporativo homologado ou da pasta `Downloads` do auditor.
- **Tamanho Final do Pacote:**
  - Binário base (Tier 1 completo): **~320 MB**.
  - Pacote unificado com IA local (incluindo modelo Qwen2.5-VL 3B quantizado): **~1,75 GB** (redução de mais de 86% em relação aos 13 GB do *OCR-IA*).

---

## 11. Requisitos Não Funcionais

### 11.1 Performance

- **Streaming em Lotes de 50 Páginas:** Impede o carregamento simultâneo de processos de 5.000 páginas na memória, mantendo a taxa de consumo de RAM constante do início ao fim da tarefa.
- **Renderização Rápida de Miniaturas:** Carregamento de visualização de páginas em 72 DPI utilizando o motor vetorial MuPDF C-API em menos de 15 milissegundos por página.
- **Manipulação Estrutural sem Recompressão:** Fusão (*merge*) e divisão (*split*) de processos de 1.000 folhas concluídas em menos de 1,5 segundo, preservando as matrizes de imagem originais.

### 11.2 Escalabilidade Volumétrica

| Categoria de Volume | Intervalo de Folhas | Comportamento Arquitetural do AuditPDF |
|---|---|---|
| **Pequeno Porte** | 1 a 50 páginas | Processado integralmente em lote único na memória; geração de PDF/A em menos de 30 segundos. |
| **Médio Porte (Típico)** | 51 a 500 páginas | Fracionado em lotes sucessivos de 50 páginas; memória estabilizada em 450 MB; gravação de checkpoints. |
| **Grande Porte (Autos SEI)**| 501 a 5.000 páginas | Streaming contínuo; liberação periódica de memória a cada lote; tempo linear proporcional ao hardware. |

### 11.3 Confiabilidade e Tolerância a Falhas

- **Checkpoints Incrementais:** Se ocorrer queda de energia ou fechamento forçado da máquina, o progresso acumulado até o último lote concluído é preservado sem corrupção do documento original.
- **Tratamento de Exceções Global:** Interceptação centralizada de falhas em workers de background (`QRunnable`), impedindo o encerramento anômalo (*crash*) da interface gráfica.

### 11.4 Ergonomia e Acessibilidade

- **Conformidade WCAG 2.1 AA:** Relação de contraste de cores de no mínimo 4,5:1 em todos os textos da interface.
- **Atalhos Rápidos de Teclado:**
  - `Ctrl + O`: Abrir documento PDF.
  - `Ctrl + S`: Salvar documento em edição.
  - `Ctrl + P`: Iniciar geração de PDF/A pesquisável.
  - `Ctrl + E`: Iniciar extração tabular para Excel.
  - `R`: Rotacionar folha selecionada em 90° no sentido horário.
  - `Delete`: Marcar folha selecionada para exclusão.
  - `Espaço`: Visualizar folha em tela cheia (Zoom rápido).

---

## 12. Estratégia de Transição e Implementação

### 12.1 Fases do Cronograma Institucional (Plano de Ação CGM-Rio 2026)

```mermaid
flowchart LR
    E4["Etapa 4: SAD e Arquitetura<br/>(25/09 a 09/10/2026)<br/>[CONCLUÍDA]"]
    E5["Etapa 5: Engenharia de Dataset<br/>(09/10 a 16/10/2026)"]
    E6["Etapa 6: Desenvolvimento MVP<br/>(16/10 a 16/11/2026)"]
    E7_12["Etapas 7 a 12: Homologação e Deploy<br/>(16/11 a 23/12/2026)"]

    E4 --> E5 --> E6 --> E7_12
```

### 12.2 Detalhamento das Etapas e Entregáveis

| Etapa | Período | Responsáveis | Entregáveis e Marcos |
|---|---|---|---|
| **Etapa 4: SAD e Arquitetura** | 25/09 a 09/10/2026 | ADG / AUDSIS | Entrega e homologação deste Documento de Arquitetura de Software (SAD v1.0). |
| **Etapa 5: Engenharia de Dataset** | 09/10 a 16/10/2026 | ADG / 1ª a 4ª CAD | Curadoria de 10 processos reais anonimizados com tabelas complexas, carimbos e notas fiscais para calibração. |
| **Etapa 6: Desenvolvimento do MVP** | 16/10 a 16/11/2026 | Equipe de Dev ADG | Implementação da GUI PySide6 (Design System Stirling), motor PyMuPDF, OCR Tesseract e extrator para Excel. |
| **Etapa 7: Testes e Calibração** | 16/11 a 27/11/2026 | ADG / CODESP | Validação de acurácia numérica nas tabelas e testes de estresse em autos de 5.000 páginas. |
| **Etapa 8 a 10: UAT e Capacitação** | 27/11 a 11/12/2026 | Auditores Finais | Testes de aceitação com auditores da 1ª a 4ª CAD e elaboração do Guia Prático de Utilização. |
| **Etapa 11 e 12: Homologação e Deploy** | 11/12 a 23/12/2026 | Auditor-Geral / SUBAC | Homologação final, geração dos executáveis assinados e distribuição oficial na CGM-Rio (**23/12/2026**). |

---

## 13. Riscos e Mitigações

| # | Risco Identificado | Prob. | Imp. | Estratégia de Mitigação Arquitetural |
|---|---|:---:|:---:|---|
| **R1** | **Esgotamento de Memória RAM em autos > 1.000 páginas** | Média | Alto | Arquitetura de streaming em lotes rígidos de 50 páginas com acionamento forçado do `gc.collect()` após cada lote, mantendo a RAM abaixo de 600 MB. |
| **R2** | **Algarismos numéricos trocados em tabelas contábeis** | Média | Crítico | Aplicação de máscaras de caracteres numéricos restritos (`tessedit_char_whitelist=0123456789,.-R$ `) nas áreas tabulares para impedir confusão entre dígitos e letras (ex.: '0' por 'O'). |
| **R3** | **Bloqueio por políticas de segurança institucional (Antivírus / EDR)** | Baixa | Alto | Submissão antecipada do binário compilado pelo PyInstaller à equipe de segurança da informação da Prefeitura para validação de assinatura e liberação de falso-positivo. |
| **R4** | **Perda de trabalho por fechamento inesperado do aplicativo** | Baixa | Médio | Gravação de checkpoint JSON incremental a cada 20 páginas processadas, permitindo recuperação instantânea a partir do ponto de corte. |
| **R5** | **Lentidão excessiva do modelo VLM em estações sem GPU** | Média | Médio | Manter a IA como ferramenta sob demanda (Tier 2); executar 95% das tarefas no pipeline determinístico C/C++ ultrarrápido (Tier 1). |
| **R6** | **Incompatibilidade com versões antigas do Windows** | Baixa | Alto | Compilação com suporte explícito a Windows 10 (Build 1909+) com bibliotecas de runtime dinâmicas C++ embutidas no pacote portátil. |
| **R7** | **Corrupção da camada visual do PDF original** | Muito Baixa | Crítico | Uso de modo de preservação direta de imagens (*lossless stream preservation*) no MuPDF, gerando o PDF pesquisável com injeção apenas de camada de texto invisível sobreposta. |
| **R8** | **Tabelas contábeis sem linhas de grade (Stream Tables)** | Média | Médio | Algoritmo alternativo baseado em análise de projeção de espaçamento horizontal e vertical de blocos de texto quando a segmentação morfológica não identificar retângulos fechados. |

---

## 14. Apêndices

### Apêndice A — Estrutura Completa de Diretórios do Código-Fonte

```
AuditPDF/
├── main.py
├── pyproject.toml
├── resources/
│   ├── icons/
│   ├── styles/
│   └── branding/
├── models/
│   └── qwen2.5-vl-3b-q4_k_m.gguf
├── src/
│   ├── config/
│   │   ├── settings.py
│   │   └── constants.py
│   ├── core/
│   │   ├── job_controller.py
│   │   ├── chunk_streamer.py
│   │   ├── checkpoint_manager.py
│   │   ├── memory_governor.py
│   │   └── thread_pool.py
│   ├── engines/
│   │   ├── pdf_structural.py
│   │   ├── ocr_engine.py
│   │   ├── table_extractor.py
│   │   ├── excel_exporter.py
│   │   ├── audit_ner.py
│   │   └── local_ai_engine.py
│   ├── db/
│   │   ├── connection.py
│   │   ├── schema.py
│   │   └── repository.py
│   ├── ui/
│   │   ├── main_window.py
│   │   ├── components/
│   │   ├── drawers/
│   │   └── utils/
│   └── utils/
└── tests/
```

### Apêndice B — Catálogo das 8 Regras Corporativas de IA

As 8 diretrizes desenvolvidas no projeto *OCR-IA* e incorporadas como regras nativas do repositório de prompts do AuditPDF:
1. `KEEP_LAYOUT`: Preservação morfológica de grades, tabelas e cabeçalhos colunares.
2. `STRIP_HEADERS`: Omissão de cabeçalhos institucionais e números de página repetitivos.
3. `TRANSCRIBE_HAND`: Decifração de apontamentos manuscritos e carimbos marginais.
4. `ASCII_DIAGRAMS`: Transcrição de diagramas e organogramas para arte em caixas ASCII.
5. `FIX_PUNCTUATION`: Correção e normalização de quebras de linha e hifenizações.
6. `HIGHLIGHT_SIGNS`: Reconhecimento e demarcação de assinaturas de fiscais de contrato.
7. `STANDARDIZE_CURR`: Padronização de valores para moeda corrente nacional (`R$`).
8. `CONSOLIDATE_MD`: Estruturação em formato Markdown hierárquico (H1 a H3).

### Apêndice C — Áreas e Setores da CGM-Rio Beneficiados

- **ADG:** Auditoria-Geral
- **SUBAC:** Subcontroladoria de Auditoria e Conformidade
- **CODESP:** Coordenação de Auditoria Especializada
- **AUDSIS:** Auditoria de Sistemas
- **1ª CAD:** 1ª Coordenadoria de Auditoria Setorial (Saúde e Assistência Social)
- **2ª CAD:** 2ª Coordenadoria de Auditoria Setorial (Educação, Cultura e Esporte)
- **3ª CAD:** 3ª Coordenadoria de Auditoria Setorial (Obras, Infraestrutura e Conservação)
- **4ª CAD:** 4ª Coordenadoria de Auditoria Setorial (Finanças, Administração e Transportes)

### Apêndice D — Referências Normativas e Legais

| Referência | Descrição / Ementa |
|---|---|
| **Lei nº 13.709/2018 (LGPD)** | Lei Geral de Proteção de Dados Pessoais — impõe salvaguardas rígidas no tratamento de dados pessoais em sistemas públicos. |
| **ISO 19005 (PDF/A)** | Padrão internacional para preservação de documentos eletrônicos a longo prazo. |
| **Ordem de Serviço 184.0.E/2026** | Diretrizes de governança e uso de inteligência artificial na CGM-Rio. |
| **NAG 1000** | Normas de Auditoria Governamental — critérios de fidedignidade e integridade probatória em evidências documentais. |
| **GNU AGPL v3+** | Licença pública sob a qual o código do AuditPDF é disponibilizado institucionalmente. |

---

## 15. Glossário

| Termo / Sigla | Definição Técnica |
|---|---|
| **AuditNER** | *Named Entity Recognition* voltado para Auditoria — módulo algorítmico de detecção de entidades (CPFs, CNPJs, datas e valores) em documentos. |
| **Auto-Deskew** | Correção automatizada de inclinação e desalinhamento angular de páginas digitalizadas tortas. |
| **Blank Page Removal** | Detecção e eliminação algorítmica de folhas em branco ou com ruídos insignificantes em processos digitalizados. |
| **C-API / C-Bindings** | Mecanismo de chamada direta de funções de bibliotecas de baixo nível em C/C++ sem intermediários de linha de comando. |
| **CSPRNG** | *Cryptographically Secure Pseudorandom Number Generator* — gerador de números criptograficamente seguro. |
| **GGUF** | Formato de arquivo binário otimizado para armazenamento e execução rápida de modelos quantizados de IA pelo `llama-cpp`. |
| **Lattice Table Detection** | Método morfológico de detecção de tabelas baseado na identificação de linhas de grade horizontais e verticais explícitas. |
| **llama-cpp** | Motor de inferência de modelos de linguagem e visão em C/C++ de alta eficiência computacional e baixo consumo de memória. |
| **Lossless Stream** | Preservação dos fluxos de dados de imagem originais do PDF sem aplicar nova compressão com perdas (*re-encoding*). |
| **Módulo 11** | Algoritmo matemático oficial da Receita Federal do Brasil para validação dos dígitos verificadores de CPFs e CNPJs. |
| **MuPDF** | Motor de renderização e parsing de arquivos PDF em C de altíssimo desempenho desenvolvido pela Artifex Software. |
| **OCR** | *Optical Character Recognition* — Reconhecimento Óptico de Caracteres para conversão de imagens em texto editável. |
| **On-Premise / Standalone** | Software executado inteiramente na máquina do usuário sem dependência de conexões de nuvem ou servidores remotos. |
| **PDF/A** | Padrão ISO do formato PDF voltado para o arquivamento e indexação de longo prazo de documentos eletrônicos. |
| **PyInstaller** | Ferramenta que empacota aplicações Python e suas dependências dinâmicas em executáveis portáteis para o sistema operacional. |
| **PySide6 (Qt6)** | Conjunto oficial de *bindings* em Python para o framework de interface gráfica Qt 6 mantido pela The Qt Company. |
| **QSS** | *Qt Style Sheets* — Mecanismo de estilização e tematização de componentes visuais do Qt baseado na sintaxe do CSS. |
| **QThreadPool** | Gerenciador nativo do Qt para controle e distribuição assíncrona de tarefas de computação pesada em múltiplas threads. |
| **SEI-Rio** | Sistema Eletrônico de Informações adotado pelo Município do Rio de Janeiro para tramitação de processos administrativos. |
| **Tesseract 5** | Motor de código aberto de reconhecimento óptico de caracteres mantido pela comunidade e pelo Google. |
| **Tier 1 (Determinístico)** | Pipeline de alto rendimento baseado em algoritmos matemáticos e bibliotecas C/C++ para tarefas rotineiras de 100 a 5.000 páginas. |
| **Tier 2 (IA Local)** | Módulo de visão multimodal ativado sob demanda para resolução de casos complexos (manuscritos, notas danificadas e selos). |
| **UAC** | *User Account Control* — Sistema de controle de conta de usuário do Windows para elevação de privilégios administrativos. |
| **VLM** | *Vision-Language Model* — Modelo de inteligência artificial capaz de compreender e transcrever simultaneamente imagens e textos. |
| **WAL Mode** | *Write-Ahead Logging* — Modo de concorrência do SQLite que viabiliza leituras simultâneas sem bloqueio durante gravações. |

---

*Documento de Solução de Arquitetura (SAD v1.0) homologado no âmbito do Plano de Ação 2026 da Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).*
