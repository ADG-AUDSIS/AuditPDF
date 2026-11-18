# DESIGN.md — AuditPDF

Sistema de design do AuditPDF (OCR e análise documental com IA local), derivado do **Guia de Uso da Identidade Visual da Controladoria Geral do Município (CGM) — Prefeitura do Rio**.

**Stack:** Python 3.13 · PySide6 6.12 (Qt Widgets) · estilização via QSS + widgets customizados (`paintEvent`).

> **Legenda de origem.** Cada decisão abaixo é marcada como **[Guia]** (vem diretamente do guia institucional) ou **[Proposta]** (decisão de design para adaptar o guia, pensado para papel/Office, a uma interface de software). Itens **[Proposta]** podem ser ajustados; itens **[Guia]** só mudam com aval da CGM.

---

## 0. Como o agente deve usar este arquivo

1. Este arquivo é a **fonte única de verdade** visual. Antes de qualquer alteração de UI, leia-o inteiro.
2. **Nunca escreva cor, fonte, tamanho ou espaçamento literal** em widgets ou QSS. Tudo vem de tokens (seção 11).
3. **Não altere lógica de negócio** (OCR, IA, fila, I/O). Mexa apenas na camada de apresentação.
4. Trabalhe em camadas, uma por vez, com commit por etapa:
   1. Tokens + carregamento de fontes + QSS base
   2. Componentes base (botão, input, card, tag, callout, dropzone, tabela, progresso)
   3. Telas: Home → Fila de processos → Resultado → Biblioteca
   4. Micro-interações
5. Se algo não estiver especificado aqui, escolha a opção **mais sóbria e mais simples** e registre a decisão na seção 14.
6. Textos da interface em **português do Brasil**, tom institucional, claro e direto. Sem emojis.

---

## 1. Princípios

Extraídos da introdução do guia: o sistema visual deve ser **claro, legível e de fácil aplicação**, transmitindo **transparência, organização e credibilidade**, sem abrir mão da **modernidade contemporânea**. [Guia]

| Princípio | Na prática |
|---|---|
| **Geometria simples** [Guia] | Retângulos, triângulos retângulos e quadrados. Cantos retos ou com raio mínimo. O canto chanfrado é o gesto gráfico da marca. |
| **Tipografia condensada e legível** [Guia] | Barlow Semi Condensed em quase tudo. Aproveita bem o espaço em telas densas (tabelas, texto OCR). |
| **Paleta sóbria e flexível** [Guia] | Fundos claros e neutros; cor entra como acento, em títulos de tabela, tags e destaques. No máximo **duas cores de identidade por componente**. |
| **Cor sólida, sem efeitos** [Guia] | Sem gradientes, sem transparência decorativa, sem blur/vidro, sem sombras pesadas. |
| **Ilustração com parcimônia** [Guia] | "Não banalize o uso de ilustrações." Destaque é exceção, não regra. |
| **Um foco por tela** [Proposta] | Cada tela tem uma ação principal evidente. Informação de confiança (ex.: "100% local") é discreta, não protagonista. |
| **Fluidez** [Proposta] | Transições curtas (150–250 ms), estados vazios úteis, progresso sempre visível. |

### Não fazer

- Gradientes, glassmorphism, neon, sombras longas, cantos muito arredondados (pill gigante em tudo).
- Mais de duas cores de identidade em um mesmo componente.
- Laranja como cor de **texto pequeno** sobre fundo claro (contraste insuficiente, ver 3.4).
- Mascotes em telas de trabalho denso (resultado, tabelas) ou mais de um por tela.
- Estado comunicado **apenas por cor**: sempre combinar com ícone e/ou rótulo.
- Fontes fora das duas famílias institucionais.

---

## 2. Identidade que NÃO muda

- Nome **AuditPDF**, logotipo do aplicativo e suas funcionalidades.
- Garantia de processamento **100% offline/local** (precisa continuar visível, só com menos destaque).
- Assinatura institucional "Prefeitura Rio | Controladoria Geral do Município": usar **somente** os arquivos oficiais, sem recolorir, distorcer ou recriar. Posição: tela "Sobre" e rodapé de relatórios/exportações. Arquivos a fornecer em `assets/brand/`.

---

## 3. Cores

### 3.1 Paleta oficial [Guia]

| Token | Nome | HEX | RGB | Uso principal |
|---|---|---|---|---|
| `amarelo` | Amarelo | `#d6c841` | 214 200 65 | Atenção, baixa confiança do OCR, destaques pontuais |
| `verde` | Verde | `#7dcd85` | 125 205 133 | Sucesso, concluído, título de tabela, "local/seguro" |
| `salmao` | Salmão | `#ffac81` | 255 172 129 | Boxes de dica ("Siga essa dica!") |
| `laranja` | Laranja | `#fc814a` | 252 129 74 | **Cor de acento da marca**: ação primária, progresso, indicador ativo, filetes |
| `azul_claro` | Azul claro | `#aab9cf` | 170 185 207 | Cabeçalho de tabela, boxes informativos, bordas fortes |
| `azul` | Azul | `#3d5a80` | 61 90 128 | Ação secundária, links, foco, informação |
| `grafite` | Grafite | `#293241` | 41 50 65 | Texto principal, barra lateral, superfícies escuras |

### 3.2 Neutros e tons derivados [Proposta]

O guia não define neutros nem estados interativos. Os valores abaixo são **derivados da paleta oficial** (tints/shades de `azul_claro`, `grafite` e `laranja`) para uso em fundos, bordas e estados. Devem ser validados com a CGM (ver seção 14).

| Token | HEX | Derivação / uso |
|---|---|---|
| `white` | `#ffffff` | Superfície de conteúdo (o guia usa fundo branco para a maior parte da informação) |
| `bg_app` | `#f4f6f9` | Fundo geral da janela (tint de `azul_claro`) |
| `bg_sunken` | `#eaeef4` | Áreas rebaixadas: trilho de progresso, campo desabilitado, dropzone em repouso |
| `border` | `#d9e0ea` | Bordas leves (o guia pede **cores claras** para bordas de tabela) |
| `border_strong` | `#aab9cf` | = `azul_claro`; bordas de ênfase e dropzone |
| `text_muted` | `#5b6678` | Texto secundário (5,8:1 sobre branco) |
| `text_disabled` | `#8a94a6` | Texto desabilitado |
| `laranja_hover` | `#ed7038` | Hover da ação primária (shade de `laranja`) |
| `laranja_pressed` | `#d9602b` | Pressed da ação primária |
| `laranja_tint` | `#ffe9de` | Item selecionado / linha selecionada (tint de `salmao`) |
| `amarelo_tint` | `#f6f1c4` | Realce de trechos de baixa confiança (tint de `amarelo`) |
| `verde_tint` | `#e3f5e5` | Fundo de mensagem de sucesso |
| `azul_tint` | `#e4eaf2` | Fundo de mensagem informativa |
| `grafite_hover` | `#364156` | Hover em itens da barra lateral escura |

### 3.3 Papéis semânticos (tema claro, padrão)

| Papel | Token | Valor |
|---|---|---|
| Fundo da janela | `bg_app` | `#f4f6f9` |
| Superfície (cards, painéis, tabelas) | `surface` | `#ffffff` |
| Barra lateral | `rail_bg` | `grafite` |
| Texto principal | `text` | `grafite` |
| Texto secundário | `text_muted` | `#5b6678` |
| Texto sobre fundo escuro | `text_on_dark` | `#ffffff` |
| Ação primária (fundo / texto) | `accent` / `on_accent` | `laranja` / `grafite` |
| Ação secundária / link / foco | `action` | `azul` |
| Sucesso | `success` | `verde` |
| Atenção | `warning` | `amarelo` |
| Crítico / erro | `danger` | `laranja` (sempre com ícone + rótulo) |
| Informação | `info` | `azul` |
| Borda padrão | `border` | `#d9e0ea` |
| Anel de foco | `focus` | `azul` |

> **Erro vs. atenção.** A paleta oficial não tem vermelho. Por isso: atenção = `amarelo`, crítico = `laranja`, sempre com ícone e rótulo textual. Se a CGM aprovar um tom de erro derivado, adicione o token `danger` em um único lugar (tokens.py) e nada mais precisa mudar.

### 3.4 Contraste (WCAG 2.x, calculado)

| Combinação | Razão | Uso permitido |
|---|---|---|
| `grafite` sobre branco | 12,9:1 | Qualquer texto |
| `grafite` sobre `laranja` | 5,2:1 | **Texto em botões e rótulos laranja** |
| `grafite` sobre `amarelo` | 7,5:1 | Tags de atenção |
| `grafite` sobre `verde` | 6,7:1 | Tags e cabeçalhos verdes |
| `grafite` sobre `salmao` | 7,0:1 | Boxes de dica |
| `grafite` sobre `azul_claro` | 6,5:1 | Cabeçalhos de tabela, boxes informativos |
| branco sobre `azul` | 7,1:1 | Botão secundário preenchido, tooltips |
| `azul_claro` sobre `grafite` | 6,5:1 | Texto secundário no tema escuro / barra lateral |
| `laranja` sobre branco | **2,5:1** | **Proibido para texto.** Só preenchimento, filete e indicador |
| branco sobre `laranja` | **2,5:1** | **Proibido.** Usar `grafite` sobre laranja |

> **Desvio consciente do guia.** No guia (impresso/slides) títulos de seção são laranja e rótulos laranja levam texto branco. Em tela, isso falha em contraste. Adaptação: título em `grafite` com **filete laranja** abaixo; rótulo laranja com texto `grafite`.

### 3.5 Tema escuro (opcional, fase 2) [Proposta]

Espelha a capa do guia (fundo `grafite`). Só implementar depois do tema claro estável. Troca apenas papéis, nunca a paleta oficial.

| Papel | Valor |
|---|---|
| `bg_app` | `#1e2530` |
| `surface` | `grafite` `#293241` |
| `surface_raised` | `#323d50` |
| `border` | `#3f4b5f` |
| `text` | `#f4f6f9` |
| `text_muted` | `azul_claro` `#aab9cf` |
| `accent` / `on_accent` | `laranja` / `grafite` |

---

## 4. Tipografia

### 4.1 Famílias [Guia]

| Família | Uso |
|---|---|
| **Barlow Semi Condensed** | Títulos e texto corrido, toda a interface |
| **Hepta Slab** | **Destaques e boxes especiais**: títulos de seção, rótulos de callout, títulos de estados vazios. Nunca em botões, menus, tabelas ou texto corrido |

Ambas são fontes abertas (licença OFL, conforme Google Fonts) e podem ser embutidas no instalador. Os arquivos oficiais estão na pasta **"Fontes"** do pacote de identidade. Copiar para `assets/fonts/` e **confirmar a licença nos arquivos fornecidos**.

### 4.2 Escala (px lógicos; Qt faz o ajuste de DPI)

O guia define, para documentos, corpo = 11 pt com entrelinha exata de 17 pt (razão ≈ 1,55) e espaço após o parágrafo de 5 pt. [Guia] A escala de UI abaixo traduz essa proporção para tela. [Proposta]

| Token | Tamanho | Peso | Família | Uso |
|---|---|---|---|---|
| `display_strong` | 40 | ExtraBold (800) | Barlow SC | Primeira linha do hero (como "MANUAL DE" na capa) |
| `display_light` | 40 | ExtraLight (200) | Barlow SC | Demais linhas do hero, em CAIXA ALTA |
| `h1` | 24 | Bold (700) | **Hepta Slab** | Título de tela/seção, CAIXA ALTA |
| `h2` | 18 | SemiBold (600) | Barlow SC | Subtítulo, título de card |
| `h3` | 15 | SemiBold (600) | Barlow SC | Título de grupo, cabeçalho de tabela |
| `body` | 14 | Regular (400) | Barlow SC | Texto padrão |
| `body_strong` | 14 | SemiBold (600) | Barlow SC | Ênfase, rótulos de campo |
| `caption` | 12 | Regular (400) | Barlow SC | Metadados, legendas. **Mínimo absoluto: 12 px** |
| `callout_label` | 14 | Bold (700) | **Hepta Slab** | Rótulo de box ("DICA", "ATENÇÃO"), CAIXA ALTA |

Regras:

- **Hierarquia do hero [Guia]:** a linha com o tipo (ExtraBold, em `verde` sobre `grafite`) acima, e a especificação (ExtraLight, branca, CAIXA ALTA) abaixo. Ex.: `OCR INTELIGENTE` (ExtraBold, verde) / `E ANÁLISE DOCUMENTAL` (ExtraLight, branco).
- Entrelinha de texto corrido ≈ 1,5; títulos ≈ 1,15.
- CAIXA ALTA só em `display_*`, `h1` e `callout_label`. Converter com `.upper()` no texto (QSS não tem `text-transform`).
- Espaçamento entre letras (`letter-spacing`) não existe em QSS; para `h1` e `callout_label` usar `QFont.setLetterSpacing(QFont.PercentageSpacing, 102)`.
- Alinhamento sempre à esquerda em texto corrido.
- Dados técnicos (caminhos, hashes) podem usar a fonte monoespaçada do sistema em `caption`.

---

## 5. Espaçamento, forma e elevação [Proposta]

**Grade de 8 px.**

| Token | px | Uso |
|---|---|---|
| `s1` | 4 | Ajuste fino, ícone ↔ rótulo |
| `s2` | 8 | Entre elementos relacionados |
| `s3` | 12 | Padding interno de controles |
| `s4` | 16 | Padding de cards, gap padrão |
| `s5` | 24 | Entre seções de um painel |
| `s6` | 32 | Margens de tela |
| `s7` | 48 | Respiro de hero/estado vazio |

**Forma** (o guia usa retângulos de cantos vivos):

| Token | px | Uso |
|---|---|---|
| `radius_none` | 0 | Callouts/boxes de destaque, faixa de cores |
| `radius` | 4 | Botões, campos, cards, tags |
| `chamfer` | 16 | Canto chanfrado (ver 7.2) |

**Elevação:** **nenhuma sombra** por padrão. Separar planos por **cor de fundo + borda de 1 px**. Exceção: diálogos modais, com scrim `grafite` a 40% (função, não decoração). `QGraphicsDropShadowEffect` só se estritamente necessário (custo de renderização).

**Tamanhos de controle:** altura mínima 36 px (botão/campo), alvo de clique mínimo 32 px, ícones 20 px (24 px em destaques).

---

## 6. Ícones e ilustrações

### 6.1 Ícones [Guia: "iconografia da Microsoft"]

- Usar **Fluent UI System Icons** (Microsoft, licença MIT), em SVG.
- Estilo **Regular** (contorno) por padrão; **Filled** para o estado ativo/selecionado.
- Tamanhos: 20 px (padrão), 24 px (destaque), 16 px (inline em tag).
- Cor: herda `text` / `text_muted` / `text_on_dark`. Recolorir via `QSvgRenderer` + `QPainter` (CompositionMode_SourceIn) ou substituindo `currentColor` no SVG. Cachear `QIcon` por (nome, cor, tamanho).
- Ícone nunca sozinho em ação crítica: acompanhar de rótulo ou tooltip.

### 6.2 Mascotes (tangram) [Guia]

Os mascotes representam as etapas do controle: **Evidência, Critério, Relato, Compliance, Métrica, Risco e Saldo**. Servem para **destacar uma informação ou decorar**; o guia pede uso **sem banalizar**.

Regras no app:

- **Máximo 1 mascote por tela**, tamanho 120–160 px.
- Apenas em: estados vazios, conclusão, erro/atenção, tela de boas-vindas/"Sobre".
- **Nunca** em tela de resultado, tabelas ou fila com itens.
- Arquivos: usar o "pacote de ilustrações personalizadas" oficial, em `assets/mascotes/`. Não redesenhar nem recolorir.

Mapeamento sugerido por expressão/objeto [Proposta, validar com a CGM]:

| Situação no app | Mascote (pela expressão/objeto) |
|---|---|
| Nenhum processo / ocioso | Amarelo, expressão sonolenta |
| Aguardando decisão do usuário | Amarelo, pensativo com balão |
| Analisando / OCR em andamento | Laranja com lupa e documento |
| IA processando | Salmão com notebook |
| Concluído com sucesso | Verde com troféu |
| Atenção / baixa confiança | Grafite com megafone e triângulo de alerta |
| Erro | Grafite, expressão triste |
| Biblioteca vazia | Amarelo com caixa de documentos |
| Estatísticas / métricas | Azul-claro com calculadora |
| Dica | Azul-claro com lâmpada |

---

## 7. Elementos gráficos de identidade

### 7.1 Faixa de cores [Guia, inspirada na capa]

Coluna vertical com as 7 cores da paleta em blocos iguais, na ordem do guia (amarelo, verde, salmão, laranja, azul claro, azul, grafite). Uso: borda esquerda da tela de boas-vindas/"Sobre"/splash. Largura 12–16 px. Nunca como decoração repetida em todas as telas.

Widget: `TangramStrip` (QWidget com `paintEvent`, 7 retângulos).

### 7.2 Canto chanfrado [Guia]

Triângulo retângulo que "corta" um canto de foto/box, preenchido com a cor do fundo. Regras: **um único canto padrão (superior esquerdo)** em todo o app; corte de 16 px (`chamfer`); aplicar em: miniaturas de documentos, callout informativo, hero. Não aplicar em botões, campos ou tabelas.

Widget: `ChamferFrame(fill, cut=16, corner="top-left")`, via `QPainterPath` (QSS não faz chanfro).

### 7.3 Boxes de destaque (callouts) [Guia]

Três variantes. Cantos retos (`radius_none`), sem borda, texto `grafite`, rótulo em Hepta Slab CAIXA ALTA.

| Variante | Fundo | Rótulo | Uso |
|---|---|---|---|
| **Dica** | `salmao` | "DICA" (Hepta Slab, `grafite`) | Orientação ao usuário |
| **Informação** | `azul_claro`, com chanfro | Rótulo sobre filete `laranja` | Referências, base legal, explicações |
| **Etiqueta** | `laranja`, texto `grafite` | Hepta Slab CAIXA ALTA | Título curto sobre um bloco ("ATENÇÃO") |

Padding 16 px; no máximo um callout por área visível.

### 7.4 Título de seção com filete [Guia]

Título `h1` (Hepta Slab, CAIXA ALTA, `grafite`) seguido de **filete de 2 px em `laranja`** ocupando a largura da seção, 8 px abaixo.

### 7.5 Tags [Guia: "tags de interesse"]

Retângulo `radius` 4, altura 24 px, padding horizontal 8 px, `caption` SemiBold, texto `grafite`, ícone 16 px opcional.

| Tag | Fundo |
|---|---|
| Concluído | `verde` |
| Em andamento | `laranja` |
| Na fila / informação | `azul_claro` |
| Atenção | `amarelo` |
| Recomendado | `salmao` |

---

## 8. Componentes

Notação QSS: `$token` é substituído em tempo de carga (seção 11). Variações via propriedades dinâmicas (`variant`, `tone`, `role`).

### 8.1 Base

```css
* {
    font-family: "$font_body";
    font-size: ${fs_body}px;
    color: $text;
}
QMainWindow, QWidget#AppRoot { background: $bg_app; }
QLabel { background: transparent; }

QToolTip {
    background: $grafite; color: $white;
    border: 0; padding: 6px 8px;
}
```

### 8.2 Botões

Altura 36 px, padding horizontal 16 px, `radius` 4, peso SemiBold. **Um único botão primário por tela/diálogo.**

```css
QPushButton {
    min-height: 36px; padding: 0 16px;
    border: 1px solid transparent; border-radius: $radius;
    font-weight: 600;
}
QPushButton[variant="primary"]            { background: $accent; color: $on_accent; }
QPushButton[variant="primary"]:hover      { background: $laranja_hover; }
QPushButton[variant="primary"]:pressed    { background: $laranja_pressed; }

QPushButton[variant="secondary"]          { background: transparent; border-color: $azul; color: $azul; }
QPushButton[variant="secondary"]:hover    { background: $azul_tint; }

QPushButton[variant="ghost"]              { background: transparent; color: $text; }
QPushButton[variant="ghost"]:hover        { background: $bg_sunken; }

QPushButton:disabled                      { background: $bg_sunken; color: $text_disabled; border-color: transparent; }
QPushButton:focus                         { border: 2px solid $focus; padding: 0 15px; }
```

Ações destrutivas (excluir, limpar): `variant="secondary"` com **diálogo de confirmação**, nunca primário.

### 8.3 Campos de texto e busca

```css
QLineEdit {
    min-height: 36px; padding: 0 12px;
    background: $surface; border: 1px solid $border_strong; border-radius: $radius;
    selection-background-color: $azul_claro; selection-color: $text;
}
QLineEdit:hover  { border-color: $azul; }
QLineEdit:focus  { border: 2px solid $focus; padding: 0 11px; }
QLineEdit:disabled { background: $bg_sunken; color: $text_disabled; }
```

### 8.4 Barra de progresso

```css
QProgressBar {
    background: $bg_sunken; border: 0; border-radius: 3px;
    max-height: 6px; min-height: 6px; text-align: center;
}
QProgressBar::chunk { background: $accent; border-radius: 3px; }
```

### 8.5 Cards

```css
QFrame[role="card"] {
    background: $surface; border: 1px solid $border; border-radius: $radius;
}
QFrame[role="card"]:hover { border-color: $border_strong; }
QFrame[role="card"][selected="true"] { border: 2px solid $accent; background: $laranja_tint; }
```

### 8.6 Tabelas [Guia]

Regras do guia: **fundo branco** na maior parte, **cor apenas nas células de título**, **bordas claras**, **no máximo duas cores** de identidade.

```css
QTableView {
    background: $surface; alternate-background-color: $surface;
    gridline-color: $border; border: 1px solid $border;
    selection-background-color: $laranja_tint; selection-color: $text;
}
QTableView::item { padding: 8px 12px; border: 0; }
QHeaderView::section {
    background: $azul_claro; color: $grafite;
    padding: 8px 12px; border: 0; border-right: 1px solid $white;
    font-weight: 600;
}
```

- Linha 40 px; sem zebra; hover com `bg_app`.
- Cabeçalho `azul_claro` (padrão) ou `verde` (tabela de resultados/consolidado, como no exemplo do guia).
- Números alinhados à direita; datas e tamanhos em `caption`/`text_muted`.

### 8.7 Barra lateral (rail)

Largura 64 px, fundo `grafite`, ícones 24 px em `azul_claro`; ativo em `white` + **barra de 3 px `laranja` à esquerda**.

```css
QFrame#NavRail { background: $rail_bg; border: 0; }
QToolButton[role="nav"] {
    background: transparent; border: 0; border-left: 3px solid transparent;
    min-width: 64px; min-height: 52px;
}
QToolButton[role="nav"]:hover   { background: $grafite_hover; }
QToolButton[role="nav"]:checked { border-left-color: $laranja; background: $grafite_hover; }
```

Itens: Início, Biblioteca, Histórico (os mesmos de hoje); Ajuda e versão no rodapé da barra.

### 8.8 Barras de rolagem

```css
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: $border_strong; border-radius: 5px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: $azul; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle:horizontal { background: $border_strong; border-radius: 5px; min-width: 32px; }
QScrollBar::handle:horizontal:hover { background: $azul; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
```

### 8.9 Componentes customizados (`paintEvent`)

| Widget | Descrição |
|---|---|
| `ChamferFrame` | Container com canto chanfrado (7.2) |
| `TangramStrip` | Faixa vertical de 7 cores (7.1) |
| `DropZone` | Área de soltar arquivos: ver 8.10 |
| `StepProgress` | Etapas da fila (Preparando → OCR → IA → Gerando PDF), 4 segmentos de 6 px; concluída = `verde`, atual = `laranja`, futura = `bg_sunken` |
| `StatusPill` | Pílula discreta: ponto `verde` 8 px + texto `caption` |
| `ThumbCard` | Miniatura da 1ª página com chanfro + nome, tag de status, data |
| `Callout` | Boxes de destaque (7.3) |
| `EmptyState` | Mascote (opcional) + título Hepta Slab + frase + 1 ação |
| `CommandPalette` | Diálogo Ctrl+K, ver 9.6 |

### 8.10 DropZone

- Repouso: fundo `bg_sunken`, borda 2 px **tracejada** `border_strong`, `radius` 4, altura 220–260 px.
- Conteúdo: ícone de upload (Fluent, 32 px, `azul`), título `h2` ("Arraste PDFs, imagens ou uma pasta aqui"), legenda `caption` com formatos e limite (PDF, TIFF, PNG, JPEG · até 5.000 páginas), botões **Selecionar arquivos** (primário) e **Processar uma pasta** (secundário).
- Arrastando por cima: borda **sólida** `laranja`, fundo `laranja_tint`, ícone sobe 4 px (anim. 150 ms).
- Erro (formato inválido): borda `laranja`, mensagem com ícone + texto; nunca só cor.
- Funciona também com **Ctrl+V** e clique em qualquer ponto.

---

## 9. Telas

Janela de referência: **1365 × 720**, mínimo **1100 × 680**. Manter a barra de título nativa do Windows.

### 9.1 Estrutura geral

```
┌──┬──────────────────────────────────────────────────┐
│  │ Barra superior (56 px): título · [Ctrl+K busca]  │
│R ├──────────────────────────────────────────────────┤
│A │                                                  │
│I │   Área de conteúdo (uma ação principal)          │
│L │                                                  │
│  │   [Painel contextual 320 px: só se houver doc]   │
│64├──────────────────────────────────────────────────┤
│  │ Rodapé (28 px): ● Local · RAM 295 MB / 2.000 MB  │
└──┴──────────────────────────────────────────────────┘
```

Hoje há quatro zonas competindo (barra de ícones, lista de processos vazia, centro e painel de ferramentas). Alvo: **rail + conteúdo + painel contextual opcional**.

### 9.2 Home

```
┌───────────────────────────────────────────────────┐
│▌ faixa hero (grafite, ~120 px)                    │
│▌ OCR INTELIGENTE          (ExtraBold, verde)      │
│▌ E ANÁLISE DOCUMENTAL     (ExtraLight, branco)    │
├───────────────────────────────────────────────────┤
│   ┌───────────── DropZone (grande) ────────────┐  │
│   │  ↑  Arraste PDFs, imagens ou uma pasta aqui │  │
│   │  [Selecionar arquivos]  [Processar pasta]   │  │
│   └─────────────────────────────────────────────┘  │
│   ARQUIVOS RECENTES ─────────────── (filete)      │
│   [ThumbCard] [ThumbCard] [ThumbCard] [ThumbCard] │
└───────────────────────────────────────────────────┘
```

- **Sem painel direito** na Home. As ferramentas deixam de ser lista permanente.
- **Escolha da ferramenta depois de soltar o arquivo:** diálogo "O que deseja fazer com este arquivo?" com dois cards (OCR Inteligente · Transcrição com IA), um marcado com a tag **Recomendado**, e botão primário "Iniciar".
- **Recentes vazio:** `EmptyState` com mascote "ocioso" e texto "Nenhum documento processado ainda."
- **Status local:** apenas no rodapé (`StatusPill`), com detalhes no tooltip. O texto "100% offline" deixa de ocupar um card verde.

### 9.3 Fila de processos

Lista de cards, um por documento:

- Linha 1: ícone de tipo, nome do arquivo (`body_strong`), tag de status, ações (pausar, cancelar).
- Linha 2: `StepProgress` + percentual + tempo estimado (`caption`, `text_muted`).
- Estados: Na fila (`azul_claro`) · Em andamento (`laranja`) · Concluído (`verde`) · Atenção (`amarelo`) · Erro (`laranja` + ícone + mensagem).
- Vazio: `EmptyState` com mascote "ocioso".

### 9.4 Resultado (split view)

- Esquerda: documento original (página, zoom). Direita: texto reconhecido, rolagem sincronizada.
- Trechos de **baixa confiança** (os que a IA "releu") realçados com `amarelo_tint` e sublinhado `amarelo`, com tag e tooltip explicando; navegação "próxima área de atenção".
- Barra de ferramentas 48 px: páginas, zoom, exportar (primário: **Exportar PDF pesquisável**; secundário: **Exportar .md**).
- Painel contextual (320 px): opções do processamento, estatísticas (mascote "métricas" só se houver espaço), histórico.
- **Sem mascotes** nesta tela.

### 9.5 Biblioteca

Alternar **grade** (`ThumbCard`) e **lista** (tabela 8.6). Filtros por status e data como tags clicáveis. Busca no próprio conteúdo dos PDFs integrada ao campo superior.

### 9.6 Paleta de comandos (Ctrl+K)

Substitui a busca de PDF, o filtro de ferramentas e as buscas duplicadas. Diálogo centralizado de 560 px, campo no topo, resultados agrupados (Ações · Ferramentas · Arquivos recentes), navegação por teclado (↑ ↓ Enter Esc), atalho exibido na barra superior.

### 9.7 Painel de ferramentas

Aparece **somente** com documento aberto. Título `h1` com filete, cards de ferramenta com ícone + nome + 1 linha de descrição. Textos técnicos longos (ex.: "NuExtract3 (com Thinking Mode)") vão para o tooltip ou para um callout "Informação", não para o card.

---

## 10. Movimento [Proposta]

| Tipo | Duração | Curva |
|---|---|---|
| Hover/pressed de cor | 120 ms | `OutCubic` |
| Entrada/saída de painel, diálogo | 200 ms | `OutCubic` |
| Troca de tela | 180 ms (fade + 8 px de deslocamento) | `OutCubic` |
| Destaque de dropzone | 150 ms | `OutCubic` |
| Barra de progresso | animar valor em 250 ms | `Linear` |

- Implementar com `QPropertyAnimation` / `QVariantAnimation`. QSS **não** anima.
- Carregamentos > 300 ms: *skeleton* (retângulos `bg_sunken`) em vez de spinner.
- Nada de animação decorativa contínua. Sem rebote.
- Preferência de reduzir movimento: se o Windows indicar, usar duração 0.

---

## 11. Implementação em PySide6

### 11.1 Estrutura sugerida (adaptar à árvore real do projeto)

```
ui/
  theme/
    tokens.py          # paletas, escalas, tokens por tema
    styles.qss.tpl     # QSS com $tokens (seções 8.x)
    manager.py         # carrega fontes, aplica tema
  widgets/
    chamfer_frame.py   dropzone.py   step_progress.py
    status_pill.py     thumb_card.py callout.py
    empty_state.py     tangram_strip.py   command_palette.py
  screens/
    home.py  queue.py  result.py  library.py
assets/
  fonts/        # Barlow Semi Condensed (todos os pesos usados), Hepta Slab
  icons/        # Fluent UI System Icons (SVG)
  mascotes/     # pacote oficial
  brand/        # logos oficiais
```

### 11.2 tokens.py (esqueleto)

```python
# ui/theme/tokens.py
PALETA = {  # [Guia] — não alterar sem aval da CGM
    "amarelo": "#d6c841", "verde": "#7dcd85", "salmao": "#ffac81",
    "laranja": "#fc814a", "azul_claro": "#aab9cf",
    "azul": "#3d5a80", "grafite": "#293241",
}

_COMUM = {
    **PALETA, "white": "#ffffff",
    # derivados [Proposta]
    "bg_sunken": "#eaeef4", "border": "#d9e0ea", "border_strong": PALETA["azul_claro"],
    "text_muted": "#5b6678", "text_disabled": "#8a94a6",
    "laranja_hover": "#ed7038", "laranja_pressed": "#d9602b",
    "laranja_tint": "#ffe9de", "amarelo_tint": "#f6f1c4",
    "verde_tint": "#e3f5e5", "azul_tint": "#e4eaf2", "grafite_hover": "#364156",
    # papéis independentes de tema
    "accent": PALETA["laranja"], "on_accent": PALETA["grafite"],
    "action": PALETA["azul"], "focus": PALETA["azul"],
    "success": PALETA["verde"], "warning": PALETA["amarelo"],
    "danger": PALETA["laranja"], "info": PALETA["azul"],
    "rail_bg": PALETA["grafite"],
    # tipografia (nomes EXATOS retornados pelo Qt; ver 11.4)
    "font_body": "Barlow Semi Condensed", "font_display": "Hepta Slab",
    "fs_display": 40, "fs_h1": 24, "fs_h2": 18, "fs_h3": 15,
    "fs_body": 14, "fs_caption": 12,
    # forma / espaço
    "radius": 4, "chamfer": 16,
}

LIGHT = {**_COMUM, "bg_app": "#f4f6f9", "surface": "#ffffff",
         "text": PALETA["grafite"]}
DARK  = {**_COMUM, "bg_app": "#1e2530", "surface": PALETA["grafite"],
         "text": "#f4f6f9", "text_muted": PALETA["azul_claro"],
         "border": "#3f4b5f"}
THEMES = {"light": LIGHT, "dark": DARK}
```

### 11.3 manager.py

```python
from pathlib import Path
from string import Template
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication, QWidget
from .tokens import THEMES

_ROOT = Path(__file__).resolve().parent

def load_fonts(fonts_dir: Path) -> dict[str, list[str]]:
    """Registra as fontes e devolve os nomes de família que o Qt realmente criou."""
    families: dict[str, list[str]] = {}
    for f in sorted(fonts_dir.glob("*.[to]tf")):
        fid = QFontDatabase.addApplicationFont(str(f))
        if fid < 0:
            raise RuntimeError(f"Falha ao carregar a fonte: {f.name}")
        families[f.name] = QFontDatabase.applicationFontFamilies(fid)
    return families

def apply_theme(app: QApplication, theme: str = "light") -> None:
    tokens = THEMES[theme]
    qss = Template((_ROOT / "styles.qss.tpl").read_text("utf-8")).substitute(tokens)
    app.setStyleSheet(qss)   # KeyError se faltar token: falhar cedo é intencional

def set_props(w: QWidget, **props) -> None:
    """Muda propriedades dinâmicas (variant, tone, selected) e reaplica o estilo."""
    for k, v in props.items():
        w.setProperty(k, v)
    w.style().unpolish(w)
    w.style().polish(w)
```

### 11.4 Fontes: armadilhas

- No Windows, TTFs estáticos às vezes são expostos pelo Qt com **famílias separadas por peso** (ex.: "Barlow Semi Condensed ExtraLight"). Depois de `load_fonts`, **imprimir o retorno uma vez** e registrar em `tokens.py` os nomes exatos. Criar um token por peso exótico (`font_display_light`, `font_display_strong`) se necessário, em vez de depender de `font-weight`.
- `font-weight` numérico em QSS (100–900) funciona, mas só resolve para pesos que existem como arquivo carregado.
- Carregar as fontes **antes** de criar qualquer widget e antes de `apply_theme`.
- Fallback: `"Barlow Semi Condensed", "Segoe UI", sans-serif`.

### 11.5 Limitações do QSS e como contornar

| Limitação | Solução |
|---|---|
| Sem variáveis | Template com `$tokens` (11.3) |
| Sem `text-transform`, sem `letter-spacing`, sem `line-height` | `.upper()` no texto; `QFont.setLetterSpacing`; `QTextBlockFormat.setLineHeight` ou `line-height` em HTML de `QLabel` |
| Sem `box-shadow` | Não usar sombra (a identidade é plana); se inevitável, `QGraphicsDropShadowEffect` |
| Sem transições/animações | `QPropertyAnimation` / `QVariantAnimation` |
| Sem chanfro/cortes | `ChamferFrame` com `QPainterPath` |
| Sem gradiente decorativo | Não usar (o guia não prevê) |
| Cada estado de variante exige re-polish | `set_props()` |
| Widgets customizados ignoram `background` do QSS se pintarem sozinhos | Definir `background: transparent` no QSS e pintar no `paintEvent` com cores vindas dos tokens |

Boas práticas: **um único** `setStyleSheet` no `QApplication`; evitar `setStyleSheet` por widget (lento e difícil de manter). Seletores por `objectName` ou `property`, não por hierarquia profunda.

### 11.6 Exemplo: `ChamferFrame`

```python
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QFrame

class ChamferFrame(QFrame):
    def __init__(self, fill: str, cut: int = 16, parent=None):
        super().__init__(parent)
        self._fill, self._cut = QColor(fill), cut
        self.setAttribute(Qt.WA_StyledBackground, False)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h, c = self.width(), self.height(), self._cut
        path = QPainterPath()
        path.moveTo(c, 0); path.lineTo(w, 0); path.lineTo(w, h)
        path.lineTo(0, h); path.lineTo(0, c); path.closeSubpath()
        p.fillPath(path, self._fill)
```

### 11.7 DPI e janela

- Qt 6 já escala por DPI; usar **px lógicos** nos tokens. Não multiplicar manualmente.
- Layouts com `QLayout` e `setContentsMargins` a partir de `s1…s7`. Nada de posições absolutas.
- Testar em 100%, 125% e 150% de escala do Windows.

---

## 12. Acessibilidade

- Contraste mínimo 4,5:1 para texto (3.4).
- Foco de teclado sempre visível (anel 2 px `azul`); ordem de Tab lógica; `setAccessibleName` em ícones-botão.
- Todas as ações da paleta Ctrl+K também acessíveis por menu/botão.
- Estado nunca só por cor.
- Alvos de clique ≥ 32 px.
- Texto nunca abaixo de 12 px.

---

## 13. Checklist de aceitação (por tela)

- [ ] Nenhuma cor, fonte ou tamanho literal fora de `tokens.py`
- [ ] Apenas Barlow Semi Condensed e Hepta Slab; Hepta Slab só nos usos de 4.1
- [ ] Um único botão primário
- [ ] Sem gradiente, sombra ou transparência decorativa
- [ ] Laranja nunca como cor de texto; texto sobre laranja é `grafite`
- [ ] No máximo 2 cores de identidade por componente; tabelas com cor só no cabeçalho
- [ ] No máximo 1 mascote, e apenas em estado vazio/sucesso/erro
- [ ] Estados (hover, foco, desabilitado, erro, vazio, carregando) implementados
- [ ] Foco de teclado visível e navegação completa por teclado
- [ ] Testado em 100%, 125% e 150% de escala
- [ ] Nenhuma lógica de negócio alterada
- [ ] Screenshot da tela comparado com este documento

---

## 14. Pendências e decisões em aberto

Registrar aqui qualquer decisão tomada sem referência no guia.

1. **Tons derivados** (3.2) e **tema escuro** (3.5): validar com a CGM.
2. **Cor de erro:** a paleta não tem vermelho; hoje, crítico = `laranja` + ícone + rótulo (3.3). Confirmar se há tom derivado aprovado.
3. **Desvio de contraste:** títulos e rótulos laranja do guia viraram `grafite` + filete laranja (3.4). Confirmar aceitação.
4. **Mapeamento mascote ↔ situação** (6.2) feito pela aparência; validar com a CGM.
5. **Arquivos a fornecer:** fontes oficiais (pasta "Fontes"), logos CGM/Prefeitura Rio, pacote de mascotes, logotipo do AuditPDF.
6. **Estrutura de pastas real do projeto** (11.1) a confirmar antes de criar arquivos.
