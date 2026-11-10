# AuditPDF — Especificação de Refinamento da Interface (UI)

**Versão do documento:** 1.0  
**Produto:** AuditPDF — OCR Inteligente e Análise Documental com IA Local  
**Tipo de mudança:** Refinamento visual e de experiência de uso (UI/UX)  
**Referência obrigatória de identidade visual:** `Guia de uso.pdf` — Identidade Visual da Controladoria Geral do Município (CGM)  
**Regra central:** modernizar a interface sem alterar o nome, a logo, as funcionalidades, os fluxos, as regras de negócio ou o comportamento técnico do produto.

---

## 1. Instrução principal para o agente de IA

Atue como engenheiro de interface e especialista em UI/UX para aplicações desktop. Analise o projeto existente do AuditPDF e implemente uma modernização visual consistente, profissional e fluida, tomando esta especificação e o arquivo `Guia de uso.pdf` como referências obrigatórias.

O resultado deve preservar a identidade visual existente do AuditPDF e aplicar com rigor a paleta e as famílias tipográficas do guia. A proposta combina:

- **SaaS moderno e minimalista:** hierarquia clara, espaços bem resolvidos, componentes consistentes e aparência profissional.
- **Workspace documental:** organização eficiente entre navegação, processos, área de trabalho e ferramentas.
- **IA em destaque, sem exageros:** OCR e Transcrição com IA devem ser fáceis de localizar e compreender, mas sem competir visualmente com a tarefa principal de trabalhar com documentos.

A mudança é de apresentação e usabilidade. Não reimplemente recursos, não simplifique fluxos removendo etapas existentes e não altere a arquitetura funcional para alcançar o novo visual.

### Ordem de prioridade

1. Preservar 100% das funcionalidades e comportamentos atuais.
2. Aplicar corretamente as cores e fontes do guia de identidade visual.
3. Melhorar hierarquia, legibilidade, organização e consistência.
4. Refinar navegação, estados visuais e adaptação a diferentes tamanhos de janela.
5. Evitar dependências, abstrações ou complexidade desnecessárias.

Em caso de conflito entre uma ideia estética e o funcionamento atual, **o funcionamento atual sempre prevalece**.

---

## 2. Limites obrigatórios: o que não pode mudar

### 2.1 Identidade da marca

- Manter exatamente o nome **AuditPDF** em todos os locais em que aparece.
- Manter a logo atual do AuditPDF, incluindo sua composição geométrica/tangram, cores, proporções e desenho.
- Não redesenhar, reinterpretar, simplificar, animar, recortar, inclinar, distorcer ou recolorir a logo.
- Não substituir a logo por ícone genérico, texto estilizado ou uma nova marca.
- Preservar o nome e a identificação da versão do produto, atualmente exibida como `v1.0`, respeitando a fonte de dados existente.
- Preservar o texto de identificação do produto e a nomenclatura atual das ferramentas, salvo ajustes de espaçamento/quebra visual que não alterem o conteúdo.

### 2.2 Funcionalidades e regras de negócio

Não remover, substituir, simular ou mudar o comportamento de nenhuma funcionalidade existente. A interface atual evidencia, entre outros elementos, os seguintes recursos que precisam continuar disponíveis e operacionais:

- Navegação principal: início, biblioteca, histórico e ajuda, conforme os destinos já implementados no projeto.
- Lista de processos em análise.
- Inclusão de processo/arquivo e ação para limpar a lista, mantendo as confirmações e regras atuais.
- Ação **Novo Arquivo PDF**.
- Abertura da biblioteca.
- Pesquisa no PDF com o atalho atual `Ctrl+F`.
- Pesquisa/filtro de ferramentas com o atalho atual `Ctrl+K`.
- Alternância **Ver Grid** e demais modos de visualização existentes.
- Seleção de arquivo PDF/imagem.
- Processamento de uma pasta.
- Área de arrastar e soltar arquivos.
- OCR Inteligente (IA Local), mantendo o mecanismo e os resultados atuais.
- Transcrição com IA, mantendo o mecanismo e os resultados atuais.
- Indicador de funcionamento offline/pronto.
- Indicador de uso de memória RAM, preservando a métrica e sua origem atuais.
- Filtros e demais ações disponíveis na área de ferramentas.
- Ajuda e todas as telas, comandos, estados e opções adicionais encontrados no código-fonte.

A lista acima não substitui o inventário do código. Antes de editar, faça um levantamento de todos os controles, eventos, atalhos, rotas, estados e ações já existentes. **Tudo o que estiver implementado deve continuar funcionando**, mesmo que não esteja visível na captura de tela de referência.

### 2.3 Restrições técnicas e de produto

- Não alterar OCR, Tesseract, NuExtract3, mecanismos de IA, prompts, modelos, parâmetros ou pipelines de processamento.
- Não alterar leitura, gravação, movimentação, nomeação ou exclusão de arquivos.
- Não alterar limites, formatos aceitos, tamanho máximo, quantidade de páginas ou regras de validação.
- Não alterar APIs internas, contratos entre módulos, IPC, eventos, banco de dados, persistência, estrutura de dados ou regras de negócio.
- Não alterar a lógica do modo offline, permissões, privacidade ou comunicações de rede.
- Não adicionar dependência externa ou serviço remoto apenas para fins visuais.
- Não trocar a tecnologia de interface, framework ou arquitetura do aplicativo.
- Não mudar atalhos de teclado, menus de contexto ou ações já esperadas pelo usuário.
- Não esconder uma função em menu novo, tooltip ou submenu se antes ela era diretamente acessível, sem preservar uma forma equivalente e clara de acesso.
- Não inserir dados fictícios, documentos de demonstração, estatísticas inventadas ou estados de processamento simulados.

---

## 3. Identidade visual obrigatória — fonte de verdade

O arquivo `Guia de uso.pdf` é a referência visual oficial para esta refinacão. Não utilizar as sugestões de cores ou fontes de versões anteriores desta proposta quando divergirem do guia.

### 3.1 Paleta oficial

Utilizar exclusivamente as sete cores abaixo como cores de identidade. Os códigos e valores RGB foram transcritos do guia, página 3.

| Token sugerido | Cor | HEX | RGB | Aplicação sugerida na interface |
|---|---|---|---|---|
| `--brand-yellow` | Amarelo | `#D6C841` | `214, 200, 65` | Tags pontuais, pequenos indicadores informativos e detalhes de destaque. Não usar em grandes áreas. |
| `--brand-green` | Verde | `#7DCD85` | `125, 205, 133` | Estados positivos, conclusão, pronto e funcionamento offline saudável, respeitando a semântica real do estado. |
| `--brand-peach` | Pêssego | `#FFAC81` | `255, 172, 129` | Destaques secundários e pequenos elementos de apoio. |
| `--brand-orange` | Laranja | `#FC814A` | `252, 129, 74` | Ênfase visual pontual, chamadas de atenção e detalhes de destaque. Evitar grandes blocos saturados. |
| `--brand-blue-gray` | Azul acinzentado | `#AAB9CF` | `170, 185, 207` | Bordas, divisórias, fundos de apoio, áreas selecionadas suaves e elementos de baixa ênfase. |
| `--brand-blue` | Azul | `#3D5A80` | `61, 90, 128` | Cor primária de interação, ícones, links, controles ativos e elementos de navegação. |
| `--brand-charcoal` | Grafite azulado | `#293241` | `41, 50, 65` | Texto principal, títulos, navegação de maior contraste e botões primários escuros, quando adequado. |

**Não aproximar os HEX.** Não substituir por tons visualmente parecidos, como azuis mais vivos, verdes genéricos ou laranjas diferentes. Manter os sete valores exatos em tokens centralizados.

### 3.2 Neutros de interface

- Branco pode ser utilizado como superfície de leitura, cartões, campos e áreas de conteúdo.
- Para superfícies secundárias, preferir branco com transparências muito leves das cores oficiais, especialmente `#AAB9CF`, em vez de introduzir uma nova família de cinzas ou azuis.
- Bordas podem usar `#AAB9CF` com opacidade controlada.
- Texto principal deve utilizar `#293241`; texto secundário pode utilizar `#3D5A80` ou uma variação de opacidade que mantenha legibilidade.
- Não utilizar gradientes decorativos, brilho neon, glassmorphism, fundos coloridos excessivos ou cores fora da paleta.
- Não usar as sete cores simultaneamente em um mesmo componente. A composição deve permanecer sóbria e organizada.

### 3.3 Regras semânticas de cor

- Verde só deve comunicar um estado positivo real. Não exibir verde para um processo que falhou ou ainda está pendente.
- Laranja e pêssego devem ser usados como ênfase, não como cor indiscriminada para todos os botões.
- Amarelo deve aparecer em pequenos detalhes ou tags, sem competir com a informação principal.
- Azul `#3D5A80` é a principal referência de interação.
- Grafite `#293241` é a principal referência de texto e contraste.
- Estados de erro devem ser comunicados também por texto/ícone/forma, e não depender de uma nova cor fora da paleta. Não inventar semântica que contradiga os estados já existentes no produto.

### 3.4 Famílias tipográficas oficiais

O guia define duas famílias (página 3):

| Token sugerido | Família | Uso obrigatório |
|---|---|---|
| `--font-ui` | **Barlow Semi Condensed** | Títulos, subtítulos, textos corridos, labels, menus, botões, campos, navegação, tabelas, metadados e mensagens de interface. |
| `--font-highlight` | **Hepta Slab** | Destaques especiais e boxes de chamada, de forma pontual. Não usar como fonte geral da aplicação. |

Regras:

- Barlow Semi Condensed deve ser a fonte predominante em toda a interface.
- Hepta Slab deve aparecer apenas em chamadas visuais especiais, pequenos títulos de destaque ou boxes específicos, de acordo com a intenção do guia.
- Não usar uma terceira família tipográfica para títulos ou componentes de interface.
- Verificar se os arquivos oficiais das fontes já existem no projeto ou no pacote de identidade visual. Reutilizar os arquivos disponíveis e carregá-los localmente.
- Não buscar ou carregar fontes de CDN/rede: o produto deve continuar 100% offline.
- Se os arquivos das fontes não estiverem presentes, não fingir que a tipografia está aplicada. Deixar a família correta configurada nos tokens, procurar os assets/fontes já fornecidos ao projeto e registrar claramente a ausência como pendência. Não trocar silenciosamente por outra família.
- Garantir pesos reais disponíveis nos arquivos instalados. Não solicitar pesos inexistentes sem verificar se o navegador/runtime os sintetiza adequadamente.

### 3.5 Escala tipográfica para UI

Os tamanhos do guia para Word/PowerPoint são medidas editoriais de documentos e não devem ser copiados diretamente como pixels de interface. Para a aplicação, utilizar uma escala responsiva em Barlow Semi Condensed, mantendo legibilidade e hierarquia:

| Papel | Faixa inicial sugerida | Peso sugerido |
|---|---:|---|
| Título principal da tela | 26–32 px | Bold / ExtraBold, se disponível |
| Título de seção | 18–22 px | SemiBold / Bold |
| Título de cartão | 15–17 px | SemiBold |
| Texto de interface | 14–16 px | Regular |
| Descrição e metadados | 12–14 px | Regular |
| Labels e informações auxiliares | 11–12 px | Medium / Regular |
| Destaque especial em box | 14–18 px | Hepta Slab, peso disponível adequado |

Ajustar a escala após verificar a aplicação em tamanho real. Evitar textos excessivamente pequenos ou condensados a ponto de prejudicar a leitura. A característica Semi Condensed deve ajudar a acomodar informação, não justificar redução exagerada da fonte.

---

## 4. Direção de design

### 4.1 Conceito escolhido

**SaaS moderno + Workspace profissional**, com presença equilibrada das ferramentas de IA.

A interface deve transmitir:

- Credibilidade e precisão documental.
- Organização e previsibilidade.
- Modernidade sem efeitos visuais excessivos.
- Clareza sobre o que é uma navegação, uma ferramenta, um estado e uma ação.
- Segurança e autonomia do processamento local/offline.

O guia institucional valoriza clareza, legibilidade, formas geométricas simples, tipografia condensada e paleta sóbria. Traduzir esses princípios para uma interface desktop, evitando uma aparência de dashboard genérico ou de produto de entretenimento.

### 4.2 Linguagem visual

- Geometria simples e alinhamentos consistentes.
- Cartões e painéis predominantemente brancos.
- Cantos levemente arredondados, sem excesso de pílulas ou cartões muito inflados.
- Bordas finas em tons derivados de `#AAB9CF`.
- Sombras discretas apenas quando necessárias para separar camadas.
- Ícones simples, lineares e coerentes entre si.
- Espaçamento generoso o bastante para separar grupos, sem desperdiçar a área útil de uma aplicação documental.
- Uso pontual de cor. A maioria da tela deve permanecer neutra.
- Sem ilustrações decorativas que concorram com documentos, resultados ou ações.

O guia recomenda não banalizar ilustrações e usar destaques como exceção. Seguir o mesmo princípio na interface: ícones e boxes devem ajudar a localizar uma ação ou compreender uma informação, não decorar todos os espaços.

---

## 5. Arquitetura visual da janela principal

Manter a lógica funcional atual e refinar sua apresentação em quatro regiões coordenadas:

1. **Navegação principal (rail esquerdo).**
2. **Painel de processos (lateral esquerda).**
3. **Área central de trabalho.**
4. **Painel contextual de ferramentas (lateral direita).**

Adicionar ou reposicionar elementos somente se todas as ações atuais continuarem acessíveis e com o mesmo comportamento.

### 5.1 Navegação principal — rail esquerdo

Objetivo: oferecer acesso permanente às áreas principais, com pouco ruído visual.

Especificação:

- Rail estreito, com largura de referência entre 60 e 72 px em desktop.
- Logo original no topo, sem recriação; dimensionar preservando a proporção e sem reduzir a ponto de perder reconhecimento.
- Ícones centralizados, em uma coluna vertical, com áreas clicáveis consistentes.
- Estado ativo indicado por fundo sutil derivado de `#AAB9CF` e ícone/texto em `#3D5A80` ou `#293241`.
- Ajuda posicionada na região inferior, preservando seu acesso atual.
- Versão do produto, se atualmente apresentada no rail, deve permanecer legível e discreta.
- Tooltip acessível para ícones quando não houver label visível.
- Preservar destinos, navegação, foco e atalhos existentes.

### 5.2 Painel de processos — lateral esquerda

Objetivo: organizar os processos em análise sem competir com a área de trabalho.

Especificação:

- Largura de referência entre 240 e 290 px em janelas desktop, ajustável ao conteúdo e à janela.
- Cabeçalho com título **Processos em análise** e ações existentes de limpar e adicionar.
- Ações de cabeçalho compactas, com ícones claros, tooltips e estados de hover/focus.
- Lista de processos com espaçamento vertical uniforme.
- Item selecionado com fundo de baixa intensidade baseado em `#AAB9CF` e marcador/ícone em `#3D5A80`.
- Nome do arquivo com boa legibilidade; metadados ou status em tamanho menor, sem excesso de informação.
- Estados vazios e de seleção vazia devem orientar o usuário sem sugerir que algum arquivo foi criado ou processado.
- A ação inferior **Novo Arquivo PDF** deve permanecer disponível e claramente identificável.
- Se houver recolhimento/expansão do painel no projeto atual, preservar a função e refinar a animação sem alterar o estado funcional.

### 5.3 Cabeçalho superior da área de trabalho

Objetivo: concentrar ações globais e pesquisa.

Especificação:

- Altura de referência entre 56 e 68 px.
- Fundo branco, com divisor inferior discreto em tom de `#AAB9CF`.
- Botão **Biblioteca** claramente identificável, preservando a ação atual.
- Campo de pesquisa central ou alinhado à área principal, respeitando a busca no PDF e o atalho `Ctrl+F`.
- Ação **Ver Grid** ou alternância visual equivalente, preservando o comportamento existente.
- Ícones de ação com dimensões e traços consistentes.
- O cabeçalho deve permanecer limpo; não duplicar controles já apresentados no painel direito.

### 5.4 Área central de trabalho

Objetivo: priorizar a tarefa ativa. Em estado inicial, tornar a importação de documentos a ação mais evidente.

Estado inicial (sem documento selecionado):

- Apresentar a logo original e o nome AuditPDF, sem alterá-los.
- Manter a descrição/subtítulo do produto conforme o conteúdo atual.
- Apresentar uma área de upload central, com limite visual claro e instrução curta para arrastar e soltar.
- Preservar os botões existentes para selecionar arquivo e processar pasta.
- Informar formatos e limites atuais somente com base nos valores já definidos pelo aplicativo; não codificar números ou formatos diferentes dos reais.
- Manter os dois atalhos/cards atuais: OCR Inteligente (IA) e Transcrição com IA.
- Cards devem ter ícone, título e descrição curta. O card inteiro pode ser clicável apenas se isso corresponder ao comportamento atual; não transformar áreas informativas em ações novas.

Estado com documento/processo ativo:

- A área central deve priorizar a visualização e as ferramentas existentes para o documento selecionado.
- Não substituir visualizadores, resultados, editores ou painéis já implementados por mockups.
- Aplicar o mesmo sistema de títulos, superfícies, bordas, espaçamentos e estados do restante do app.
- Manter atalhos e controles contextuais onde já existem.

### 5.5 Painel contextual direito — ferramentas e status

Objetivo: manter ferramentas acessíveis e o estado do sistema visível sem dominar a tela.

Especificação:

- Largura de referência entre 290 e 330 px em desktop; adaptar conforme o espaço disponível.
- Status do sistema na parte superior, com ícone de proteção/estado, texto e uso de memória RAM.
- Usar `#7DCD85` apenas para indicar o estado positivo real, como “100% Offline (Pronto)”, se esse continuar sendo o estado retornado pelo aplicativo.
- Campo para filtrar ferramentas, preservando a lógica e o atalho `Ctrl+K`.
- Separar visualmente as categorias atuais, como **OCR com IA** e **Análise com IA**, respeitando a nomenclatura funcional do produto.
- Cada ferramenta em card compacto, com ícone, título, descrição e indicador de navegação/ação quando já aplicável.
- Não transformar o painel em uma vitrine de marketing. Descrições devem ser objetivas e fáceis de ler.
- Caso a largura da janela não comporte o painel, recolhê-lo ou apresentá-lo em drawer, preservando acesso a todas as ferramentas e o estado atual.

---

## 6. Componentes e padrões visuais

### 6.1 Botões

Definir poucos estilos reutilizáveis:

- **Primário:** fundo `#3D5A80` ou `#293241` conforme hierarquia existente, texto branco, foco visível.
- **Secundário:** fundo branco, texto `#293241` ou `#3D5A80`, borda derivada de `#AAB9CF`.
- **Terciário/ícone:** fundo transparente; hover com superfície sutil derivada de `#AAB9CF`.
- **Atenção:** usar `#FC814A` ou `#FFAC81` apenas quando a ação realmente exigir destaque e sem alterar a semântica original.
- Altura de referência: 34–40 px para ações comuns e 40–44 px para ação principal de importação.
- Estados obrigatórios: normal, hover, pressionado, foco por teclado, desabilitado e carregando, quando já aplicáveis.
- Não usar texto cortado ou ícones sem tooltip em ações críticas.

### 6.2 Campos de texto e pesquisa

- Fundo branco.
- Borda fina em `#AAB9CF` ou variação com opacidade.
- Texto em Barlow Semi Condensed.
- Placeholder com contraste suficiente e sem competir com o texto digitado.
- Foco com borda/indicador em `#3D5A80`, perceptível sem brilho exagerado.
- Preservar comportamento de busca, filtros, limpeza, debounce, atalhos e navegação já existentes.
- Não misturar a busca de documentos com o filtro de ferramentas se hoje são ações distintas.

### 6.3 Cards de ferramentas

- Fundo branco.
- Borda discreta derivada de `#AAB9CF`.
- Raio de referência entre 8 e 10 px.
- Ícone em `#3D5A80`, com fundo auxiliar muito leve.
- Título em Barlow Semi Condensed SemiBold/Bold.
- Descrição em Barlow Semi Condensed Regular.
- Hover com alteração sutil de borda/fundo, sem deslocamento excessivo.
- Altura suficiente para descrições de múltiplas linhas; não truncar conteúdo importante.
- Se a ferramenta estiver indisponível ou desabilitada por regra atual, refletir o estado real, sem inventar disponibilidade.

### 6.4 Área de upload

- Deve ser um dos pontos de maior clareza da tela inicial.
- Borda tracejada em `#AAB9CF` ou `#3D5A80` com baixa intensidade, sem contorno pesado.
- Ícone de upload em `#3D5A80`.
- Título/instrução em `#293241`.
- Descrição e formatos suportados em texto secundário legível.
- Botão de seleção de arquivo como ação primária e processamento de pasta como ação secundária, respeitando os papéis atuais.
- Estados visuais de repouso, hover/drag-over, arquivo aceito, rejeição/erro e processamento devem refletir os eventos reais já emitidos pelo app.
- Não substituir o mecanismo de arrastar e soltar nem alterar os formatos aceitos.

### 6.5 Lista, grid e biblioteca

- Preservar todos os modos de visualização já existentes.
- Alinhar nomes, ícones, datas, metadados e ações em uma grade consistente.
- Usar divisórias suaves e espaço suficiente para leitura.
- Na visualização em grade, manter dimensões e espaçamento consistentes entre cartões.
- Não ocultar comandos de arquivo que já estejam disponíveis atualmente.
- Não adicionar ações como favoritar, compartilhar, duplicar ou renomear se elas não fizerem parte do produto atual.

### 6.6 Ícones

O guia institucional aponta o uso de iconografia da Microsoft. Priorizar o conjunto **Microsoft Fluent UI** ou a biblioteca Microsoft já presente no projeto, caso exista.

- Antes de adicionar dependência, inspecionar o conjunto de ícones atual e suas licenças.
- Se já houver uma biblioteca consistente e funcional, não fazer uma migração de grande risco apenas por preferência estética; aproximar o estilo do padrão Microsoft mantendo consistência.
- Usar ícones lineares/outline, de formas simples e com espessura uniforme.
- Manter o significado reconhecível dos ícones atuais.
- Não usar emojis como ícones de interface.
- Não misturar ícones preenchidos, outline e estilos de bibliotecas diferentes sem uma regra clara.

### 6.7 Bordas, cantos e sombras

- Raio de referência para cartões: 8–10 px.
- Raio para campos e botões: 5–8 px.
- Divisórias finas e discretas.
- Sombras leves, usadas apenas para hierarquia de camadas ou menus flutuantes.
- Não utilizar sombras fortes, efeitos 3D, contornos luminosos ou gradientes.
- Preservar a linguagem geométrica simples do guia.

### 6.8 Espaçamento e alinhamento

Adotar escala consistente baseada em múltiplos de 4 px:

- 4 px: microespaçamento entre ícone e texto ou elementos compactos.
- 8 px: espaçamento interno de controles e grupos próximos.
- 12 px: agrupamento de conteúdo relacionado.
- 16 px: padding padrão de cartões e seções compactas.
- 24 px: separação entre blocos principais.
- 32 px: respiro em áreas centrais e cabeçalhos de tela.
- 40–48 px: espaçamento de destaque quando houver uma área vazia/estado inicial.

Os valores são referências, não uma regra para aumentar indiscriminadamente os espaços. Priorizar consistência e aproveitamento da janela.

---

## 7. Estados de interface

Refinar a apresentação dos estados que já existem no produto, sem criar novos estados de negócio.

### 7.1 Estado inicial / nenhum processo

- Logo e nome preservados.
- Mensagem principal curta e clara.
- Área de upload destacada.
- Ações para selecionar arquivo e processar pasta.
- Cards de OCR e Transcrição com IA disponíveis conforme o comportamento atual.
- Estado offline e uso de RAM no painel contextual.

### 7.2 Arquivo/processo selecionado

- Destacar claramente o item ativo na lista lateral.
- Manter o documento/resultado correspondente na área central.
- Disponibilizar ferramentas contextuais já existentes.
- Não duplicar o estado selecionado em múltiplos lugares com indicadores conflitantes.

### 7.3 Processamento em andamento

- Utilizar o estado, progresso e mensagem reais emitidos pela implementação atual.
- Se já houver percentual/barra de progresso, refiná-los visualmente sem mudar o cálculo.
- Se não houver percentual real, não inventar um.
- Desabilitar somente ações que já sejam incompatíveis com o processamento, conforme as regras atuais.

### 7.4 Concluído

- Usar verde da paleta (`#7DCD85`) para comunicar sucesso, quando o resultado real for positivo.
- Mostrar a mensagem e os resultados existentes.
- Não criar notificações ou etapas novas sem correspondência no fluxo atual.

### 7.5 Erro ou arquivo inválido

- Preservar a validação, a mensagem e a recuperação atuais.
- Tornar a explicação visualmente clara, com texto e ícone, sem depender apenas de cor.
- Não introduzir cores externas à identidade.
- Não esconder detalhes úteis ou caminhos de recuperação que já existem.

### 7.6 Sistema offline / memória RAM

- Manter o indicador de estado offline e pronto, se assim informado pelo aplicativo.
- Manter a leitura de memória RAM, unidade, atualização e origem atuais.
- Não fixar valores mostrados na captura de tela como texto estático.
- Não converter indicador dinâmico em texto decorativo.

---

## 8. Responsividade e comportamento em diferentes tamanhos

A aplicação é desktop-first, mas deve lidar bem com redimensionamento da janela.

### Desktop amplo (referência: 1366–1600 px de largura)

- Exibir as quatro regiões: rail, processos, área central e painel contextual.
- Preservar espaço útil para o documento.
- Evitar que o painel direito comprima excessivamente a área central.

### Janela intermediária (aproximadamente 1100–1365 px)

- Reduzir gradualmente larguras laterais dentro dos limites de legibilidade.
- Permitir recolher o painel de processos ou o painel direito, se o projeto já tiver essa capacidade ou se a solução for apenas uma variação de apresentação sem perda de acesso.
- Manter pesquisa e ações principais utilizáveis.

### Janela estreita (abaixo de aproximadamente 1100 px)

- Evitar sobreposição de painéis.
- Converter o painel contextual em drawer/área recolhível, sem remover ferramentas.
- Permitir acesso ao painel de processos por mecanismo de navegação já existente ou por painel recolhível.
- Manter área central funcional e controles sem corte.

Não é necessário transformar o aplicativo desktop em um site mobile. A prioridade é garantir que a janela possa ser redimensionada sem quebrar o layout.

---

## 9. Acessibilidade, legibilidade e usabilidade

- Garantir contraste adequado entre texto e fundo, especialmente em descrições pequenas e estados desabilitados.
- Não usar apenas cor para indicar seleção, erro, sucesso ou disponibilidade; combinar cor com texto, ícone ou forma.
- Garantir foco de teclado visível usando a cor primária `#3D5A80`.
- Preservar navegação por teclado, atalhos e ordem lógica de foco existentes.
- Garantir áreas clicáveis confortáveis, em geral com pelo menos 32–36 px de altura/largura para ícones de navegação e ações compactas.
- Evitar labels ambíguos, placeholders que substituam labels e títulos cortados.
- Manter a tipografia Barlow Semi Condensed suficientemente grande para leitura prolongada.
- Garantir que zoom e redimensionamento não ocultem ações importantes.
- Tooltips não devem ser a única forma de conhecer uma função crítica.

---

## 10. Tokens sugeridos para centralização do tema

Criar ou adaptar os tokens no mecanismo de tema já existente. Não duplicar valores em dezenas de componentes.

Exemplo conceitual (adequar à tecnologia e convenções reais do repositório):

```css
:root {
  /* Identidade oficial CGM */
  --brand-yellow: #D6C841;
  --brand-green: #7DCD85;
  --brand-peach: #FFAC81;
  --brand-orange: #FC814A;
  --brand-blue-gray: #AAB9CF;
  --brand-blue: #3D5A80;
  --brand-charcoal: #293241;

  /* Tipografia oficial */
  --font-ui: "Barlow Semi Condensed", sans-serif;
  --font-highlight: "Hepta Slab", serif;

  /* Superfícies neutras */
  --surface: #FFFFFF;
  --surface-muted: rgba(170, 185, 207, 0.10);
  --surface-hover: rgba(170, 185, 207, 0.18);
  --border-subtle: rgba(170, 185, 207, 0.55);

  /* Papéis semânticos */
  --text-primary: var(--brand-charcoal);
  --text-secondary: var(--brand-blue);
  --action-primary: var(--brand-blue);
  --focus-ring: var(--brand-blue);
  --status-success: var(--brand-green);
}
```

Este bloco é uma referência de organização, não uma exigência de CSS. Se o projeto utilizar Tailwind, tokens TypeScript, tema nativo, variáveis LESS/SASS ou outro mecanismo, adaptar mantendo os mesmos valores e papéis.

---

## 11. Recomendações de microinteração

Usar animações curtas e discretas para reforçar a resposta da interface, sem tornar o aplicativo lento ou excessivamente animado.

- Transições de hover/focus: aproximadamente 120–180 ms.
- Abertura/fechamento de painéis: aproximadamente 160–220 ms, quando aplicável.
- Mudança de seleção: transição discreta de cor/fundo.
- Drag-and-drop: realçar a área de upload enquanto um arquivo aceito estiver sobre ela.
- Evitar parallax, movimento contínuo, pulso decorativo, animação de logo e efeitos de entrada que atrasem o uso.
- Respeitar configuração de redução de movimento do sistema, quando suportada.
- Animações nunca podem atrasar a execução de uma ação ou alterar o momento em que a lógica atual é disparada.

---

## 12. Plano de implementação recomendado

O agente deve seguir esta ordem para reduzir riscos.

### Etapa 1 — Auditoria do projeto

1. Identificar framework, runtime e estrutura do aplicativo desktop.
2. Localizar tema, folhas de estilo, tokens, componentes globais e componentes de tela.
3. Mapear todas as telas, rotas, painéis, menus, modais, tooltips, atalhos e controles.
4. Mapear a ligação entre cada controle visual e sua função real (handlers, stores, hooks, eventos, IPC e serviços).
5. Localizar os assets originais da logo e os arquivos das fontes Barlow Semi Condensed e Hepta Slab.
6. Registrar os estados visuais e funcionais existentes antes das alterações.

### Etapa 2 — Fundação visual

1. Criar/atualizar tokens da paleta oficial.
2. Carregar as fontes localmente, se os arquivos estiverem disponíveis.
3. Definir escala tipográfica, espaçamento, bordas, raios, sombras e foco.
4. Definir componentes reutilizáveis para botões, campos, cartões, badges/status e ícones.
5. Validar a aplicação da identidade em uma tela antes de propagar o tema.

### Etapa 3 — Layout principal

1. Refinar o rail de navegação.
2. Refinar o painel de processos.
3. Refinar cabeçalho superior e pesquisa.
4. Refinar área central e upload.
5. Refinar painel contextual de ferramentas e status.
6. Validar o comportamento em larguras diferentes.

### Etapa 4 — Telas e estados complementares

1. Aplicar os mesmos padrões à biblioteca.
2. Aplicar os mesmos padrões a lista/grid e documentos ativos.
3. Refinar estados de processamento, sucesso, erro, vazio e indisponibilidade existentes.
4. Revisar modais, menus de contexto, tooltips e componentes secundários.
5. Conferir todas as telas adicionais identificadas na auditoria inicial.

### Etapa 5 — Verificação funcional e visual

1. Executar a suíte de testes existente.
2. Testar manualmente cada função inventariada.
3. Comparar os fluxos antes/depois para garantir paridade.
4. Verificar fontes e cores reais em runtime, não apenas no código.
5. Verificar janelas em mais de uma resolução.
6. Corrigir regressões sem remover funcionalidades ou alterar regras de negócio.

---

## 13. Matriz mínima de preservação funcional

Preencher esta matriz durante a auditoria e marcar como validado após a implementação. Adicionar todas as demais funções descobertas no código.

| Área | Verificação obrigatória | Resultado esperado |
|---|---|---|
| Marca | Logo e nome | Logo original e texto AuditPDF preservados, sem deformação ou substituição. |
| Navegação | Início, biblioteca, histórico e ajuda | Os mesmos destinos e comportamentos continuam acessíveis. |
| Processos | Adicionar e limpar processos | Mesmas ações, confirmações e efeitos de antes. |
| Arquivos | Novo Arquivo PDF / selecionar arquivo | Abre o mesmo fluxo de seleção e processamento. |
| Pastas | Processar uma pasta | Mantém o fluxo atual e seus resultados. |
| Drag-and-drop | Arrastar e soltar | Mantém arquivos aceitos, validações e acionamento atual. |
| OCR | OCR Inteligente (IA Local) | Mesmo mecanismo, parâmetros, saídas e tratamento de erro. |
| IA | Transcrição com IA | Mesmo mecanismo, parâmetros, saídas e tratamento de erro. |
| Busca | Ctrl+F / pesquisa no PDF | Mesmo comportamento e escopo de busca. |
| Filtro | Ctrl+K / filtro de ferramentas | Mesmo comportamento e escopo do filtro. |
| Biblioteca | Abrir e navegar | Mesmos dados, filtros, ações e persistência. |
| Visualização | Ver Grid / outros modos | Alternância com os mesmos modos e dados. |
| Offline | Indicador de sistema | Reflete o estado real; não é valor fixo/decorativo. |
| Memória | Uso de RAM | Exibe a mesma métrica e atualização de antes. |
| Arquivos suportados | PDF, TIFF, PNG, JPEG e demais formatos implementados | Nenhuma alteração nos formatos realmente aceitos. |
| Limites | Páginas, tamanho e demais limites | Mantém os valores configurados no produto, sem duplicar ou fixar números na UI. |
| Teclado | Atalhos e foco | Todos os atalhos e a navegação por teclado permanecem funcionais. |

---

## 14. Critérios de aceite visual

A implementação só deve ser considerada concluída quando todos os itens abaixo forem atendidos:

- [ ] O nome **AuditPDF** permanece exatamente igual.
- [ ] A logo original foi preservada, sem alterações em desenho, cor, proporção ou composição.
- [ ] As sete cores oficiais aparecem com os HEX exatos do guia.
- [ ] Não foram introduzidas cores de identidade fora da paleta oficial.
- [ ] Barlow Semi Condensed é a fonte predominante da interface.
- [ ] Hepta Slab é utilizada apenas em destaques/boxes especiais.
- [ ] As fontes são carregadas localmente, sem depender de internet.
- [ ] O layout principal possui hierarquia clara entre navegação, processos, área central e ferramentas.
- [ ] A importação de arquivos é visualmente evidente e continua funcional.
- [ ] OCR e Transcrição com IA continuam acessíveis e funcionais.
- [ ] Os indicadores de offline e RAM continuam ligados aos dados reais.
- [ ] Pesquisa, filtros, biblioteca, grid e demais áreas continuam disponíveis.
- [ ] Todos os estados importantes têm contraste e feedback compreensíveis.
- [ ] Não há textos cortados, sobreposições, botões inacessíveis ou rolagem inesperada.
- [ ] A janela pode ser redimensionada sem quebrar o layout.
- [ ] A interface não depende de imagens ou serviços remotos para carregar o tema.
- [ ] Nenhuma regra de negócio, contrato de serviço ou pipeline de processamento foi alterado.
- [ ] Testes funcionais confirmam paridade com o comportamento anterior.

---

## 15. O que evitar (anti-requisitos)

Não implementar os seguintes padrões:

- Gradientes, neon, glassmorphism, transparências pesadas ou efeitos 3D.
- Uso indiscriminado de laranja, verde ou amarelo em grandes blocos.
- Uma cor diferente para cada ferramenta sem relação com a paleta institucional.
- Hepta Slab em todos os títulos, menus ou textos corridos.
- Fontes genéricas substituindo Barlow Semi Condensed ou Hepta Slab sem aviso.
- Cartões enormes que reduzam demais a área disponível para documentos.
- Sombras fortes e bordas excessivamente arredondadas.
- Ícones de estilos diferentes misturados na mesma tela.
- Emojis na interface.
- Animações longas ou puramente decorativas.
- Dashboard com métricas, gráficos ou informações não existentes no produto.
- Ações fictícias ou botões sem ligação com a função real.
- Reorganização que esconda recursos existentes ou obrigue o usuário a aprender um novo fluxo sem necessidade.
- Alterações no comportamento de OCR, IA, importação, arquivos, biblioteca, pesquisa ou modo offline.

---

## 16. Entrega técnica esperada do agente

Ao finalizar:

1. Entregar a implementação visual no próprio projeto, respeitando a arquitetura existente.
2. Centralizar as cores e fontes nos tokens/tema, evitando valores duplicados.
3. Reutilizar componentes sempre que isso reduzir inconsistência sem aumentar desnecessariamente a complexidade.
4. Não remover componentes ou código funcional apenas por não serem visíveis na tela inicial.
5. Listar os arquivos alterados e resumir as mudanças visuais realizadas.
6. Informar explicitamente se os arquivos oficiais de fonte não foram encontrados ou se houve qualquer limitação técnica.
7. Informar quais testes foram executados e o resultado de cada um.
8. Declarar qualquer desvio desta especificação; não afirmar paridade funcional sem ter testado os fluxos correspondentes.

### Instrução final

Implemente uma interface mais atual, fluida e profissional para o AuditPDF, alinhada rigorosamente ao `Guia de uso.pdf`. Preserve integralmente a identidade da marca e todas as capacidades existentes do produto. **A modernização deve parecer uma evolução visual do mesmo AuditPDF, e não uma nova aplicação com funcionalidades ou comportamento diferentes.**

---

## 17. Base documental

As regras de identidade visual deste documento foram extraídas do `Guia de uso.pdf`, especialmente:

- **Página 2:** objetivos do sistema visual — clareza, legibilidade, formas geométricas simples, tipografia legível e condensada, paleta sóbria e iconografia Microsoft.
- **Página 3:** valores HEX/RGB da paleta oficial e famílias tipográficas Barlow Semi Condensed e Hepta Slab.
- **Página 6 e página 13:** orientações tipográficas e recomendações para texto corrido; as medidas editoriais foram adaptadas para uma escala própria de UI, sem copiar tamanhos de impressão para pixels.
- **Páginas 14 e 15:** uso criterioso de ícones e elementos de destaque, sem banalizar ilustrações.
- **Página 17:** orientação para manter áreas de informação predominantemente brancas, aplicar cor com moderação e priorizar legibilidade.

Quando este documento apresentar uma decisão específica de interface que não esteja detalhada no guia, ela deve ser entendida como uma recomendação de UX para o AuditPDF, subordinada às regras oficiais de cores e tipografia do guia.
