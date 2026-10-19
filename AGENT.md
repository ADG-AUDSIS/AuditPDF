# AGENT.md — Guia de Implementação Autônoma do Software AuditPDF
## Controladoria Geral do Município do Rio de Janeiro (CGM-Rio)
### Auditoria-Geral (ADG) / Subcontroladoria de Auditoria e Conformidade (SUBAC)

---

## 1. Missão e Princípios Fundamentais

Este documento serve como diretriz técnica absoluta para modelos de linguagem e desenvolvedores responsáveis pela implementação do **AuditPDF**. O objetivo é construir uma solução desktop corporativa *standalone*, unificada e **100% offline**, sem desviar das especificações do **SAD v1.0** e dos **wireframes homologados**.

### 1.1 Mandamentos Arquiteturais Inegociáveis (SAD v1.0)
1. **Soberania de Dados e Zero Rede (RNF01):** Nenhuma requisição HTTP/HTTPS, telemetria, socket remoto ou comunicação externa é permitida. A aplicação opera 100% desconectada.
2. **Teto Rigoroso de Memória RAM (< 2,0 GB) (RNF03 / RF06):** O processamento de processos de 100 a 5.000 páginas deve ser realizado via streaming estrito em lotes de **50 páginas** (`ChunkStreamer`), com acionamento ativo de `gc.collect()` após cada lote (`MemoryGovernor`).
3. **Calculabilidade Imediata no Excel (`=SOMA()`) (RF02 / RNF02):** Toda extração tabular convertida para `.xlsx` deve tratar valores em moeda brasileira (`R$`) e números contábeis como tipo `float` puro IEEE-754 no `openpyxl`. Jamais salve valores numéricos como texto.
4. **Preservação Estrutural Lossless (RF01 / R1):** Manipulações de páginas (merge, split, rotate, crop) não podem recomprimir com perda as imagens originais do PDF. O OCR deve injetar uma camada de texto invisível sobre o documento original (ISO 19005 / PDF/A).
5. **Autonomia e Portabilidade (RNF04):** O sistema deve ser empacotado como binário portátil (*standalone/onedir*) executável no diretório de usuário sem requisição de privilégios de Administrador (`UAC`).
6. **Conformidade Estrita com os Wireframes:** A interface segue rigorosamente o padrão de gaveta lateral (*Drawer Pattern*), o visualizador central com palco A4/grid e as **14 ferramentas documentadas**.

---

## 2. Mapa Estrutural do Repositório

```
AuditPDF/
├── main.py                           # Ponto de entrada: inicialização Qt6, single-instance lock e crash handling
├── pyproject.toml                    # Metadados do projeto e dependências estritas
├── README.md                         # Documentação operacional e manual de build
├── AGENT.md                          # Este guia mestre de implementação
├── resources/                        # Ativos estáticos
│   ├── icons/                        # Ícones SVG (Design System estilo Lucide / Stirling-PDF)
│   ├── styles/                       # Estilos QSS (theme.qss com paleta CGM-Rio)
│   └── branding/                     # Brasão e logotipo oficial da CGM-Rio
├── models/                           # Pesos do modelo VLM local
│   └── qwen2.5-vl-3b-q4_k_m.gguf     # Modelo quantizado para llama-cpp (~1,4 GB)
├── src/
│   ├── __init__.py
│   ├── config/                       # Configurações, diretórios e constantes de hardware
│   │   ├── __init__.py
│   │   ├── constants.py              # Teto de RAM (2048 MB), lote (50), frequências e cores CGM
│   │   └── settings.py               # Singleton de configurações persistentes em settings.json
│   ├── core/                         # Motor de orquestração assíncrono e controle de recursos
│   │   ├── __init__.py
│   │   ├── job_controller.py         # Orquestrador mestre de tarefas e emissão de sinais Qt
│   │   ├── chunk_streamer.py         # Fatiador de páginas em chunks de 50 sem carregar tudo em RAM
│   │   ├── checkpoint_manager.py     # Gravação e leitura atômica de checkpoint JSON a cada 20 pgs
│   │   ├── memory_governor.py        # Monitor de RAM em tempo real (psutil) e disparo de gc
│   │   └── thread_pool.py            # Instância global gerenciada de QThreadPool
│   ├── engines/                      # Motores nativos C/C++ e lógicas de negócio
│   │   ├── __init__.py
│   │   ├── pdf_structural.py         # PyMuPDF: merge, split, rotate, crop, zoom e miniaturas 72 DPI
│   │   ├── ocr_engine.py             # Tesseract 5: OCR pesquisável PDF/A, deskew e remoção de páginas brancas
│   │   ├── table_extractor.py        # OpenCV: detecção morfológica Lattice, spans e fallback Stream
│   │   ├── excel_exporter.py         # openpyxl: formatação BRL nativa, float IEEE-754 e =SOMA()
│   │   ├── audit_ner.py              # Regex + Validador Módulo 11 da Receita Federal (CPF/CNPJ)
│   │   ├── comparator.py             # Comparação visual e estrutural lado a lado de PDFs
│   │   ├── compressor.py             # Compressão segura de documentos para o padrão SEI-Rio
│   │   └── local_ai_engine.py        # llama-cpp: carregamento dinâmico sob demanda do modelo VLM
│   ├── db/                           # Banco relacional local (SQLite em modo WAL)
│   │   ├── __init__.py
│   │   ├── connection.py             # Gerenciamento de conexões com PRAGMAs de alta velocidade
│   │   ├── schema.py                 # Criação DDL de tabelas e índices
│   │   ├── seed.py                   # Carga inicial das 8 regras institucionais de IA
│   │   └── repository.py             # Operações de CRUD para sessões, jobs, NER e audit_logs
│   ├── ui/                           # Camada gráfica PySide6 (Qt6)
│   │   ├── __init__.py
│   │   ├── main_window.py            # Shell da aplicação: layout em 4 colunas unificado
│   │   ├── components/               # Widgets e componentes reutilizáveis
│   │   │   ├── nav_rail.py           # Coluna 1: Trilho lateral de ícones de navegação (60px)
│   │   │   ├── library_sidebar.py    # Coluna 2: Biblioteca de arquivos aberta/recente (250px)
│   │   │   ├── stage_viewport.py     # Coluna 3: Palco central (Empty Stage / Viewer Stage / Grid)
│   │   │   ├── a4_viewer.py          # Renderizador da prancha A4 com zoom e overlays
│   │   │   ├── page_grid.py          # Grid virtualizado de miniaturas com drag-and-drop
│   │   │   ├── progress_modal.py     # Diálogo de telemetria, progresso e cancelamento seguro
│   │   │   ├── help_modal.py         # Modal de Documentação, Atalhos de Teclado e Suporte CGM
│   │   │   └── toast.py              # Toast notification flutuante
│   │   └── drawers/                  # Coluna 4: Gaveta Lateral Direita (360px - Drawer Pattern)
│   │       ├── drawer_manager.py     # Controlador de slide-out (Catálogo) e slide-in (Detalhes)
│   │       ├── drawer_catalogue.py   # Lista agrupada das 14 ferramentas com busca
│   │       ├── ocr_drawer.py         # Painel de parâmetros de OCR e conformidade PDF/A
│   │       ├── tables_drawer.py      # Painel de extração contábil para Excel
│   │       ├── ner_drawer.py         # Painel de navegação de entidades e LGPD
│   │       ├── ai_drawer.py          # Painel de IA local e seleção de prompts
│   │       ├── merge_drawer.py       # Painel de junção de arquivos
│   │       ├── split_drawer.py       # Painel de divisão de volumes
│   │       ├── rotate_drawer.py      # Painel de rotação em lote
│   │       ├── compress_drawer.py    # Painel de compressão para SEI
│   │       ├── redact_drawer.py      # Painel de tarjamento digital definitivo
│   │       ├── crop_drawer.py        # Painel de recorte de margens
│   │       ├── compare_drawer.py     # Painel de comparação de versões
│   │       ├── convert_drawer.py     # Painel de conversão de formatos
│   │       ├── remove_pages_drawer.py# Painel de descarte de folhas
│   │       └── visual_adjust_drawer.py# Painel de otimização gráfica de contraste/ruído
│   └── utils/                        # Utilitários de sistema
│       ├── __init__.py
│       ├── formatters.py             # Formatação de moedas brasileiras, CPFs e máscaras
│       ├── hasher.py                 # Hashing SHA-256 de integridade documental
│       ├── image_helpers.py          # Conversão QPixmap/QImage para buffers OpenCV/MuPDF
│       └── system_info.py            # Inspeção de recursos de hardware locais
└── tests/                            # Bateria completa de testes automatizados
    ├── test_pdf_structural.py        # Testes de operações estruturais lossless
    ├── test_table_accuracy.py        # Testes de tipagem float e compatibilidade =SOMA()
    ├── test_ner_modulo11.py          # Testes de validação matemática de CPF/CNPJ
    ├── test_memory_limits.py         # Teste de estresse com 1.000 páginas sob 2,0 GB RAM
    └── test_wireframes_suite.py      # Teste de aderência e integridade dos wireframes
```

---

## 3. Especificações Detalhadas de UI/UX (Conforme Wireframes)

A interface deve seguir com rigor os wireframes aprovados (`docs/wireframes/wireframes.html`).

### 3.1 Design System & Cores Institucionais CGM-Rio
- **Navy Principal:** `#293241` (Cabeçalhos, botões primários, texto de destaque)
- **Navy Hover:** `#1e2530`
- **Azul Secundário:** `#3d5a80` (Acentos, botões secundários, foco)
- **Azul Claro:** `#aab9cf` (Bordas ativas e seleções suaves)
- **Laranja Institucional:** `#fc814a` (Badges de versão, destaque de ferramentas ativas)
- **Verde Sucesso:** `#7dcd85` (Status de documentos prontos, tags de valores)
- **Amarelo Alerta:** `#d6c841` (Avisos de páginas em branco / ruídos)
- **Fundo da Interface:** `#f8fafc` / `#f1f5f9`
- **Bordas dos Controles:** `#e2e8f0` (Borda padrão), `#cbd5e1` (Hover)
- **Tipografia:** `Barlow Semi Condensed`, com fallback para `Segoe UI`, `-apple-system`, `sans-serif`.

### 3.2 As 4 Colunas da Interface Unificada
1. **Coluna 1 — Trilho de Ícones Esquerdo (`nav_rail.py` - largura fixa: 60px):**
   - Topo: Ícone estilizado do brasão/logo da CGM-Rio (`nav-logo-icon`).
   - Itens de navegação: Home/Dashboard, Documento Aberto, Histórico de Auditoria, Configurações.
   - Base: Versão do sistema (`badge-version-tag`).
2. **Coluna 2 — Biblioteca Lateral (`library_sidebar.py` - largura: 250px retrátil):**
   - Cabeçalho com título `AuditPDF` e botão de recolher/expandir (`toggleLibrarySidebar`).
   - Seção "Processos em Análise" com lista dos arquivos abertos e metadados (páginas, MB).
   - Destaque do arquivo ativo com borda azul e fundo contrastante.
3. **Coluna 3 — Palco Central de Documentos (`stage_viewport.py`):**
   - **Barra Superior de Busca:** Campo de busca global com atalho visual `Ctrl+K`.
   - **Visão 1 — Empty Stage (Sem documento carregado):**
     - Brasão e título AuditPDF centrais;
     - Dropzone dashed expansiva para arrastar e soltar PDFs ou imagens;
     - Grid de 4 cartões de atalho rápido (OCR, Extrair Tabelas, Juntar PDFs, IA Local).
   - **Visão 2 — Viewer Stage (Com documento carregado):**
     - Toolbar superior centralizada (largura máxima 800px):
       - Metadados do arquivo e badge de status verde;
       - Botões quadrados padronizados de **32x32px** (`viewer-btn-icon`) para paginação anterior/próxima (`<` e `>`), contador de página e zoom (`- 100% +`);
       - Divisores verticais (`viewer-divider`);
       - Botão de descarte seguro (`viewer-btn-danger`).
     - Prancha de Documento A4 (`a4-document-stage`): Renderização em alta definição da folha atual, com capacidade de exibir caixas de destaque de tabela (*highlight-table*), tags visuais de entidades AuditNER (`CPF`, `CNPJ`, `VALOR`, `DATA`) e caixas de tarjamento (*redaction overlay*).
   - **Visão 3 — Workspace do Grid de Páginas (`page_grid.py`):**
     - Grade interativa de miniaturas virtuais em 72 DPI com drag-and-drop para reorganização visual;
     - Botões contextuais em cada miniatura: girar 90°, excluir e ampliar.
4. **Coluna 4 — Gaveta Lateral Direita (`drawers/` - largura fixa: 360px):**
   - Implementa o **Drawer Pattern** com transição deslizante:
     - **Painel A — Catálogo de Ferramentas (`drawer_catalogue.py`):**
       - Cabeçalho com indicador de hardware: `Sistema 100% Offline (Pronto)` e medidor de RAM;
       - Campo de busca instantânea para filtrar ferramentas;
       - Lista agrupada das **14 ferramentas oficiais**:
         - *Recomendado:* `ocr`, `tables`, `auditner`, `local-ai`;
         - *Edição de Documentos:* `merge`, `compare`, `compress`, `convert`;
         - *Edição de PDF:* `crop`, `rotate`, `split`, `redact`, `remove-pages`, `visual-adjust`.
     - **Painel B — Gaveta de Detalhes da Ferramenta (`drawer_details.py`):**
       - Barra superior com botão `[← Todas as Ferramentas]` para retorno imediato ao catálogo;
       - Cabeçalho da ferramenta com ícone gradiente, categoria, título e descrição funcional;
       - Corpo rolável com as opções específicas da ferramenta;
       - Rodapé fixo com botão primário largo `[▶ Executar Tarefa]` e atalho para redefinir parâmetros.

---

## 4. As 14 Ferramentas Oficiais e Suas Regras de Negócio

| ID | Nome | Categoria | Entrada / Opções | Motor Responsável | Saída Esperada |
|---|---|---|---|---|---|
| `ocr` | Processamento de OCR | Recomendado | Idioma (Português/Inglês), Forçar OCR (ignorar texto prévio), Perfil PDF/A (PDF/A-1b, PDF/A-2b), Pré-limpeza (auto-deskew) | `ocr_engine.py` (Tesseract 5 + OpenCV) | PDF pesquisável com camada invisível mantendo imagem 100% íntegra |
| `tables` | Extrair Tabelas | Recomendado | Detecção morfológica (Lattice/Stream), unir células mescladas, tratamento monetário BRL | `table_extractor.py` + `excel_exporter.py` | Planilha `.xlsx` nativa com tipos `float` IEEE-754 e compatível com `=SOMA()` |
| `auditner` | AuditNER & LGPD | Recomendado | Filtros de busca: CPF (Módulo 11), CNPJ, Valores R$, Datas; ação de highlight e tarjamento | `audit_ner.py` | Relatório de entidades localizadas com coordenadas bbox para marcação |
| `local-ai` | IA Local Especialista | Recomendado | Modelo Qwen2.5-VL 3B, seleção das 8 regras institucionais, prompt customizado | `local_ai_engine.py` (llama-cpp) | Transcrição semântica de manuscritos/carimbos em Markdown |
| `merge` | Juntar PDFs | Edição de Docs | Lista ordenada de arquivos PDF, opção de mesclar tudo ou páginas selecionadas | `pdf_structural.py` (PyMuPDF) | PDF único consolidado sem recompressão |
| `compare` | Comparar | Edição de Docs | Seleção de dois arquivos PDF para análise de diferenças de texto e layout | `comparator.py` | Relatório visual e textual das diferenças lado a lado |
| `compress` | Comprimir | Edição de Docs | Nível de compressão (Leve para SEI, Equilibrada, Máxima), manter legibilidade | `compressor.py` | PDF otimizado com redução volumétrica em MB |
| `convert` | Converter | Edição de Docs | Formato alvo: Word (`.docx`), Texto Puro (`.txt`), Imagens PNG/TIFF | `pdf_structural.py` / `docx` | Arquivo no formato alvo selecionado |
| `crop` | Recortar | Edição de PDF | Ajuste de margens superior/inferior/esquerda/direita em milímetros ou seleção visual | `pdf_structural.py` (PyMuPDF) | PDF com margens retificadas sem perda de conteúdo útil |
| `rotate` | Girar | Edição de PDF | Ângulo (90° horário, 90° anti-horário, 180°), escopo (página atual, selecionadas, todas) | `pdf_structural.py` (PyMuPDF) | PDF com metadados de orientação corrigidos sem recodificar imagens |
| `split` | Dividir | Edição de PDF | Modo de divisão: a cada N páginas, por intervalos (ex: 1-10, 11-50), por marcadores | `pdf_structural.py` (PyMuPDF) | Múltiplos arquivos PDF salvos na pasta indicada |
| `redact` | Tarja LGPD | Edição de PDF | Bboxes selecionadas ou termos sensíveis (CPFs); aplicação de tarja preta definitiva | `pdf_structural.py` (PyMuPDF) | PDF com conteúdo visual e camada de texto eliminados permanentemente |
| `remove-pages` | Remover Páginas | Edição de PDF | Lista de folhas a excluir ou remoção automática de páginas em branco detectadas | `pdf_structural.py` (PyMuPDF) | PDF saneado sem as páginas descartadas |
| `visual-adjust` | Ajuste Visual | Edição de PDF | Correção angular (auto-deskew), ajuste de contraste, binarização adaptativa | `ocr_engine.py` (OpenCV) | PDF com qualidade visual de escaneamento aprimorada |

---

## 5. Diretrizes de Implementação Técnica Passo a Passo

### Etapa 1: Configuração e Persistência Local (SQLite WAL)
- Implementar `src/config/constants.py` com paleta CGM, tamanhos de chunk (`BATCH_SIZE = 50`), teto de RAM (`RAM_HARD_LIMIT_MB = 2048`, `RAM_SOFT_LIMIT_MB = 1500`).
- Implementar `src/db/connection.py` com `PRAGMA journal_mode = WAL; PRAGMA synchronous = NORMAL; PRAGMA cache_size = -32000; PRAGMA foreign_keys = ON;`.
- Implementar `src/db/schema.py` com as tabelas: `sessions`, `pages`, `jobs`, `table_grids`, `table_cells`, `ner_entities`, `prompt_rules`, `audit_logs`.
- Implementar `src/db/seed.py` inserindo as 8 regras institucionais oficiais da CGM-Rio.
- Implementar `src/core/checkpoint_manager.py` para gravar o estado do job em `.audit_job/checkpoint.json` a cada 20 páginas.

### Etapa 2: Motor de Orquestração, Streaming e Memória
- Implementar `src/core/memory_governor.py`:
  - Utilizar `psutil.Process().memory_info().rss` para medir consumo de RAM.
  - Se consumo > `RAM_SOFT_LIMIT_MB`, acionar `gc.collect()`.
  - Se consumo > `RAM_HARD_LIMIT_MB`, suspender o worker temporariamente e forçar liberação de buffers.
- Implementar `src/core/chunk_streamer.py`:
  - Fracionar documentos em geradores que entregam lotes de 50 páginas.
  - Abrir o documento fonte com `fitz.open()`, iterar nas páginas do lote e fechar/liberar explicitamente as referências após processar.
- Implementar `src/core/job_controller.py`:
  - Criar classe `JobWorker(QRunnable)` com `JobSignals` (progresso, métricas, conclusão, cancelamento, erro).
  - Suportar cancelamento seguro: salvar o PDF/planilha com as páginas concluídas até o momento do cancelamento.

### Etapa 3: Motores de Processamento Tier 1
- `src/engines/pdf_structural.py`:
  - Operações de `insert_pdf`, `delete_pages`, `set_page_rotation` diretamente na árvore MuPDF.
  - Renderização de miniaturas: `page.get_pixmap(dpi=72)` convertido para `QImage`/`QPixmap`.
- `src/engines/ocr_engine.py`:
  - Auto-deskew: converter página para matriz OpenCV, calcular ângulo com `HoughLinesP` e rotacionar matriz com `cv2.warpAffine` apenas se ângulo estiver entre ±0,5° e ±45°.
  - Detecção de página em branco: verificar desvio padrão de luminosidade (`std < 5.0`).
  - Geração de PDF/A: usar `pytesseract.image_to_pdf_or_hocr(pixmap, extension='pdf')` e compor o PDF final pesquisável.
- `src/engines/table_extractor.py`:
  - Binarização adaptativa (`cv2.adaptiveThreshold`).
  - Extração de linhas verticais com kernel `(1, scale)` e horizontais com `(scale, 1)`.
  - Identificação de contornos e células (`cv2.findContours`).
  - Detecção de células mescladas checando se a largura/altura da célula engloba múltiplos divisores de grade.
- `src/engines/excel_exporter.py`:
  - Normalizador de moedas: remover `R$`, tratar separadores de milhar (`.`) e decimais (`,`). Se cercado por parênteses `(valor)`, converter para `-valor`.
  - Escrever na célula como número decimal puro: `cell.value = float(num)`.
  - Definir o formato numérico do Excel: `cell.number_format = 'R$ #,##0.00;[Red]-R$ #,##0.00'`.
  - Aplicar `ws.merge_cells(start_row, start_column, end_row, end_column)`.
- `src/engines/audit_ner.py`:
  - Regex para CPF: `r'\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b'`.
  - Validador Módulo 11 da Receita Federal: calcular os dois dígitos verificadores multiplicando pelas sequências ponderadas decrescentes; descartar sequências homogêneas (`111.111.111-11`).
  - Regex para CNPJ com validação de Módulo 11 correspondente.
  - Regex para valores em Reais: `r'R\$\s?[\d\.]+(?:,\d{2})?'`.

### Etapa 4: Motor de IA Tier 2 (llama-cpp Sob Demanda)
- `src/engines/local_ai_engine.py`:
  - Carregar o modelo `qwen2.5-vl-3b-q4_k_m.gguf` somente quando a ação for disparada pelo usuário.
  - Verificar se a máquina possui pelo menos 1,5 GB de RAM física livre antes de inicializar o contexto.
  - Executar inferência multimodal injetando as 8 diretrizes institucionais no prompt de sistema.
  - **Obrigatório:** No encerramento da inferência, chamar destruição de contexto, atribuir `None` ao modelo e disparar `gc.collect()` para descarregar a memória imediatamente.

### Etapa 5: Interface Gráfica PySide6 e Sinais
- Implementar `resources/styles/theme.qss` contendo todas as classes especificadas nos wireframes (`viewer-btn-icon`, `viewer-divider`, `drawer-panel`, `a4-document-stage`, etc.).
- Construir `main_window.py` com `QHBoxLayout` central contendo as 4 colunas desacopladas.
- Conectar a barra de ferramentas do visualizador e o grid de páginas aos sinais do `JobController`.
- Implementar animação suave de deslizamento (`QPropertyAnimation`) para o `drawer_manager.py` ao alternar entre o Catálogo de Ferramentas e os Detalhes da Ferramenta.

---

## 6. Tratamento de Casos Extremos e Otimizações de Desempenho

| Cenário Extremo | Causa / Risco | Solução Arquitetural Obrigatória |
|---|---|---|
| **Processo de 5.000 Páginas** | Esgotamento de RAM (`MemoryError`) | Streaming em blocos de 50 páginas com fechamento explícito do handle do MuPDF a cada bloco e `gc.collect()`. |
| **PDF Decompression Bomb** | Ataque DOS local com expansão em GBs | Verificar no MuPDF a relação de tamanho antes de alocar; abortar páginas que excedam 1,5 GB descompactados. |
| **Páginas Digitalizadas Invertidas (180°)** | OCR falha ou produz caracteres inválidos | Módulo de deskew e Tesseract OSD (Orientation and Script Detection) para rotação automática pré-OCR. |
| **Células Contábeis Mescladas Complexas** | Destruição da formatação da planilha | Algoritmo morfológico de busca de intersecções que mede o span real da célula antes de emitir para o `openpyxl`. |
| **Confusão de Dígitos por Letras ('0' por 'O')** | Erros de cálculo em demonstrativos de despesa | Nas colunas tabulares numéricas, aplicar whitelist estrita de caracteres no Tesseract (`0123456789,.-R$`). |
| **Queda de Energia Durante Lote Longo** | Perda de horas de processamento de autos | Checkpoint JSON salvo a cada 20 folhas; ao reabrir o PDF, o sistema detecta o checkpoint e retoma de onde parou. |
| **Arquivo Bloqueado pelo Windows (NTFS)** | `PermissionError` ao tentar sobrescrever PDF | Gravação sempre em arquivo temporário com substituição atômica via `os.replace` após liberar todas as instâncias `fitz.Document`. |

---

## 7. Melhores Práticas Python & PySide6

1. **Thread-Safety Estrito:** Jamais manipule componentes gráficos do Qt (`QWidget`, `QLabel`, `QProgressBar`) a partir de threads secundárias de processamento. Toda comunicação deve ser feita exclusivamente via sinais (`Signal` / `Slot`).
2. **Gerenciamento de Recursos (RAII / Context Managers):** Utilize blocos `with fitz.open(...) as doc:` para assegurar liberação imediata de descritores de arquivos nativos em C.
3. **Tipagem e Modelos Estritos:** Use *type hints* em todas as assinaturas de funções e modele payloads de dados com `Pydantic` ou `dataclasses`.
4. **Isolamento de Erros:** Todo worker `QRunnable` deve capturar exceções gerais, registrá-las no log local seguro e emitir o sinal `error.emit(titulo, detalhes)`, evitando crashes inesperados do processo Qt.
5. **Virtualização de Texturas:** No grid de miniaturas, apenas as páginas visíveis na janela do usuário devem manter pixmaps em RAM; as demais devem ser recarregadas sob demanda ou destruídas.

---

## 8. Verificação e Testes de Aceite

O software deve ser homologado com a execução dos seguintes testes:

1. **`tests/test_pdf_structural.py`:**
   - Valida que merge, split, rotate e crop não alteram a resolução nem recomprimem imagens originais.
2. **`tests/test_table_accuracy.py`:**
   - Extrai tabela contábil de teste e valida por asserção que todas as células financeiras são do tipo `float` e que a fórmula `=SOMA()` do Excel retorna o somatório exato.
3. **`tests/test_ner_modulo11.py`:**
   - Submete uma lista de 50 CPFs e CNPJs válidos e 50 inválidos, verificando taxa de 100% de precisão na validação matemática do Módulo 11.
4. **`tests/test_memory_limits.py`:**
   - Executa streaming contínuo em documento sintético de 1.000 páginas monitorando o RSS do processo; o teste falha se a RAM ultrapassar 2.048 MB em qualquer instante.
5. **`test_wireframes_suite.py`:**
   - Garante a presença, integridade de IDs, gatilhos de clique e ausência de elementos redundantes em conformidade com as 14 ferramentas dos wireframes.

---
*Este guia estabelece o padrão de engenharia corporativa do AuditPDF para a CGM-Rio. Qualquer modificação que comprometa o isolamento 100% offline ou o teto de 2,0 GB de RAM é terminantemente proibida.*
