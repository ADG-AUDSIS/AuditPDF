---
product: AuditPDF
framework: PySide6 (Qt6 Widgets + QSS)
source_of_truth:
  tokens: src/ui/theme.py
  stylesheet: resources/styles/theme.qss
  icons: src/ui/components/icon_provider.py
tokens:
  palette:
    amarelo: "#d6c841"
    verde: "#7dcd85"
    salmao: "#ffac81"
    laranja: "#fc814a"
    azul_claro: "#aab9cf"
    azul: "#3d5a80"
    grafite: "#293241"
  themes:
    light:
      bg_app: "#f4f6f9"
      surface: "#ffffff"
      bg_elevated: "#f1f5f9"
      bg_sunken: "#eaeef4"
      border: "#d9e0ea"
      border_strong: "#aab9cf"
      text_primary: "#293241"
      text_secondary: "#3d5a80"
      text_muted: "#5b6678"
      text_disabled: "#8a94a6"
    dark:
      bg_app: "#13161c"
      surface: "#1c202a"
      bg_elevated: "#242936"
      bg_sunken: "#0f1117"
      border: "#2c3340"
      border_strong: "#475569"
      text_primary: "#f1f5f9"
      text_secondary: "#aab9cf"
      text_muted: "#94a3b8"
  typography:
    body: '"Barlow Semi Condensed", "Segoe UI", sans-serif'
    display: '"Hepta Slab", "Georgia", serif'
    mono: '"JetBrains Mono", "Consolas", "Courier New", monospace'
  radii:
    sm: "6px"
    md: "10px"
    card: "10px"
  layout:
    window_default: "1340x840"
    window_min: "1024x680"
    left_sidebar_width: "230px"
    right_drawer_width: "380px"
---

# DESIGN.md — Especificação Visual e Sistema de Design do AuditPDF

Especificação do sistema visual do **AuditPDF**, implementado em Python 3.12+ e PySide6 (Qt6 Widgets) com base no Guia de Identidade Visual da Controladoria Geral do Município do Rio de Janeiro (CGM-Rio).

---

## 1. Visão Geral e Princípios Visuais

A interface do AuditPDF foi desenhada para leitura prolongada de processos administrativos, tabelas contábeis e documentos digitalizados em tela cheia, priorizando clareza, legibilidade e previsibilidade:

- **Sobriedade Institucional:** fundos neutros claros no tema padrão (ou escuros de baixo cansaço visual no modo escuro), com cor aplicada de forma intencional em ações primárias, focos, tags de estado e cabeçalhos.
- **Superfícies Planas e Delimitadas:** separação entre painéis e cartões feita por contraste de fundo e bordas sutis de `1px`, evitando sombras pesadas, transparências decorativas ou ruído visual.
- **Foco em Trabalho Denso:** tipografia condensada que maximiza o espaço útil em barras laterais, gavetas de parâmetros e leitores de página A4 e Markdown.
- **Estados Explícitos e Acessíveis:** nenhum indicador de status depende apenas de cor — ações, alertas e seleções combinam cor, ícone vetorial e rótulo textual.
- **Consistência entre Temas:** suporte nativo e comutável em tempo real para **Tema Claro** (`light`) e **Tema Escuro** (`dark`), persistido em `settings.json`.

---

## 2. Sistema de Cores e Contraste WCAG

Todos os valores de cor residem exclusivamente em [`src/ui/theme.py`](src/ui/theme.py). Não é permitido inserir códigos hexadecimais arbitrários diretamente em widgets quando houver token correspondente.

### 2.1 Paleta Oficial CGM-Rio (`PALETA`)

| Token | HEX | Uso Principal |
|---|---|---|
| `amarelo` | `#d6c841` | Avisos, baixa confiança, realces pontuais |
| `verde` | `#7dcd85` | Sucesso, modo local ativo, documento pesquisável |
| `salmao` | `#ffac81` | Destaques suaves e cartões informativos derivados |
| `laranja` | `#fc814a` | Acento da marca: botão primário, indicador ativo, seleção e filetes |
| `azul_claro` | `#aab9cf` | Bordas de ênfase, divisores e texto secundário em superfícies escuras |
| `azul` | `#3d5a80` | Ação secundária, anel de foco, ícones de destaque |
| `grafite` | `#293241` | Texto principal sobre claro, superfícies escuras institucionais |

### 2.2 Neutros e Tons Derivados (`NEUTROS_DERIVADOS`)

| Token | HEX | Aplicação |
|---|---|---|
| `white` | `#ffffff` | Superfície de cartões, painéis e folhas |
| `bg_app` | `#f4f6f9` | Fundo geral da janela no tema claro (`@bg-app@`) |
| `bg_sunken` | `#eaeef4` | Trilhos, áreas rebaixadas e fundos em repouso |
| `border` | `#d9e0ea` | Bordas padrão de cartões e divisórias |
| `border_strong` | `#aab9cf` | Bordas de campos e áreas interativas |
| `text_muted` | `#5b6678` | Rótulos secundários, legendas e metadados |
| `text_disabled` | `#8a94a6` | Texto e ícones em estado desabilitado |
| `laranja_hover` / `laranja_pressed` | `#ed7038` / `#d9602b` | Estados de interação da ação primária |
| `laranja_tint` | `#ffe9de` | Fundo de item selecionado ou realce suave em laranja |
| `amarelo_tint` | `#f6f1c4` | Realce de trechos que exigem atenção |
| `verde_tint` | `#e3f5e5` | Fundo de confirmações e status positivos |
| `azul_tint` | `#e4eaf2` | Fundo de avisos informativos e hover secundário |
| `grafite_hover` | `#364156` | Estado hover em superfícies grafite |

### 2.3 Tokens Semânticos (`DESIGN_TOKENS` vs. `DARK_DESIGN_TOKENS`)

| Papel Semântico | Tema Claro (`DESIGN_TOKENS`) | Tema Escuro (`DARK_DESIGN_TOKENS`) |
|---|---|---|
| Fundo da aplicação (`@bg-app@`) | `#f4f6f9` | `#13161c` |
| Superfície (`@bg-surface@`) | `#ffffff` | `#1c202a` |
| Superfície elevada (`@bg-elevated@`) | `#f1f5f9` | `#242936` |
| Fundo rebaixado (`@bg-sunken@`) | `#eaeef4` | `#0f1117` |
| Texto principal (`@text-primary@` / `@grafite@`) | `#293241` | `#f1f5f9` |
| Texto secundário (`@text-secondary@`) | `#3d5a80` | `#aab9cf` |
| Texto atenuado (`@text-muted@`) | `#64748b` | `#94a3b8` |
| Ação primária (`@primary@`) | `#3d5a80` | `#4a6fa5` |
| Destaque institucional (`@orange@` / `@laranja@`) | `#fc814a` | `#fc814a` |
| Borda padrão (`@border@` / `@border-subtle@`) | `#d9e0ea` / `#aab9cf` | `#2c3340` |
| Borda de controle / forte (`@border-strong@`) | `#aab9cf` | `#475569` |
| Crítico / Erro (`@danger@` / `@danger-text@`) | `#b42318` / `#b91c1c` | `#b42318` / `#f87171` |

### 2.4 Regras de Contraste (WCAG)

- **Texto sobre laranja (`#fc814a`):** utilizar sempre `grafite` (`#293241`, razão ~5,2:1), **nunca** texto branco sobre fundo laranja (razão insuficiente ~2,5:1).
- **Laranja como cor de texto pequeno sobre fundo claro:** evitar `#fc814a` em corpo textual sobre branco; quando necessário destacar texto em laranja no tema claro, usar `@orange-text@` (`#c2410c`) ou filetes/ícones.
- **Modo escuro:** `DARK_DESIGN_TOKENS` eleva `@grafite@` e `@navy@` para `#f1f5f9` e ajusta ícones (como `chevron-down-light.svg`) para preservar legibilidade.

---

## 3. Tipografia Institucional

As famílias tipográficas estão em [`resources/fonts/`](resources/fonts/) e são registradas no `QFontDatabase` antes da criação dos widgets pela função `load_application_fonts()` em [`src/ui/theme.py`](src/ui/theme.py):

| Família | Token | Papel na Interface | Fallback |
|---|---|---|---|
| **Barlow Semi Condensed** | `font_body` | Textos corridos, botões, formulários, barras e tabelas | `Segoe UI`, `sans-serif` |
| **Hepta Slab** | `font_display` | Títulos de seção, títulos de ferramenta na gaveta e destaques pontuais | `Georgia`, `serif` |
| **JetBrains Mono / Consolas** | `font_mono` | Intervalos técnicos, caminhos de arquivo e identificadores | `Courier New`, `monospace` |

> **Exceção técnica:** o arquivo `resources/fonts/GlyphLessFont.ttf` é ignorado por `load_application_fonts()`; ele pertence exclusivamente à camada invisível de OCR (`render_mode=3`) em [`src/engines/ocr/text_layer.py`](src/engines/ocr/text_layer.py).

---

## 4. Arquitetura Espacial da Interface

A janela principal (`MainWindow` em [`src/ui/main_window.py`](src/ui/main_window.py)) abre por padrão em **1340 × 840 px** (mínimo **1024 × 680 px**) com margens externas de `14 px` e espaçamento de `12–14 px`, estruturada em três faixas verticais principais (barra superior, área modular em três colunas e rodapé):

```text
+-------------------------------------------------------------------------------+
| AppTopBar: [BrandMark + AuditPDF]  [Busca Global Ctrl+K]  [Status/RAM] [Abrir]|
+---------------+-------------------------------------------+-------------------+
| LeftSidebar   | CenterWorkspace (QStackedWidget)          | DrawerManager     |
| (230 px)      |                                           | (380 px)          |
| - Início      | 0. EmptyStage (DropzoneCard/DropzoneBox)  | - Catálogo (3)    |
| - Biblioteca  | 1. ViewerStage (Toolbar + A4 / Grid / MD) | - Detalhes        |
| - Config.     | 2. SettingsWorkspace (5 cartões)          | - Biblioteca      |
| - Ajuda       |                                           |                   |
| [Motores/RAM] |                                           |                   |
+---------------+-------------------------------------------+-------------------+
| InstitutionalFooter: CGM-Rio / SUBAC                   AuditPDF • Modo Local  |
+-------------------------------------------------------------------------------+
```

### Mapeamento de Componentes Reais

| Região | Classe / Módulo | Comportamento |
|---|---|---|
| **Barra Superior** | `AppTopBar` ([`top_bar.py`](src/ui/components/top_bar.py)) | Marca `BrandMark`, campo de busca global (`Ctrl+K` / `Ctrl+F`) que filtra ferramentas e pesquisa texto no documento, pílula dinâmica (`100% Offline` vs. `IA Externa`), barra de RAM do pipeline (`/ 2 GB`) e botão primário *Abrir Processo* (`Ctrl+O`). |
| **Navegação Esquerda** | `LeftSidebar` ([`left_sidebar.py`](src/ui/components/left_sidebar.py)) | Largura fixa `230 px`. Alterna visões (*Início*, *Biblioteca* com contador, *Configurações Locais* e *Ajuda* via `HelpModal`). No rodapé, exibe o cartão *Verificação dos Motores* (Tesseract 5 OCR, VLM Local e Memória Livre). |
| **Área Central** | `CenterWorkspace` ([`center_workspace.py`](src/ui/components/center_workspace.py)) | Alterna via `QStackedWidget` entre: **(0)** `DropzoneCard`/`DropzoneBox` para arrastar arquivos ou selecionar pastas; **(1)** `ViewerStage` com barra do leitor (`30×30 px` paginação/zoom, alternância de grade e fechar) e pilha interna entre `A4DocumentViewer` (com destaques de busca e entidades), `PageGridWorkspace` (miniaturas 72 DPI virtualizadas) e `MarkdownDocumentViewer`; **(2)** `SettingsWorkspace` com 5 cartões de configuração. |
| **Gaveta Direita** | `DrawerManager` ([`drawer_manager.py`](src/ui/drawers/drawer_manager.py)) | Largura fixa `380 px` com transição de opacidade (`160 ms`, `OutCubic`). Alterna entre `DrawerCatalogue` (catálogo das 3 ferramentas + resumo da sessão), `DrawerDetails` (botão voltar, formulário de [`tool_options.py`](src/ui/drawers/tool_options.py), rodapé de execução) e `DrawerLibrary`. |
| **Rodapé** | `InstitutionalFooter` ([`footer.py`](src/ui/components/footer.py)) | Faixa inferior com identificação institucional e indicação de operação local. |
| **Modais e Feedback** | [`progress_modal.py`](src/ui/components/progress_modal.py), [`batch_modal.py`](src/ui/components/batch_modal.py), [`external_ai_consent.py`](src/ui/components/external_ai_consent.py), [`audit_log_dialog.py`](src/ui/components/audit_log_dialog.py), [`help_modal.py`](src/ui/components/help_modal.py), [`toast.py`](src/ui/components/toast.py) | Telemetria de tarefas com cancelamento seguro, processamento de pastas em lote, termo de consentimento antes de envios externos, visualização rolável da trilha de auditoria SQLite, ajuda e notificações flutuantes. |

---

## 5. Motor de Temas, QSS e Ícones

1. **Carregamento e Resolução de Tokens (`src/ui/theme.py`):**
   - `get_theme_stylesheet(theme_name)` lê [`resources/styles/theme.qss`](resources/styles/theme.qss) e substitui os marcadores `@token@` pelo dicionário `DESIGN_TOKENS` (`"light"`) ou `DARK_DESIGN_TOKENS` (`"dark"`), além de resolver `@icons-dir@` para caminhos POSIX compatíveis com Qt QSS.
   - `apply_theme(theme_name)` aplica o stylesheet resultante globalmente na instância `QApplication` ativa.
2. **Ícones Vetoriais e Marca (`src/ui/components/icon_provider.py`):**
   - Ícones SVG de [`resources/icons/`](resources/icons/) são renderizados via `QSvgRenderer` por `IconProvider` com suporte a HiDPI (`devicePixelRatio`), recoloração dinâmica de `currentColor` e cache em memória por `(nome, cor, tamanho, dpr)`.
   - `BrandMark` renderiza o losango oficial em [`resources/branding/auditpdf_diamond.svg`](resources/branding/auditpdf_diamond.svg) mantendo proporção `1:1`.

---

## 6. Diretrizes de Acessibilidade e Boas Práticas (Do's & Don'ts)

### Fazer (Do's)
- Declarar novas cores ou variações de tema em `DESIGN_TOKENS` e `DARK_DESIGN_TOKENS` dentro de [`src/ui/theme.py`](src/ui/theme.py) antes de referenciá-las em [`resources/styles/theme.qss`](resources/styles/theme.qss).
- Atualizar os ícones dependentes de tema (`update_theme_colors` / `update_theme_icons`) ao suportar novos botões no tema escuro.
- Preservar os atalhos de teclado globais de `MainWindow._setup_shortcuts()` (`Ctrl+O`, `Ctrl+P`, `Ctrl+I`, `Ctrl+K`, `Ctrl+F`, `F3`/`Shift+F3`, `Ctrl++`/`Ctrl+=`/`Ctrl+-`/`Ctrl+0`, `Ctrl+Z`, `Esc`).
- Executar modificações de UI exclusivamente na thread principal do Qt, recebendo progresso de workers via `Signal` / `Slot`.

### Evitar (Don'ts)
- Inserir cores hardcoded em widgets individuais que quebrem o contraste ao alternar para o tema escuro.
- Usar texto branco sobre `#fc814a` ou `#fc814a` para textos pequenos sobre fundo branco.
- Adicionar gradientes pesados, sombras difusas ou animações contínuas que poluam a leitura de documentos.
- Misturar lógica de negócio (OCR, VLM, banco SQLite, manipulação de PDF) dentro de componentes visuais em `src/ui/`.
